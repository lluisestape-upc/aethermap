"""Back-test AetherMap against real regression history.

Hypothesis: changes that later had to be *reverted* (a cheap, objective proxy
for "this change broke something") carry a larger blast radius than ordinary
changes -- and AetherMap's risk tier would have surfaced that before merge.

Method:
 1. Mine `git log` for "This reverts commit <sha>" trailers; the referenced
    commits form the REGRESSION sample.
 2. Draw a seeded-random CONTROL sample of ordinary commits from the same
    range (same filters, no overlap with the regression set or the reverts).
 3. For each commit: check it out, rebuild the Orbit Knowledge Graph *at that
    commit*, trace the blast radius of exactly what the commit changed, and
    record AetherMap's verdict.
 4. Compare the two distributions.

Both samples are filtered to commits that touch at least one non-test Python
source file, so we compare like with like. Run:

    python tools/backtest.py /path/to/repo --reverted 20 --control 20
"""
from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aethermap.blast_radius import analyze, classify_risk, is_test_path  # noqa: E402
from aethermap.gitdiff import changed_specs_from_git  # noqa: E402
from aethermap.orbit_client import OrbitClient, resolve_orbit_command  # noqa: E402

REVERT_RE = re.compile(r"This reverts commit ([0-9a-f]{7,40})")


def git(repo: str, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", repo, *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:3])}... failed: {result.stderr.strip()[:300]}")
    return result.stdout


def commit_exists(repo: str, sha: str) -> bool:
    return subprocess.run(
        ["git", "-C", repo, "cat-file", "-e", f"{sha}^{{commit}}"],
        capture_output=True,
    ).returncode == 0


def touches_source_python(repo: str, sha: str) -> bool:
    try:
        out = git(repo, "show", "--name-only", "--format=", sha)
    except RuntimeError:
        return False
    for line in out.splitlines():
        path = line.strip()
        if path.endswith(".py") and not is_test_path(path) and not path.startswith("docs/"):
            return True
    return False


def is_merge(repo: str, sha: str) -> bool:
    out = git(repo, "rev-list", "--parents", "-n", "1", sha).split()
    return len(out) > 2


def mine_samples(repo: str, n_reverted: int, n_control: int, seed: int):
    log = git(repo, "log", "--format=%H%x01%B%x02")
    entries = [e for e in log.split("\x02") if e.strip()]
    all_shas: "list[str]" = []
    reverted: "list[str]" = []
    revert_commits: "set[str]" = set()
    for entry in entries:
        sha, _, body = entry.partition("\x01")
        sha = sha.strip()
        if not sha:
            continue
        all_shas.append(sha)
        match = REVERT_RE.search(body)
        if match:
            revert_commits.add(sha)
            reverted.append(match.group(1))

    regression: "list[str]" = []
    for sha in reverted:
        if len(regression) >= n_reverted:
            break
        if (commit_exists(repo, sha) and not is_merge(repo, sha)
                and touches_source_python(repo, sha)):
            regression.append(git(repo, "rev-parse", sha).strip())

    rng = random.Random(seed)
    exclude = set(regression) | revert_commits
    pool = [s for s in all_shas if s not in exclude]
    rng.shuffle(pool)
    control: "list[str]" = []
    for sha in pool:
        if len(control) >= n_control:
            break
        if not is_merge(repo, sha) and touches_source_python(repo, sha):
            control.append(sha)
    return regression, control


def evaluate_commit(repo: str, sha: str, orbit_cmd: "list[str]", db: str, max_depth: int):
    git(repo, "checkout", "-f", "--detach", sha)
    index_cmd = [orbit_cmd[0], "index", repo] if not orbit_cmd[0].endswith("glab.exe") else None
    if index_cmd is None:
        index_cmd = [*orbit_cmd[:-1], "index", repo]
    result = subprocess.run(index_cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"orbit index failed: {result.stderr.strip()[:200]}")

    specs = changed_specs_from_git(repo, f"{sha}^", sha)
    specs = [s for s in specs if s.path.endswith(".py")]
    client = OrbitClient(db=db)
    br = analyze(client, specs, max_depth=max_depth)
    risk = classify_risk(br)
    src_files = [f for f in br.impacted_files if not f.is_test]
    return {
        "sha": sha[:12],
        "tier": risk.tier,
        "score": risk.score,
        "downstream_defs": br.downstream_defs,
        "src_files": len(src_files),
        "max_depth": br.max_depth,
        "untested": len(br.untested_zone()),
        "changed_py_files": len(specs),
    }


def summarize(rows: "list[dict]") -> dict:
    if not rows:
        return {}
    tiers = [r["tier"] for r in rows]
    downstream = sorted(r["downstream_defs"] for r in rows)
    return {
        "n": len(rows),
        "tier_counts": {t: tiers.count(t) for t in ("LOW", "MEDIUM", "HIGH", "CRITICAL")},
        "pct_high_plus": round(100 * sum(t in ("HIGH", "CRITICAL") for t in tiers) / len(tiers)),
        "median_downstream": downstream[len(downstream) // 2],
        "mean_downstream": round(sum(downstream) / len(downstream), 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo")
    parser.add_argument("--reverted", type=int, default=20)
    parser.add_argument("--control", type=int, default=20)
    parser.add_argument("--max-depth", type=int, default=6)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", default="backtest_results.json")
    parser.add_argument("--restore", default="origin/main",
                        help="Ref to restore and re-index at the end.")
    args = parser.parse_args()

    repo = str(Path(args.repo).resolve())
    db = str(Path.home() / ".orbit" / "graph.duckdb")
    orbit_cmd = resolve_orbit_command()

    print(f"[backtest] mining samples from {repo} ...", flush=True)
    regression, control = mine_samples(repo, args.reverted, args.control, args.seed)
    print(f"[backtest] regression sample: {len(regression)}  control sample: {len(control)}",
          flush=True)

    results = {"regression": [], "control": []}
    todo = [("regression", s) for s in regression] + [("control", s) for s in control]
    t0 = time.time()

    def flush_results() -> dict:
        summary = {
            "regression": summarize(results["regression"]),
            "control": summarize(results["control"]),
        }
        payload = {"summary": summary, "rows": results,
                   "params": {"max_depth": args.max_depth, "seed": args.seed}}
        Path(args.out).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return summary

    for i, (group, sha) in enumerate(todo, 1):
        try:
            row = evaluate_commit(repo, sha, orbit_cmd, db, args.max_depth)
            results[group].append(row)
            print(f"[{i}/{len(todo)}] {group:10s} {row['sha']}  tier={row['tier']:8s} "
                  f"downstream={row['downstream_defs']:5d}  files={row['src_files']:4d}  "
                  f"({time.time() - t0:5.0f}s)", flush=True)
        except (RuntimeError, OSError) as exc:
            print(f"[{i}/{len(todo)}] {group:10s} {sha[:12]}  SKIPPED: {exc}", flush=True)
        flush_results()  # survive interruption with partial results intact

    summary = flush_results()
    print(json.dumps(summary, indent=2), flush=True)

    print(f"[backtest] restoring {args.restore} and re-indexing ...", flush=True)
    git(repo, "checkout", "-f", "--detach", args.restore)
    subprocess.run([*orbit_cmd[:-1], "index", repo] if orbit_cmd[0].endswith("glab.exe")
                   else [orbit_cmd[0], "index", repo], capture_output=True)
    print(f"[backtest] done -> {args.out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
