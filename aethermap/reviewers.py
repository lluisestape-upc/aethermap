"""Suggest reviewers for a change.

Local mode uses `git log` over the impacted source files as a stand-in for the
ownership signal. When AetherMap runs against a provisioned project, this is
swapped for an Orbit *remote* query that walks the graph's merge-request and
contributor edges -- see `aethermap/queries/contributors.sql` for that path.
"""
from __future__ import annotations

import subprocess
from collections import defaultdict
from dataclasses import dataclass

_BOT_MARKERS = ("[bot]", "bot@", "noreply", "gitlab-bot", "dependabot")


@dataclass
class Reviewer:
    name: str
    email: str
    commits: int


def _looks_like_bot(name: str, email: str) -> bool:
    blob = f"{name} {email}".lower()
    return any(marker in blob for marker in _BOT_MARKERS)


def suggest_reviewers(
    repo_path: "str | None",
    files: "list[str]",
    limit: int = 3,
    max_commits_per_file: int = 80,
) -> "list[Reviewer]":
    """Rank the most frequent recent authors across the impacted `files`."""
    if not repo_path or not files:
        return []

    tally: "dict[str, dict]" = defaultdict(lambda: {"commits": 0, "email": ""})
    for path in files:
        try:
            result = subprocess.run(
                [
                    "git", "-C", repo_path, "log",
                    f"-n{max_commits_per_file}", "--format=%an|%ae", "--", path,
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
        except OSError:
            continue
        if result.returncode != 0:
            continue
        for line in result.stdout.splitlines():
            if "|" not in line:
                continue
            name, email = (part.strip() for part in line.split("|", 1))
            if not name or _looks_like_bot(name, email):
                continue
            tally[name]["commits"] += 1
            tally[name]["email"] = email

    reviewers = [Reviewer(name, data["email"], data["commits"]) for name, data in tally.items()]
    reviewers.sort(key=lambda r: (-r.commits, r.name))
    return reviewers[:limit]
