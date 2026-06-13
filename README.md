# 🗺️ AetherMap

**See exactly what a merge request touches — before you click merge.**

AetherMap is an agent for the GitLab Duo Agent Platform that turns the
[GitLab Orbit](https://docs.gitlab.com/orbit/) Knowledge Graph into a
**blast-radius review**: when a merge request opens, it traces every function,
class, and file the change can ripple into, scores the risk, flags the fragile
hot spots in the impact zone, suggests reviewers — and renders the whole thing
as an **interactive impact map**.

> Built for the GitLab **Transcend Hackathon** (Showcase Track).

**Live:** [published AI Catalog agent](https://gitlab.com/explore/ai-catalog/agents/1011003/) ·
[AetherMap reviewing a real merge request](https://gitlab.com/aethermap1/aethermap/-/merge_requests/1)
(CI-posted impact map + `aethermap::medium` risk label).

---

## The problem

A diff tells you *what lines changed*. It does **not** tell you what those lines
*hold up*. The scariest merge requests are the small ones that quietly sit
under half the codebase. Reviewers find out the hard way, in production.

Orbit already knows the answer — it indexes the whole call graph — but that
knowledge is locked behind SQL. AetherMap puts it where the decision happens:
in the merge request, as a picture.

## What it does

For each changed hunk, AetherMap:

1. **Seeds** the changed definitions (hunk-precise — it maps changed *line
   ranges* to the functions/classes that span them, not just whole files; with
   `--diff BASE HEAD` it derives the hunks from git itself, the way CI sees an MR).
2. **Traverses the graph backwards** along `CALLS` and `EXTENDS` edges to find
   everything transitively impacted, with the shortest distance to each.
3. **Scores risk** (LOW → CRITICAL) from impacted source-file count, downstream
   definition count, and propagation depth.
4. **Names the fragile cores** inside the blast radius — the widely-called
   symbols where a mistake hurts most.
5. **Maps the untested blast zone** — impacted source definitions that no test
   exercises anywhere in the radius (the unprotected part of your change).
6. **Suggests reviewers** from ownership of the impacted code.
7. **Acts on the merge request**: posts the report as an MR note with a PNG
   impact snapshot embedded (rendered in pure stdlib — CI needs no browser),
   applies an `aethermap::<tier>` label, and attaches the interactive map.

The interactive map clusters nodes by module, draws caller→callee arrows,
marks test code (dashed white) and the untested zone (amber), exports PNG with
one click — and plays the blast radius as *sound* (♪ / `M`): depth becomes
rhythm, modules become notes, and the risk tier picks the key. A CRITICAL
change sounds like one.

### Examples on real codebases

**GitLab itself** (34,896 files; Orbit indexed 1,056,153 relationships in 131s) —
the blast radius of `can?`, the permission check in `lib/gitlab/allowable.rb`:

```bash
python -m aethermap --changed "lib/gitlab/allowable.rb" --max-depth 2 --max-nodes 320 \
  --html impact.html --png impact.png
```

→ **CRITICAL**: **2,250 downstream definitions across 1,236 source files**
within two call-levels — and 2,248 of them have no test inside the radius.
Map: [`examples/gitlab_can_impact.html`](examples/gitlab_can_impact.html) ·
snapshot: [`examples/gitlab_can_impact.png`](examples/gitlab_can_impact.png).

**Django** — `ValidationError` rippling through forms/db/contrib/core
([`examples/django_validationerror_impact.html`](examples/django_validationerror_impact.html)),
and **requests** — a one-line change to `Response` → CRITICAL, 78 downstream
defs across 7 files ([`examples/response_impact.md`](examples/response_impact.md)).

### We back-tested it on real history — and report what we found

We replayed 36 real Django commits through AetherMap — 18 that later had to be
**reverted** and 18 seeded-random controls — rebuilding the Knowledge Graph *at
each historical commit* (reproducible: [`tools/backtest.py`](tools/backtest.py)).

| | Regression (n=18) | Control (n=18) |
| --- | ---: | ---: |
| HIGH or CRITICAL tier | 61% | 72% |
| Median downstream definitions | 25 | 39 |

Two honest findings. **Blast radius does not predict reverts** — wide-reach
changes already get the most review scrutiny, and things get reverted for many
reasons. But **the median *routine* commit silently reached 39 downstream
definitions**, and 72% of ordinary changes sat in the HIGH+ band: reviewers
approve reach they cannot see, every day. That is the problem AetherMap
addresses — **visibility, not prophecy** — including the 61% of
regression-causing commits whose elevated reach *was* visible in advance.

Full methodology, data, and limitations:
[`submission/BACKTEST.md`](submission/BACKTEST.md) ·
[`submission/backtest_results.json`](submission/backtest_results.json).

## How it works

```
            changed hunks
                 │
                 ▼
   ┌─────────────────────────────┐      reverse CALLS / EXTENDS
   │  gl_definition  (seeds)     │  ◀── recursive walk over gl_edge
   └─────────────────────────────┘
                 │  impacted defs (+ depth)
                 ▼
   risk tier · hotspots · reviewers · impact subgraph
                 │
        ┌────────┴────────┐
        ▼                 ▼
  Markdown review    Interactive impact map
  (MR comment)       (Aetheric-geometry force graph)
```

AetherMap talks to Orbit **only through the official `orbit sql` read-only
interface**, so the exact same code runs against the local DuckDB graph during
development and against the provisioned project's graph in CI. The Python
package has **zero runtime dependencies** — just the standard library.

## Quickstart (30 seconds)

```bash
# 1. Orbit tooling (one-time): winget install GLab.GLab / brew install glab, then
glab orbit local --yes version          # downloads & verifies the orbit binary

# 2. Index your repository into the local Knowledge Graph
orbit index .                           # writes ~/.orbit/graph.duckdb

# 3. Review the blast radius of your branch
pip install aethermap                   # zero dependencies (or: uvx aethermap)
aethermap --diff main HEAD --repo . --html impact.html --png impact.png
```

Useful flags: `--changed PATH[:A-B]` (seed manually), `--json` (machine-readable,
includes the untested zone), `--max-depth N`, `--max-nodes N` (cap huge maps),
`--db PATH`.

**CI in one line** — add to your `.gitlab-ci.yml` and set the `AETHERMAP_TOKEN`
variable (project access token, `api` scope):

```yaml
include:
  - remote: 'https://gitlab.com/gitlab-ai-hackathon/transcend/39151564/-/raw/main/ci/aethermap.gitlab-ci.yml'
```

Every merge request then gets the note + embedded impact snapshot + risk label
automatically.

## Shipping as a GitLab agent

The same engine runs as a flow on the GitLab Duo Agent Platform, triggered on
merge-request events: it resolves the MR's changed hunks, runs the analysis
against the project's Orbit graph, uploads the impact map as an artifact, and
posts the review as an MR comment. The packaged agent skill lives in
[`skills/aethermap/`](skills/aethermap/) and is published to the GitLab AI
Catalog. (See [`flow/`](flow/).)

## Local vs. provisioned graph

| Signal | Local (dev) | Provisioned project (CI) |
| --- | --- | --- |
| Call / inheritance graph | `orbit local` DuckDB | project's Orbit graph |
| Suggested reviewers | `git log` over impacted files | Orbit remote contributor / MR edges |

## Project status

Working and verified end-to-end on `psf/requests`: the Orbit query layer, the
blast-radius engine, risk scoring, hotspots, git-based reviewers, the Markdown
report, the interactive impact map, hunk-precise git-diff (merge-request) mode,
the MR-triggered CI automation, and a standard-library-only unit suite.
Remaining: publishing the skill/flow to the AI Catalog from a provisioned
GitLab project (an account step).

## License

[MIT](LICENSE) © 2026 Lluís Estapé
