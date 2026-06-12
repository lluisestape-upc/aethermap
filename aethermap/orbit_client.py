"""Thin wrapper around the Orbit local CLI (`orbit sql`).

AetherMap talks to the GitLab Knowledge Graph exclusively through Orbit's
official read-only SQL interface. That keeps a single code path that works
against any graph Orbit produces -- the local DuckDB graph during development,
and the provisioned project's graph in CI -- without ever embedding a database
driver or a private schema assumption beyond the public `gl_*` tables.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

DEFAULT_DB = Path.home() / ".orbit" / "graph.duckdb"


def resolve_orbit_command() -> "list[str]":
    """Return the command prefix that runs an Orbit SQL query.

    Prefers the `orbit` binary directly; falls back to the `glab orbit local`
    wrapper, which is convenient in CI where `glab` downloads and manages the
    binary for you.
    """
    override = os.environ.get("ORBIT_BIN")
    if override:
        return [override, "sql"]
    direct = shutil.which("orbit") or shutil.which("orbit.exe")
    if direct:
        return [direct, "sql"]
    localappdata = os.environ.get("LOCALAPPDATA")
    if localappdata:
        candidate = Path(localappdata) / "glab-cli" / "bin" / "orbit.exe"
        if candidate.exists():
            return [str(candidate), "sql"]
    glab = shutil.which("glab") or shutil.which("glab.exe")
    if glab:
        return [glab, "orbit", "local", "--yes", "sql"]
    raise FileNotFoundError(
        "Could not find `orbit` or `glab`. Run `glab orbit local --yes version` "
        "to install the Orbit binary, or set the ORBIT_BIN environment variable."
    )


class OrbitClient:
    """Runs read-only SQL against a local Orbit Knowledge Graph."""

    def __init__(
        self,
        db: "str | os.PathLike[str] | None" = None,
        command: "list[str] | None" = None,
    ) -> None:
        self.db = str(db) if db is not None else str(DEFAULT_DB)
        self.command = command or resolve_orbit_command()

    def sql(self, query: str) -> "list[dict]":
        """Execute `query` and return the rows as a list of dicts.

        Large queries are passed via a temp file (`-f`) instead of argv, which
        has hard length limits on Windows (~32K chars).
        """
        tmp_path = None
        if len(query) > 4000:
            fd, tmp_path = tempfile.mkstemp(suffix=".sql", text=True)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(query)
            args = [*self.command, "--db", self.db, "--format", "json", "-f", tmp_path]
        else:
            args = [*self.command, "--db", self.db, "--format", "json", query]
        try:
            result = subprocess.run(
                args, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
            )
        finally:
            if tmp_path:
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
        if result.returncode != 0:
            raise RuntimeError(
                f"orbit sql failed (exit {result.returncode}): {result.stderr.strip()}"
            )
        out = result.stdout.strip()
        if not out:
            return []
        try:
            return json.loads(out)
        except json.JSONDecodeError:
            # The glab wrapper can prepend a status line before the JSON array.
            start = out.find("[")
            if start > 0:
                return json.loads(out[start:])
            raise

    def manifest(self) -> "dict | None":
        """Return the indexed-repo manifest row, if the graph has one."""
        rows = self.sql(
            "SELECT repo_path, branch, commit_sha, status, last_indexed_at "
            "FROM _orbit_manifest LIMIT 1"
        )
        return rows[0] if rows else None
