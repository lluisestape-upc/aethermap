# AetherMap — see what your merge request really touches

> A blast-radius reviewer for the GitLab Duo Agent Platform, powered by the
> GitLab Orbit Knowledge Graph.

## Inspiration

A diff tells you *what lines changed*. It never tells you what those lines were
*holding up*. The merge requests that take down production are rarely the big,
scary ones — they're the quiet one-liners sitting underneath half the codebase.
Reviewers find out the hard way.

GitLab Orbit already knows the answer: it indexes the whole SDLC into a
queryable Knowledge Graph, call edges and all. That knowledge was just locked
behind SQL. AetherMap puts it where the decision actually happens — inside the
merge request, as a risk verdict and a picture.

## What it does

When a merge request opens, AetherMap:

- **Traces the blast radius** — every function, class, and file the change can
  ripple into, by walking Orbit's call graph backwards from the changed lines.
- **Scores the risk** LOW → CRITICAL, and explains why.
- **Flags the fragile cores** in the impact zone — the widely-called symbols
  where a mistake costs the most.
- **Maps the untested blast zone** — impacted source definitions that no test
  exercises anywhere in the radius.
- **Suggests reviewers** from ownership of the impacted code.
- **Renders an interactive impact map** — module-colored clusters around the
  glowing changed core, caller→callee arrows, amber rings on untested code —
  and it can *play* the blast radius as sound (depth = rhythm, modules = notes,
  risk tier = key).
- **Acts on the MR**: posts the report as a note with an embedded PNG snapshot
  of the map (rasterized + PNG-encoded in pure Python stdlib — CI needs no
  browser), applies an `aethermap::<tier>` label, and attaches the interactive
  map as an artifact.

**On GitLab's own codebase** (34,896 files indexed into 1,056,153 graph
relationships in 131s): the blast radius of `can?` — the permission check in
`lib/gitlab/allowable.rb` — is **CRITICAL: 2,250 downstream definitions across
1,236 source files** within two call-levels, with only 2 test files anywhere in
the radius. No diff view can show you that.

**And we back-tested it on real history — publishing the null result.** We
replayed 36 real Django commits (18 later-reverted, 18 seeded-random controls),
rebuilding the Knowledge Graph *at each historical commit*. Finding: blast
radius does **not** predict reverts (61% of regression commits were HIGH+, but
so were 72% of controls) — what it revealed instead is that the **median
routine commit silently reaches 39 downstream definitions**. Reviewers approve
reach they cannot see, every day. AetherMap's claim is calibrated accordingly:
**visibility, not prophecy.** (Reproducible: `tools/backtest.py`; analysis in
`submission/BACKTEST.md`.)

## How we built it

- **Graph:** `glab orbit local` indexes the repo into a local DuckDB Knowledge
  Graph. The whole signal comes from two tables — `gl_definition` (functions,
  classes, line ranges) and `gl_edge` (`CALLS` / `EXTENDS` / `DEFINES` …).
- **Engine:** a single recursive SQL traversal walks `CALLS`/`EXTENDS` edges
  *backwards* from the changed definitions to the transitively-impacted set,
  with the shortest call-distance to each. Risk, hotspots, and file roll-ups
  fall out of that set.
- **Hunk precision:** changed *line ranges* from the git diff are intersected
  with definition spans, so the blast radius starts from exactly what the MR
  touched — not the whole file.
- **One interface:** AetherMap only ever speaks `orbit sql`, so the identical
  code runs against the local graph in dev and the project's graph in CI. The
  Python engine has **zero runtime dependencies**.
- **Visualizer:** a self-contained HTML5 Canvas force-graph — no CDN, no build
  step — so the impact map is one portable file you can attach to an MR.
- **Automation:** a `.gitlab-ci.yml` runs it on `merge_request_event`, posts the
  note, and uploads the map. An Agent Skill (`skills/aethermap/SKILL.md`,
  Agent Skills spec) lets Duo — or any compatible agent — invoke it.

## How it uses Orbit (and why it's an action, not a chat)

Every number AetherMap produces is a traversal of the Orbit Knowledge Graph via
its official read-only SQL interface. And it doesn't *talk* — it **acts**: it
comments on the merge request and ships an artifact, as a CI flow.

## Challenges we ran into

- Orbit's node ids are int64 and overflow JavaScript's safe-integer range —
  they had to be remapped to compact indices before reaching the browser, or the
  graph silently lost edges.
- Mapping diff hunks to definitions cleanly (deletions, renames, `/dev/null`
  sides) so the seed set is precise.
- Designing one code path that works identically against a local DuckDB graph
  and a CI-provisioned graph.

## Accomplishments we're proud of

- End-to-end blast-radius review on a real codebase in **under a second**.
- A genuinely beautiful, **dependency-free** impact map that makes the risk
  obvious at a glance.
- A reviewer suggestion that surfaced an actual `requests` maintainer.

## What we learned

How much reviewing power is latent in a point-in-time SDLC graph once you can
traverse it — and how far a small, well-shaped query goes when the data model is
this good.

## What's next

- Swap the local `git log` reviewer heuristic for Orbit *remote* contributor /
  merge-request edges.
- Cross-project blast radius (Orbit spans projects).
- Overlay open security vulnerabilities onto the impact map.
- Inline, per-symbol risk annotations in the MR diff view.

## Built with

GitLab Orbit · glab · DuckDB · Python (standard library only) · HTML5 Canvas

## Links

- **Repository (MIT):** https://gitlab.com/gitlab-ai-hackathon/transcend/39151564
- **AI Catalog agent:** https://gitlab.com/explore/ai-catalog/agents/1011003/ — a public, Orbit-powered Duo agent (queries the Knowledge Graph live via the `Orbit: Query Graph` tool and posts its review with `Create Merge Request Note`)
- **In-repo skill:** [`skills/aethermap/SKILL.md`](../skills/aethermap/SKILL.md) (Agent Skills spec)
- **Demo video:** _(YouTube/Vimeo, ≤3 min — to add)_
