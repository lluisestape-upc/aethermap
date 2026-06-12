"""Command-line entry point for AetherMap."""
from __future__ import annotations

import argparse
import json
import sys

from .blast_radius import analyze, classify_risk, parse_change_spec
from .gitdiff import changed_specs_from_git
from .orbit_client import OrbitClient
from .report import render_markdown
from .reviewers import suggest_reviewers
from .viz import write_html


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aethermap",
        description="Visual blast-radius reviewer powered by the GitLab Orbit Knowledge Graph.",
    )
    parser.add_argument(
        "--changed",
        nargs="+",
        metavar="PATH[:START-END]",
        help="Changed files, optionally narrowed to line ranges, e.g. "
        "src/app/models.py:732-790",
    )
    parser.add_argument(
        "--diff",
        nargs="+",
        metavar="REF",
        help="Derive changed hunks from git: --diff BASE [HEAD]. With HEAD, "
        "compares BASE...HEAD; without it, BASE vs the working tree. Requires --repo.",
    )
    parser.add_argument("--repo", help="Repo path; required for --diff and for reviewer suggestions.")
    parser.add_argument("--db", help="Orbit DuckDB path (default: ~/.orbit/graph.duckdb).")
    parser.add_argument("--max-depth", type=int, default=6, help="Max call-graph traversal depth.")
    parser.add_argument(
        "--max-nodes",
        type=int,
        default=0,
        metavar="N",
        help="Cap the rendered impact graph to N nodes (0 = no cap). Keeps seeds, "
        "then shallowest and most-connected.",
    )
    parser.add_argument("--graph", metavar="FILE", help="Write the impact subgraph JSON here.")
    parser.add_argument(
        "--html",
        metavar="FILE",
        help="Write a standalone interactive impact map (HTML) here.",
    )
    parser.add_argument(
        "--png",
        metavar="FILE",
        help="Write a static PNG snapshot of the impact map here (no browser needed).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON instead of a Markdown report.",
    )
    return parser


def main(argv: "list[str] | None" = None) -> int:
    # The report uses Unicode (emoji, box drawing); make sure we can emit it
    # even on legacy Windows consoles (cp1252).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass

    parser = build_parser()
    args = parser.parse_args(argv)

    if args.diff:
        if not args.repo:
            parser.error("--diff requires --repo")
        base = args.diff[0]
        head = args.diff[1] if len(args.diff) > 1 else None
        specs = changed_specs_from_git(args.repo, base, head)
    elif args.changed:
        specs = [parse_change_spec(s) for s in args.changed]
    else:
        parser.error("provide --changed (files) or --diff (git refs)")

    if not specs:
        print("[aethermap] no changed code found to analyze.", file=sys.stderr)
        return 0

    client = OrbitClient(db=args.db)
    br = analyze(client, specs, max_depth=args.max_depth)
    risk = classify_risk(br)
    src_files = [f.path for f in br.impacted_files if not f.is_test]
    reviewers = suggest_reviewers(args.repo, src_files) if args.repo else []

    if args.graph or args.html or args.png:
        graph = br.to_graph(max_nodes=args.max_nodes or None)
        graph["meta"]["risk"] = {"tier": risk.tier, "score": risk.score, "reasons": risk.reasons}
        if args.graph:
            with open(args.graph, "w", encoding="utf-8") as handle:
                json.dump(graph, handle, indent=2)
            print(f"[aethermap] wrote impact subgraph to {args.graph}", file=sys.stderr)
        if args.html:
            write_html(graph, args.html)
            print(f"[aethermap] wrote impact map to {args.html}", file=sys.stderr)
        if args.png:
            from .snapshot import write_snapshot

            write_snapshot(graph, args.png)
            print(f"[aethermap] wrote PNG snapshot to {args.png}", file=sys.stderr)

    if args.json:
        payload = {
            "risk": {"tier": risk.tier, "score": risk.score, "reasons": risk.reasons},
            "changed_files": br.changed_files,
            "seed_defs": br.seed_def_count,
            "downstream_defs": br.downstream_defs,
            "max_depth": br.max_depth,
            "impacted_files": [vars(f) for f in br.impacted_files],
            "hotspots": [vars(h) for h in br.hotspots],
            "reviewers": [vars(r) for r in reviewers],
            "untested_zone": [
                {"fqn": d.fqn, "file": d.file_path, "depth": d.depth}
                for d in br.untested_zone()
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(render_markdown(br, risk, reviewers))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
