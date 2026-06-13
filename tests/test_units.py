"""Unit tests for AetherMap's pure logic (no Orbit graph required).

Run with:  python tests/test_units.py -v   (or `pytest`)
"""
from __future__ import annotations

import unittest

from aethermap.blast_radius import (
    BlastRadius,
    ImpactedDef,
    classify_risk,
    is_test_path,
    parse_change_spec,
)


def _impacted(n_per_file, depth, prefix, start_id=1, is_test=False):
    """Build `n_per_file` impacted defs spread over a few files."""
    defs = []
    cid = start_id
    for f in range(len(n_per_file)):
        folder = "tests" if is_test else "src"
        path = f"{folder}/{prefix}_{f}.py"
        for _ in range(n_per_file[f]):
            defs.append(
                ImpactedDef(id=cid, file_path=path, name=f"d{cid}",
                            fqn=f"m.{path}.d{cid}", definition_type="Function", depth=depth)
            )
            cid += 1
    return defs


def _radius(seed_file, downstream):
    seed = ImpactedDef(id=0, file_path=seed_file, name="seed", fqn="m.seed",
                       definition_type="Function", depth=0)
    return BlastRadius(changed_files=[seed_file], seed_def_count=1,
                       impacted=[seed] + downstream, hotspots=[], edges=[])


class ParseChangeSpec(unittest.TestCase):
    def test_plain_path(self):
        spec = parse_change_spec("src/a.py")
        self.assertEqual(spec.path, "src/a.py")
        self.assertEqual(spec.ranges, [])

    def test_ranges(self):
        spec = parse_change_spec("src/a.py:10-20,30")
        self.assertEqual(spec.path, "src/a.py")
        self.assertEqual(spec.ranges, [(10, 20), (30, 30)])

    def test_backslashes_normalised(self):
        spec = parse_change_spec("src\\a.py:5")
        self.assertEqual(spec.path, "src/a.py")
        self.assertEqual(spec.ranges, [(5, 5)])


class IsTestPath(unittest.TestCase):
    def test_positive(self):
        for p in ("tests/test_x.py", "spec/foo.py", "src/foo_test.py", "a/__tests__/b.js"):
            self.assertTrue(is_test_path(p), p)

    def test_negative(self):
        for p in ("src/requests/models.py", "src/contest.py", "lib/latest.py"):
            self.assertFalse(is_test_path(p), p)


class ClassifyRisk(unittest.TestCase):
    def test_low(self):
        # One downstream def, in the same file as the seed -> a single source file.
        downstream = [ImpactedDef(id=1, file_path="src/a.py", name="d1", fqn="m.d1",
                                  definition_type="Function", depth=1)]
        br = _radius("src/a.py", downstream)
        self.assertEqual(classify_risk(br).tier, "LOW")

    def test_medium(self):
        br = _radius("src/a.py", _impacted([5, 5], depth=1, prefix="x"))
        self.assertEqual(classify_risk(br).tier, "MEDIUM")

    def test_high_by_defs(self):
        br = _radius("src/a.py", _impacted([15, 15], depth=2, prefix="x"))
        self.assertEqual(classify_risk(br).tier, "HIGH")

    def test_critical_by_defs(self):
        br = _radius("src/a.py", _impacted([30, 30], depth=3, prefix="x"))
        self.assertEqual(classify_risk(br).tier, "CRITICAL")

    def test_critical_by_breadth(self):
        # 8 source files, few defs each -> CRITICAL via n_src >= 8
        br = _radius("src/a.py", _impacted([1] * 8, depth=1, prefix="b"))
        self.assertEqual(classify_risk(br).tier, "CRITICAL")

    def test_tests_dont_count_as_source(self):
        br = _radius("src/a.py", _impacted([1] * 8, depth=1, prefix="t", is_test=True))
        # all impacted are test files -> not CRITICAL by source breadth
        self.assertIn(classify_risk(br).tier, ("LOW", "MEDIUM"))


