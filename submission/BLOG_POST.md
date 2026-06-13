# Your diff is lying to you (or: what we learned tracing 36 real Django commits through GitLab's Knowledge Graph)

*Built for the GitLab Transcend Hackathon, Showcase Track.*

A diff shows you what lines changed. It says nothing about what those lines
were holding up. The merge requests that take down production are rarely the
800-line refactors everyone reviews carefully — they're the harmless-looking
one-liners sitting underneath half the codebase.

GitLab Orbit changes the physics here. It indexes your entire repository — and
your SDLC — into a queryable Knowledge Graph: every function, every class,
every `CALLS` edge between them. Which means the question every reviewer
silently asks — *"what does this actually touch?"* — finally has a computable
answer.

We built **AetherMap** to compute it, draw it, and act on it.

## What it does

When a merge request opens, AetherMap:

1. reads exactly which line ranges the MR changed,
2. walks Orbit's call graph **backwards** from those lines — callers, their
   callers, and so on — to find the full transitive blast radius,
3. scores the risk (LOW → CRITICAL), names the **fragile cores** (widely-called
   symbols in the radius), flags the **untested blast zone** (impacted code no
   test exercises), and suggests reviewers,
4. then **acts**: posts the review as an MR note with an embedded impact-map
   image, applies an `aethermap::<tier>` label, and attaches an interactive map.

The map is the part people remember: the changed code burns at the center, and
the impact ripples outward in module-colored clusters. (Press ♪ and it plays
the blast radius as sound — depth becomes rhythm, modules become notes. A
CRITICAL change *sounds* ominous.)

## "Would it actually have caught anything?"

Fair question — so we back-tested it on real history.

**Method.** In Django's repository, commits that were later *reverted* are an
objective proxy for "this change broke something." We mined the revert
trailers, took the 18 most recent regression-causing commits that touch Python
source, and a seeded-random control sample of 18 ordinary commits with the same
filters. For each commit we rebuilt the Orbit Knowledge Graph *at that point in
history*, traced the blast radius of exactly what the commit changed, and
recorded AetherMap's verdict. Fully reproducible: `tools/backtest.py`.

**Results — including the part that surprised us.**

| | Regression (n=18) | Control (n=18) |
| --- | ---: | ---: |
| HIGH or CRITICAL tier | 61% | 72% |
| Median downstream definitions | 25 | 39 |

The naive hypothesis — "reverted commits have bigger blast radii" — **failed**.
The control sample was, if anything, hotter. In hindsight it makes sense:
wide-reach changes already attract the most review scrutiny, and commits get
reverted for many reasons besides reach.

But look at the control row again. A *random*, routine Django commit reached a
**median of 39 downstream definitions** — and 72% of ordinary commits landed in
our HIGH+ band. None of that is visible in a diff. The problem isn't that risky
changes sneak past review; it's that **all changes are reviewed blind**.

So we calibrated the product claim to what the data supports: AetherMap is
**visibility, not prophecy**. It won't tell you which MR will be reverted — it
tells you, before you approve, exactly what an MR can reach, which fragile
cores sit in that zone, and which impacted code no test protects. (For the 61%
of regression-causing commits with elevated reach, that context *was* there to
see in advance.)

## The number that scared us

We also pointed AetherMap at GitLab's own codebase (34,896 files; Orbit indexed
1,056,153 relationships in 131 seconds). The blast radius of `can?` — the
permission check in `lib/gitlab/allowable.rb` — reaches **2,250 downstream
definitions across 1,236 source files** within two call-levels.

That's not a criticism of GitLab; every mature codebase has load-bearing
symbols like this. The point is that *nobody can see this from a diff* — and
with Orbit, you don't have to.

## How it's built

- **One interface:** the engine only ever speaks `orbit sql` (Orbit's official
  read-only query surface), so the identical code runs against a local DuckDB
  graph in development and the project's graph in CI.
- **One recursive query** does the heavy lifting — a `WITH RECURSIVE` walk over
  `gl_edge` following `CALLS`/`EXTENDS` backwards from the changed definitions.
- **Zero runtime dependencies.** Even the PNG the CI job embeds in your MR is
  rasterized and encoded in pure Python standard library.
- Ships as a **CI include** (one line + one token) and an **Agent Skill** any
  compatible agent can pick up — GitLab Duo, Claude Code, Codex, Gemini CLI.

## Try it

```bash
glab orbit local --yes version   # installs Orbit's local CLI
orbit index .                    # builds your Knowledge Graph
pip install aethermap
aethermap --diff main HEAD --repo . --html impact.html
```

Repo (MIT): https://gitlab.com/gitlab-ai-hackathon/transcend/39151564 · Demo video: _(to add)_

*AetherMap: see what your merge request really touches — before you click merge.*
