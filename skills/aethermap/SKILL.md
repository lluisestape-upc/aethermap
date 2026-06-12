---
name: aethermap
description: >-
  Review the blast radius of a code change using the GitLab Orbit Knowledge
  Graph. Use when a merge request is open or about to be merged, or whenever you
  need to know what a change to a function, class, or file can break — which
  downstream code it impacts, how risky it is, which widely-called "fragile
  cores" sit in the impact zone, who should review it, and a visual impact map.
  Triggers on: blast radius, change impact, "what does this break", merge
  request review, impact analysis, regression risk.
---

# AetherMap — Blast-Radius Review

AetherMap turns Orbit's call graph into an impact review for a change: it finds
everything a change can ripple into, scores the risk, and renders an interactive
impact map.

## When to use
- A merge request is open or about to be merged.
- You need to know what a change to a function/class/file affects downstream.
- You want a risk tier, fragile hot spots, suggested reviewers, and a visual map.

## Prerequisites
- The repository is indexed into an Orbit graph: `orbit index .` locally (writes
  `~/.orbit/graph.duckdb`), or the provisioned project's graph in CI.
- This project (`aethermap`) is importable, or run the queries below directly
  through `glab orbit local sql` / `orbit sql`.

## Workflow
1. Resolve the changed files and line ranges from the merge-request diff (or
   `git diff`). Hunk-precise ranges give a tighter, more accurate blast radius.
2. Run the reviewer (or let it derive the hunks itself with `--diff`):
   ```bash
   python -m aethermap \
     --diff main HEAD \
     --repo . \
     --max-nodes 320 \
     --html impact.html \
     --png impact.png          # static snapshot, no browser needed
   # or seed manually: --changed src/app/models.py:120-180
   # add --json for a machine-readable result (includes untested_zone)
   ```
3. Act on the merge request: post the Markdown report as an MR comment with the
   PNG embedded, apply an `aethermap::<tier>` label, attach `impact.html` as an
   artifact. (The bundled CI template `ci/aethermap.gitlab-ci.yml` does all
   three automatically on merge_request_event.)

## How it works (to compose your own queries)
Orbit stores graph edges in
`gl_edge(source_id, relationship_kind, target_id, source_kind, target_kind)`.
A `CALLS` edge means *source calls target*; `EXTENDS` means *subclass extends
base*. The blast radius of a changed definition is everything reachable by
walking those edges **backwards** (callers of callers …):

```sql
WITH RECURSIVE impacted(id, depth) AS (
  SELECT id, 0 FROM gl_definition
  WHERE file_path = :file AND start_line <= :hi AND end_line >= :lo
  UNION
  SELECT e.source_id, i.depth + 1
  FROM gl_edge e JOIN impacted i ON e.target_id = i.id
  WHERE e.relationship_kind IN ('CALLS', 'EXTENDS')
    AND e.source_kind = 'Definition' AND i.depth < 6
)
SELECT d.file_path, COUNT(DISTINCT d.id) AS impacted_defs, MIN(i.depth) AS nearest
FROM impacted i JOIN gl_definition d ON i.id = d.id
GROUP BY d.file_path ORDER BY impacted_defs DESC;
```

## Output
- **Risk tier** LOW → CRITICAL, with the reasons behind it.
- **Impacted files** — downstream definition counts and nearest call distance.
- **Fragile cores** — impacted definitions with the most callers (highest blast cost).
- **Untested blast zone** — impacted source definitions no test exercises
  within the radius (the unprotected part of the change).
- **Suggested reviewers** — owners of the impacted code.
- **Interactive impact map** — self-contained HTML force graph (module-colored
  clusters, caller→callee arrows, PNG export, sonification).
- **Static PNG snapshot** — rendered without a browser, for embedding in MR notes.