class UntestedZone(unittest.TestCase):
    def _def(self, id, file, depth):
        return ImpactedDef(id=id, file_path=file, name=f"d{id}", fqn=f"m.d{id}",
                           definition_type="Function", depth=depth)

    def test_partitions_exercised_vs_not(self):
        # seed(0) <- a(1) <- test(2);  b(3) calls seed but nothing tests b.
        impacted = [
            self._def(0, "src/core.py", 0),
            self._def(1, "src/a.py", 1),
            self._def(2, "tests/test_a.py", 2),
            self._def(3, "src/b.py", 1),
        ]
        edges = [
            {"source": 1, "target": 0, "kind": "CALLS"},   # a calls seed
            {"source": 2, "target": 1, "kind": "CALLS"},   # test calls a
            {"source": 3, "target": 0, "kind": "CALLS"},   # b calls seed
        ]
        br = BlastRadius(changed_files=["src/core.py"], seed_def_count=1,
                         impacted=impacted, hotspots=[], edges=edges)
        unprotected = {d.id for d in br.untested_zone()}
        # test(2) reaches a(1) and seed(0); only b(3) is unprotected.
        self.assertEqual(unprotected, {3})

    def test_no_tests_means_everything_unprotected(self):
        impacted = [self._def(0, "src/core.py", 0), self._def(1, "src/a.py", 1)]
        edges = [{"source": 1, "target": 0, "kind": "CALLS"}]
        br = BlastRadius(changed_files=["src/core.py"], seed_def_count=1,
                         impacted=impacted, hotspots=[], edges=edges)
        self.assertEqual({d.id for d in br.untested_zone()}, {0, 1})

    def test_untested_flag_in_graph_export(self):
        impacted = [
            self._def(0, "src/core.py", 0),
            self._def(1, "src/a.py", 1),
            self._def(2, "tests/test_a.py", 2),
        ]
        edges = [
            {"source": 1, "target": 0, "kind": "CALLS"},
            {"source": 2, "target": 1, "kind": "CALLS"},
        ]
        br = BlastRadius(changed_files=["src/core.py"], seed_def_count=1,
                         impacted=impacted, hotspots=[], edges=edges)
        g = br.to_graph()
        flags = {n["label"]: n["untested"] for n in g["nodes"]}
        self.assertFalse(flags["d0"])  # exercised via test -> a -> seed
        self.assertFalse(flags["d1"])
        self.assertFalse(flags["d2"])  # test files are never "untested"
        self.assertEqual(g["meta"]["untested_defs"], 0)


class ToGraph(unittest.TestCase):
    def test_id_remap_and_edge_filter(self):
        big = [
            ImpactedDef(id=8222546706955726079, file_path="src/a.py", name="A",
                        fqn="m.A", definition_type="Class", depth=0),
            ImpactedDef(id=878167452801095148, file_path="src/b.py", name="B",
                        fqn="m.B", definition_type="Method", depth=1),
        ]
        br = BlastRadius(
            changed_files=["src/a.py"], seed_def_count=1, impacted=big, hotspots=[],
            edges=[
                {"source": 878167452801095148, "target": 8222546706955726079, "kind": "CALLS"},
                {"source": 999, "target": 8222546706955726079, "kind": "CALLS"},  # dangling
            ],
        )
        g = br.to_graph()
        ids = [n["id"] for n in g["nodes"]]
        self.assertEqual(ids, [0, 1])  # remapped to compact indices
        self.assertTrue(all(i <= 2**53 for i in ids))  # JS-safe
        self.assertEqual(len(g["edges"]), 1)  # dangling edge dropped
        self.assertEqual(g["edges"][0], {"source": 1, "target": 0, "kind": "CALLS"})
        self.assertEqual(g["meta"]["downstream_defs"], 1)


class Snapshot(unittest.TestCase):
    def _graph(self):
        return {
            "nodes": [
                {"id": 0, "label": "seed", "fqn": "m.seed", "file": "src/core.py",
                 "type": "Class", "depth": 0, "seed": True, "test": False, "untested": False},
                {"id": 1, "label": "a", "fqn": "m.a", "file": "src/a.py",
                 "type": "Function", "depth": 1, "seed": False, "test": False, "untested": True},
                {"id": 2, "label": "t", "fqn": "m.t", "file": "tests/test_a.py",
                 "type": "Function", "depth": 2, "seed": False, "test": True, "untested": False},
            ],
            "edges": [
                {"source": 1, "target": 0, "kind": "CALLS"},
                {"source": 2, "target": 1, "kind": "CALLS"},
            ],
            "meta": {"risk": {"tier": "HIGH"}},
        }

    def test_layout_deterministic(self):
        from aethermap.snapshot import layout

        nodes = self._graph()["nodes"]
        p1 = layout(nodes, 800, 600)
        p2 = layout(nodes, 800, 600)
        self.assertEqual(p1, p2)
        self.assertEqual(len(p1), 3)

    def test_render_produces_valid_png(self):
        from aethermap.snapshot import render_snapshot

        data = render_snapshot(self._graph(), width=320, height=200)
        self.assertTrue(data.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertGreater(len(data), 1000)
        # IHDR carries the requested dimensions (bytes 16-24).
        import struct

        w, h = struct.unpack(">II", data[16:24])
        self.assertEqual((w, h), (320, 200))


class RemoteQueries(unittest.TestCase):
    """The remote-graph query builders must be valid Orbit DSL."""

    def setUp(self):
        import importlib.util
        import json
        import os
        if importlib.util.find_spec("jsonschema") is None:
            self.skipTest("jsonschema not installed")
        schema_path = os.path.join(os.path.dirname(__file__), "..", "docs", "orbit_remote_dsl.json")
        if not os.path.exists(schema_path):
            self.skipTest("DSL schema not present")
        with open(schema_path, encoding="utf-8") as fh:
            self.schema = json.load(fh)

    def _validate(self, body):
        import jsonschema
        jsonschema.Draft202012Validator(self.schema).validate(body)

    def test_reviewers_query_is_valid_dsl(self):
        from aethermap.remote import build_reviewers_query
        self._validate(build_reviewers_query("group/project", limit=5))

    def test_vulnerabilities_query_is_valid_dsl(self):
        from aethermap.remote import build_vulnerabilities_query
        self._validate(build_vulnerabilities_query("group/project"))


if __name__ == "__main__":
    unittest.main()
