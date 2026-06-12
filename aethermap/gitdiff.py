"""Derive change specs from a git diff.

This is what turns AetherMap into a merge-request automation: instead of being
handed file:line ranges, it reads them straight from a branch comparison, the
same way a CI job or a Duo flow gets an MR's diff.
"""
from __future__ import annotations

import re
import subprocess

from .blast_radius import ChangeSpec

# New-side of a unified-diff hunk header: @@ -old,n +new,n @@
_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def changed_specs_from_git(
    repo_path: str,
    base: str,
    head: "str | None" = None,
) -> "list[ChangeSpec]":
    """Return the changed files and line ranges between two git refs.

    With ``head`` set, compares ``base...head`` (merge-base diff, i.e. what the
    branch introduced). With ``head`` omitted, compares ``base`` against the
    working tree -- handy for reviewing local edits before they are committed.
    """
    args = ["git", "-C", repo_path, "diff", "--unified=0", "--no-color"]
    args.append(f"{base}...{head}" if head else base)
    args += ["--"]

    result = subprocess.run(
        args, capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if result.returncode != 0:
        raise RuntimeError(f"git diff failed: {result.stderr.strip()}")

    by_file: "dict[str, list[tuple[int, int]]]" = {}
    current: "str | None" = None
    for line in result.stdout.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            if path == "/dev/null":
                current = None
            else:
                current = path[2:] if path[:2] in ("a/", "b/") else path
                by_file.setdefault(current, [])
        elif current and line.startswith("@@"):
            match = _HUNK.match(line)
            if not match:
                continue
            start = int(match.group(1))
            count = int(match.group(2)) if match.group(2) is not None else 1
            if start == 0:
                continue  # pure deletion against an empty new side
            end = start if count == 0 else start + count - 1
            by_file[current].append((start, end))

    return [ChangeSpec(path=path, ranges=ranges) for path, ranges in by_file.items() if ranges]
