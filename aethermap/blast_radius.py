"""Compute the blast radius of a change from the Orbit Knowledge Graph.

The graph stores a `gl_edge(source_id, relationship_kind, target_id, ...)` table.
A `CALLS` edge means *source calls target*; an `EXTENDS` edge means
*source (subclass) extends target (base)*. So if a change lands on some
definition, everything *impacted* by it is found by walking those edges
**backwards** -- from the changed definition to its callers, to their callers,
and so on. That reverse-reachable set is the blast radius.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .orbit_client import OrbitClient

# Edge kinds along which a change propagates impact to the *source*.
IMPACT_EDGES = ("CALLS", "EXTENDS")
DEFAULT_MAX_DEPTH = 6

_LINE_SPEC = re.compile(r":\d")


# --------------------------------------------------------------------------- #
# Change specs
# --------------------------------------------------------------------------- #
@dataclass
class ChangeSpec:
    """A changed file, optionally narrowed to specific line ranges (hunks)."""

    path: str
    ranges: "list[tuple[int, int]]" = field(default_factory=list)


def parse_change_spec(raw: str) -> ChangeSpec:
    """Parse ``path`` or ``path:START-END[,START-END]`` into a ChangeSpec.

    Repo-relative paths never contain a colon, so a colon followed by a digit
    unambiguously marks the start of a line-range suffix.
    """
    norm = raw.replace("\\", "/").strip()
    if _LINE_SPEC.search(norm):
        path, _, spec = norm.rpartition(":")
        ranges: "list[tuple[int, int]]" = []
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            if "-" in part:
                lo, hi = part.split("-", 1)
                ranges.append((int(lo), int(hi)))
            else:
                line = int(part)
                ranges.append((line, line))
        return ChangeSpec(path, ranges)
    return ChangeSpec(norm, [])


# --------------------------------------------------------------------------- #
# Test-path heuristics
# --------------------------------------------------------------------------- #
_TEST_DIRS = {"test", "tests", "spec", "specs", "__tests__"}


def is_test_path(path: str) -> bool:
    p = path.replace("\\", "/").lower()
    segments = p.split("/")
    if any(seg in _TEST_DIRS for seg in segments):
        return True
    name = segments[-1] if segments else p
    return (
        name.startswith("test_")
        or name.startswith("test.")
        or "_test." in name
        or ".test." in name
        or ".spec." in name
    )


# --------------------------------------------------------------------------- #
# Result model
# --------------------------------------------------------------------------- #
@dataclass
class ImpactedDef:
    id: int
    file_path: str
    name: str
    fqn: str
    definition_type: str
    depth: int


@dataclass
class ImpactedFile:
    path: str
    impacted_defs: int
    nearest_depth: int
    is_test: bool


@dataclass
class Hotspot:
    id: int
    name: str
    fqn: str
    file_path: str
    definition_type: str
    callers: int


@dataclass
class Risk:
    tier: str  # LOW | MEDIUM | HIGH | CRITICAL
    score: int
    reasons: "list[str]"


@dataclass
class BlastRadius:
    changed_files: "list[str]"
    seed_def_count: int
    impacted: "list[ImpactedDef]"
    hotspots: "list[Hotspot]"
    edges: "list[dict]"

    @property
    def impacted_files(self) -> "list[ImpactedFile]":
        rollup: "dict[str, ImpactedFile]" = {}
        for d in self.impacted:
            existing = rollup.get(d.file_path)
            if existing is None:
                rollup[d.file_path] = ImpactedFile(
                    path=d.file_path,
                    impacted_defs=1,
                    nearest_depth=d.depth,
                    is_test=is_test_path(d.file_path),
                )
            else:
                existing.impacted_defs += 1
                existing.nearest_depth = min(existing.nearest_depth, d.depth)
        return sorted(rollup.values(), key=lambda f: (-f.impacted_defs, f.path))

    @property
    def total_impacted_defs(self) -> int:
        return len(self.impacted)

    def untested_zone(self) -> "list[ImpactedDef]":
        """Impacted source definitions with no test exercising them in the radius.

        A definition counts as *exercised* when some test-file definition in the
        impact set reaches it along call direction (a `CALLS` edge means source
        calls target, so anything reachable from a test node is executed by that
        test). Everything else in the blast radius would break with no test in
        this subgraph noticing. Scoped to the radius: a symbol may still be
        covered by an unrelated test elsewhere -- this flags where the *blast
        zone itself* is unprotected.
        """
        test_ids = {d.id for d in self.impacted if is_test_path(d.file_path)}
        adjacency: "dict[int, list[int]]" = {}
        for e in self.edges:
            adjacency.setdefault(e["source"], []).append(e["target"])
        exercised = set(test_ids)
        stack = list(test_ids)
        while stack:
            node = stack.pop()
            for callee in adjacency.get(node, ()):
                if callee not in exercised:
                    exercised.add(callee)
                    stack.append(callee)
        unprotected = [
            d for d in self.impacted
            if d.id not in exercised and not is_test_path(d.file_path)
        ]
        unprotected.sort(key=lambda d: (d.depth, d.file_path, d.name))
        return unprotected

    @property
    def downstream_defs(self) -> int:
        """Impacted definitions excluding the seeds themselves."""
        return sum(1 for d in self.impacted if d.depth > 0)

    @property
    def max_depth(self) -> int:
        return max((d.depth for d in self.impacted), default=0)

    def to_graph(self, max_nodes: "int | None" = None) -> dict:
        """Export the impact subgraph for the visualizer.

        Orbit's node ids are int64 and overflow JavaScript's safe-integer range,
        so they are remapped to compact 0..N indices that survive a round trip
        through ``JSON.parse`` in the browser. When ``max_nodes`` is set and the
        impact set is larger, the graph is trimmed to the most relevant nodes
        (seeds first, then shallowest, then most-connected) so a huge blast
        radius still renders as a readable map.
        """
        unprotected_ids = {d.id for d in self.untested_zone()}
        impacted = self.impacted
        capped = False
        if max_nodes and len(impacted) > max_nodes:
            degree: "dict[int, int]" = {}
            for e in self.edges:
                degree[e["source"]] = degree.get(e["source"], 0) + 1
                degree[e["target"]] = degree.get(e["target"], 0) + 1
            ranked = sorted(
                impacted,
                key=lambda d: (0 if d.depth == 0 else 1, d.depth, -degree.get(d.id, 0)),
            )
            keep = {d.id for d in ranked[:max_nodes]}
            impacted = [d for d in self.impacted if d.id in keep]
            capped = True

        index = {d.id: i for i, d in enumerate(impacted)}
        nodes = [
            {
                "id": index[d.id],
                "label": d.name,
                "fqn": d.fqn,
                "file": d.file_path,
                "type": d.definition_type,
                "depth": d.depth,
                "seed": d.depth == 0,
                "test": is_test_path(d.file_path),
                "untested": d.id in unprotected_ids,
            }
            for d in impacted
        ]
        edges = [
            {"source": index[e["source"]], "target": index[e["target"]], "kind": e["kind"]}
            for e in self.edges
            if e["source"] in index and e["target"] in index
        ]
        return {
            "nodes": nodes,
            "edges": edges,
            "meta": {
                "changed_files": self.changed_files,
                "seed_defs": self.seed_def_count,
                "impacted_defs": self.total_impacted_defs,
                "downstream_defs": self.downstream_defs,
                "max_depth": self.max_depth,
                "shown_defs": len(nodes),
                "capped": capped,
                "untested_defs": len(unprotected_ids),
            },
        }


# --------------------------------------------------------------------------- #
# Core analysis
# --------------------------------------------------------------------------- #
def _seed_where(specs: "list[ChangeSpec]") -> str:
    conditions: "list[str]" = []
    for spec in specs:
        path = spec.path.replace("'", "''")
        if spec.ranges:
            overlaps = " OR ".join(
                f"(start_line <= {int(hi)} AND end_line >= {int(lo)})"
                for lo, hi in spec.ranges
            )
            conditions.append(f"(file_path = '{path}' AND ({overlaps}))")
        else:
            conditions.append(f"file_path = '{path}'")
    return " OR ".join(conditions) if conditions else "FALSE"


def analyze(
    client: OrbitClient,
    specs: "list[ChangeSpec]",
    max_depth: int = DEFAULT_MAX_DEPTH,
) -> BlastRadius:
    """Trace the blast radius of `specs` through the Knowledge Graph."""
    where = _seed_where(specs)
    changed_files = list(dict.fromkeys(spec.path for spec in specs))

    seed_ids = [r["id"] for r in client.sql(f"SELECT id FROM gl_definition WHERE {where}")]
    if not seed_ids:
        return BlastRadius(changed_files, 0, [], [], [])

    # One traversal CTE shared by every follow-up query. Re-running it is much
    # cheaper than materializing tens of thousands of ids into IN-lists (which
    # also overflow OS command-line limits on big graphs).
    impacted_cte = f"""
        WITH RECURSIVE impacted(id, depth) AS (
            SELECT id, 0 FROM gl_definition WHERE {where}
            UNION
            SELECT e.source_id, i.depth + 1
            FROM gl_edge e
            JOIN impacted i ON e.target_id = i.id
            WHERE e.relationship_kind IN ('CALLS', 'EXTENDS')
              AND e.source_kind = 'Definition'
              AND i.depth < {int(max_depth)}
        ),
        ids AS (SELECT id, MIN(depth) AS depth FROM impacted GROUP BY id)
    """

    impacted_rows = client.sql(
        impacted_cte
        + """
        SELECT d.id AS id, d.file_path AS file_path, d.name AS name, d.fqn AS fqn,
               d.definition_type AS definition_type, i.depth AS depth
        FROM ids i
        JOIN gl_definition d ON i.id = d.id
        """
    )
    impacted = [
        ImpactedDef(
            id=r["id"],
            file_path=r["file_path"],
            name=r["name"],
            fqn=r["fqn"],
            definition_type=r["definition_type"],
            depth=r["depth"],
        )
        for r in impacted_rows
    ]

    edge_rows = client.sql(
        impacted_cte
        + """
        SELECT e.source_id AS source_id, e.target_id AS target_id,
               e.relationship_kind AS relationship_kind
        FROM gl_edge e
        JOIN ids s ON e.source_id = s.id
        JOIN ids t ON e.target_id = t.id
        WHERE e.relationship_kind IN ('CALLS', 'EXTENDS')
        """
    )
    edges = [
        {"source": r["source_id"], "target": r["target_id"], "kind": r["relationship_kind"]}
        for r in edge_rows
    ]

    hotspot_rows = client.sql(
        impacted_cte
        + """
        SELECT d.id AS id, d.name AS name, d.fqn AS fqn, d.file_path AS file_path,
               d.definition_type AS definition_type, COUNT(*) AS callers
        FROM gl_edge e
        JOIN ids t ON e.target_id = t.id
        JOIN gl_definition d ON e.target_id = d.id
        WHERE e.relationship_kind = 'CALLS' AND e.target_kind = 'Definition'
        GROUP BY d.id, d.name, d.fqn, d.file_path, d.definition_type
        ORDER BY callers DESC
        LIMIT 8
        """
    )
    hotspots = [
        Hotspot(
            id=r["id"],
            name=r["name"],
            fqn=r["fqn"],
            file_path=r["file_path"],
            definition_type=r["definition_type"],
            callers=r["callers"],
        )
        for r in hotspot_rows
    ]

    return BlastRadius(
        changed_files=changed_files,
        seed_def_count=len(seed_ids),
        impacted=impacted,
        hotspots=hotspots,
        edges=edges,
    )


def classify_risk(br: BlastRadius) -> Risk:
    """Turn a blast radius into a LOW/MEDIUM/HIGH/CRITICAL tier with reasons."""
    files = br.impacted_files
    src_files = [f for f in files if not f.is_test]
    test_files = [f for f in files if f.is_test]
    n_src = len(src_files)
    n_defs = br.downstream_defs
    depth = br.max_depth

    score = n_src * 6 + n_defs + depth * 3

    if n_src >= 8 or n_defs >= 60:
        tier = "CRITICAL"
    elif n_src >= 4 or n_defs >= 25:
        tier = "HIGH"
    elif n_src >= 2 or n_defs >= 8:
        tier = "MEDIUM"
    else:
        tier = "LOW"

    reasons = [f"{n_defs} downstream definitions across {n_src} source file(s)"]
    if depth >= 3:
        reasons.append(f"impact propagates {depth} call-levels deep")
    if test_files:
        reasons.append(f"{len(test_files)} test file(s) already exercise this code")
    elif n_src >= 2:
        reasons.append("no test files in the impact set — consider adding coverage")
    return Risk(tier=tier, score=score, reasons=reasons)
