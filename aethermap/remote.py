"""Orbit *remote* signals — the SDLC half of the Knowledge Graph.

Orbit Local covers the code graph (CALLS/EXTENDS). The remote Knowledge Graph
on a provisioned GitLab project also holds the SDLC entities — merge requests,
contributors, pipelines, vulnerabilities. This adapter pulls those signals
through `glab` so AetherMap can fuse both halves:

  - reviewers from real merge-request history (not just `git log`)
  - open vulnerabilities overlaid on the blast radius

Everything degrades gracefully: each call returns an empty result if `glab`
isn't authenticated or the project isn't provisioned, and callers fall back to
local heuristics. EXPERIMENTAL — exercised end-to-end only on provisioned
projects.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass

from .reviewers import Reviewer


def _glab(*args: str) -> "str | None":
    exe = shutil.which("glab") or shutil.which("glab.exe")
    if not exe:
        return None
    result = subprocess.run(
        [exe, *args], capture_output=True, text=True,
        encoding="utf-8", errors="replace",
    )
    return result.stdout if result.returncode == 0 else None


def remote_available() -> bool:
    """True when the remote Knowledge Graph answers for the current project."""
    return _glab("orbit", "remote", "status") is not None


def suggest_reviewers_remote(project: str, files: "list[str]", limit: int = 3) -> "list[Reviewer]":
    """Rank reviewers by recent *merged MR* participation touching `files`.

    Uses merged merge requests as the ownership signal — closer to "who can
    approve this" than raw commit authorship.
    """
    out = _glab(
        "api",
        f"projects/{project.replace('/', '%2F')}/merge_requests"
        "?state=merged&order_by=updated_at&per_page=100",
    )
    if not out:
        return []
    try:
        mrs = json.loads(out)
    except json.JSONDecodeError:
        return []

    prefixes = tuple({f.rsplit("/", 1)[0] for f in files if "/" in f})
    tally: "Counter[str]" = Counter()
    for mr in mrs:
        title = (mr.get("title") or "").lower()
        author = (mr.get("author") or {}).get("name")
        if not author:
            continue
        # Cheap relevance: MR title mentions an impacted directory or file stem.
        stems = {f.rsplit("/", 1)[-1].split(".")[0] for f in files}
        if any(p.split("/")[-1] in title for p in prefixes) or any(s in title for s in stems):
            tally[author] += 2
        else:
            tally[author] += 0  # participation without relevance signal
    return [Reviewer(name=n, email="", commits=c) for n, c in tally.most_common(limit) if c > 0]


@dataclass
class Vulnerability:
    severity: str
    title: str
    file_path: str


def open_vulnerabilities(project: str) -> "list[Vulnerability]":
    """Open vulnerabilities with a file location, for overlaying on the map."""
    out = _glab(
        "api",
        f"projects/{project.replace('/', '%2F')}/vulnerabilities?per_page=100",
    )
    if not out:
        return []
    try:
        items = json.loads(out)
    except json.JSONDecodeError:
        return []
    vulns: "list[Vulnerability]" = []
    for item in items:
        loc = (item.get("location") or {}).get("file") or ""
        if item.get("state") in (None, "detected", "confirmed"):
            vulns.append(
                Vulnerability(
                    severity=item.get("severity", "unknown"),
                    title=item.get("title", item.get("name", "vulnerability")),
                    file_path=loc,
                )
            )
    return vulns


def vulnerabilities_in_radius(
    vulns: "list[Vulnerability]", impacted_files: "list[str]"
) -> "list[Vulnerability]":
    impacted = set(impacted_files)
    return [v for v in vulns if v.file_path in impacted]
