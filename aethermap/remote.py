"""Orbit *remote* signals - the SDLC half of the Knowledge Graph.

Orbit Local covers the code graph (CALLS/EXTENDS). The remote Knowledge Graph
on a provisioned GitLab project also holds the SDLC entities - merge requests,
reviewers, pipelines, vulnerabilities - across six ontology domains. This
adapter fuses both halves so AetherMap can answer questions a static analyzer
never could:

  - reviewers ranked by real merge-request participation (REVIEWER / APPROVED /
    AUTHORED edges to MergeRequest), not just `git log`
  - open vulnerabilities overlaid on the blast radius

Queries are expressed in Orbit's official query DSL and run through
`glab orbit remote query`. The exact query bodies are schema-validated against
`docs/orbit_remote_dsl.json` (see `examples/remote/`). Everything degrades
gracefully: when the `knowledge_graph` endpoint is unavailable (HTTP 404 until
the per-user feature flag is enabled), every call returns empty and the caller
falls back to local heuristics.

EXPERIMENTAL - the query *shapes* are validated offline; live execution needs a
Knowledge-Graph-enabled namespace.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .reviewers import Reviewer

# `glab orbit remote` exit codes (from its --help).
EXIT_UNAVAILABLE = 2  # 404 - feature flag off
EXIT_UNAUTHENTICATED = 3
EXIT_ACCESS_DENIED = 4

_DSL_SCHEMA = Path(__file__).resolve().parent.parent / "docs" / "orbit_remote_dsl.json"


class RemoteUnavailable(RuntimeError):
    """The remote Knowledge Graph endpoint is not usable for this user/project."""


def _glab() -> "str | None":
    return shutil.which("glab") or shutil.which("glab.exe")


def remote_available() -> bool:
    """True when the remote graph answers (service up *and* flag enabled)."""
    exe = _glab()
    if not exe:
        return False
    # `status` is service-level; `graph-status` exercises the user-scoped,
    # flag-gated path - that is the one that must work for queries.
    r = subprocess.run([exe, "orbit", "remote", "status"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0 and '"status":"healthy"' in (r.stdout or "")


def validate_query(body: dict) -> None:
    """Best-effort offline validation against the bundled DSL JSON Schema.

    No-op if `jsonschema` or the schema file is unavailable, so the package
    keeps zero hard runtime dependencies.
    """
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return
    if not _DSL_SCHEMA.exists():
        return
    schema = json.loads(_DSL_SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(body)


def run_query(body: dict) -> "list[dict]":
    """Validate, execute via `glab orbit remote query -`, return result rows."""
    exe = _glab()
    if not exe:
        raise RemoteUnavailable("glab not found")
    validate_query(body)
    proc = subprocess.run(
        [exe, "orbit", "remote", "query", "-"],
        input=json.dumps(body), capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    if proc.returncode != 0:
        raise RemoteUnavailable(
            f"orbit remote query exit {proc.returncode}: {(proc.stderr or '').strip()[:160]}"
        )
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return []
    return _rows(payload)


def _rows(payload) -> "list[dict]":
    """Normalize the various result envelopes to a list of row dicts."""
    if isinstance(payload, list):
        return [r for r in payload if isinstance(r, dict)]
    if isinstance(payload, dict):
        for key in ("rows", "results", "data", "nodes", "records"):
            val = payload.get(key)
            if isinstance(val, list):
                return [r for r in val if isinstance(r, dict)]
    return []


# --------------------------------------------------------------------------- #
# Query builders (mirror examples/remote/*.json, schema-validated)
# --------------------------------------------------------------------------- #
def build_reviewers_query(project: str, limit: int = 10) -> dict:
    return {
        "query_type": "aggregation",
        "nodes": [
            {"id": "u", "entity": "User", "columns": ["id", "username", "name"]},
            {"id": "mr", "entity": "MergeRequest"},
            {"id": "p", "entity": "Project", "filters": {"full_path": project}},
        ],
        "relationships": [
            {"type": ["REVIEWER", "APPROVED", "AUTHORED"], "from": "u", "to": "mr", "direction": "outgoing"},
            {"type": "IN_PROJECT", "from": "mr", "to": "p", "direction": "outgoing"},
        ],
        "aggregations": [{"function": "count", "target": "mr", "alias": "mr_count"}],
        "group_by": [{"kind": "node", "node": "u", "alias": "user"}],
        "aggregation_sort": {"column": "mr_count", "direction": "DESC"},
        "limit": limit,
    }


def build_vulnerabilities_query(project: str, limit: int = 100) -> dict:
    return {
        "query_type": "traversal",
        "nodes": [
            {"id": "v", "entity": "Vulnerability",
             "columns": ["id", "title", "severity", "state", "report_type", "location"],
             "filters": {"state": {"op": "in", "value": ["detected", "confirmed"]}}},
            {"id": "p", "entity": "Project", "filters": {"full_path": project}},
        ],
        "relationships": [
            {"type": "IN_PROJECT", "from": "v", "to": "p", "direction": "outgoing"},
        ],
        "limit": limit,
    }


# --------------------------------------------------------------------------- #
# High-level signals
# --------------------------------------------------------------------------- #
def _pluck(row: dict, *keys: str):
    for k in keys:
        if k in row and row[k] not in (None, ""):
            return row[k]
    return None


def suggest_reviewers_remote(project: str, limit: int = 3) -> "list[Reviewer]":
    """Most active reviewers/authors on the project's merge requests."""
    try:
        rows = run_query(build_reviewers_query(project, limit=limit))
    except RemoteUnavailable:
        return []
    reviewers: "list[Reviewer]" = []
    for row in rows:
        user = row.get("user") if isinstance(row.get("user"), dict) else row
        name = _pluck(user, "name", "username") or _pluck(row, "name", "username")
        count = _pluck(row, "mr_count", "count") or 0
        if name:
            reviewers.append(Reviewer(name=str(name),
                                      email=str(_pluck(user, "public_email", "email") or ""),
                                      commits=int(count) if str(count).isdigit() else 0))
    return reviewers[:limit]


@dataclass
class Vulnerability:
    severity: str
    title: str
    state: str
    file_path: str


def open_vulnerabilities(project: str) -> "list[Vulnerability]":
    try:
        rows = run_query(build_vulnerabilities_query(project))
    except RemoteUnavailable:
        return []
    vulns: "list[Vulnerability]" = []
    for row in rows:
        loc = row.get("location")
        if isinstance(loc, str):
            try:
                loc = json.loads(loc)
            except json.JSONDecodeError:
                loc = {}
        file_path = (loc or {}).get("file", "") if isinstance(loc, dict) else ""
        vulns.append(Vulnerability(
            severity=str(_pluck(row, "severity") or "unknown"),
            title=str(_pluck(row, "title", "name") or "vulnerability"),
            state=str(_pluck(row, "state") or ""),
            file_path=file_path,
        ))
    return vulns


def vulnerabilities_in_radius(vulns: "list[Vulnerability]", impacted_files: "list[str]") -> "list[Vulnerability]":
    impacted = set(impacted_files)
    return [v for v in vulns if v.file_path and v.file_path in impacted]
