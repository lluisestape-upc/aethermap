"""Orbit *remote* signals - the SDLC half of the Knowledge Graph.

Orbit Local covers the code graph (CALLS/EXTENDS). The remote Knowledge Graph
on a provisioned/Knowledge-Graph-enabled namespace also holds the SDLC entities
- merge requests, reviewers, pipelines, vulnerabilities - across six ontology
domains. This adapter fuses both halves so AetherMap can answer questions a
static analyzer never could:

  - reviewers ranked by real merge-request participation (REVIEWER / APPROVED /
    AUTHORED edges to MergeRequest), not just `git log`
  - open vulnerabilities overlaid on the blast radius

Queries are expressed in Orbit's official query DSL and run through
`glab orbit remote query - --format raw`. The request body is the documented
envelope `{"query": <DSL object>, "response_format": "raw"}`; the inner DSL
object is schema-validated against `docs/orbit_remote_dsl.json` (see
`examples/remote/`). The endpoint sits behind a per-user `knowledge_graph`
feature flag; when it is unavailable, or the namespace isn't indexed yet, every
call returns empty and the caller falls back to local heuristics.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .reviewers import Reviewer

_DSL_SCHEMA = Path(__file__).resolve().parent.parent / "docs" / "orbit_remote_dsl.json"


class RemoteUnavailable(RuntimeError):
    """The remote Knowledge Graph endpoint is not usable for this user/namespace."""


def _glab() -> "str | None":
    return shutil.which("glab") or shutil.which("glab.exe")


def remote_available() -> bool:
    """True when the remote graph answers (service up *and* flag enabled)."""
    exe = _glab()
    if not exe:
        return False
    r = subprocess.run([exe, "orbit", "remote", "status"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode == 0 and "healthy" in (r.stdout or "").lower()


def validate_query(query: dict) -> None:
    """Best-effort offline validation of the inner DSL object against the schema.

    No-op if `jsonschema` or the schema file is unavailable, keeping the package
    free of hard runtime dependencies.
    """
    try:
        import jsonschema  # type: ignore
    except ImportError:
        return
    if not _DSL_SCHEMA.exists():
        return
    schema = json.loads(_DSL_SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(query)


def run_query(query: dict) -> dict:
    """Execute an Orbit DSL query against the remote graph; return the `result`.

    `query` is the inner DSL object (``{"query_type": ..., ...}``). It is wrapped
    in the documented envelope and sent with ``--format raw`` so the server
    returns JSON. Returns the ``result`` object (with ``nodes`` / ``edges`` /
    ``rows``), or raises `RemoteUnavailable`.
    """
    exe = _glab()
    if not exe:
        raise RemoteUnavailable("glab not found")
    validate_query(query)
    body = {"query": query, "response_format": "raw"}
    proc = subprocess.run(
        [exe, "orbit", "remote", "query", "-", "--format", "raw"],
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
        return {}
    return payload.get("result", payload)


# --------------------------------------------------------------------------- #
# Query builders (inner DSL objects; schema-validated; see examples/remote/)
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
        if isinstance(row, dict) and k in row and row[k] not in (None, ""):
            return row[k]
    return None


def suggest_reviewers_remote(project: str, limit: int = 3) -> "list[Reviewer]":
    """Most active reviewers/authors on the project's merge requests."""
    try:
        result = run_query(build_reviewers_query(project, limit=limit))
    except RemoteUnavailable:
        return []
    rows = result.get("rows") or result.get("nodes") or []
    reviewers: "list[Reviewer]" = []
    for row in rows:
        user = row.get("user") if isinstance(row.get("user"), dict) else row
        name = _pluck(user, "name", "username") or _pluck(row, "name", "username")
        count = _pluck(row, "mr_count", "count") or 0
        if name:
            reviewers.append(Reviewer(
                name=str(name),
                email=str(_pluck(user, "public_email", "email") or ""),
                commits=int(count) if str(count).isdigit() else 0,
            ))
    return reviewers[:limit]


@dataclass
class Vulnerability:
    severity: str
    title: str
    state: str
    file_path: str


def open_vulnerabilities(project: str) -> "list[Vulnerability]":
    try:
        result = run_query(build_vulnerabilities_query(project))
    except RemoteUnavailable:
        return []
    nodes = result.get("nodes") or result.get("rows") or []
    vulns: "list[Vulnerability]" = []
    for row in nodes:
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
