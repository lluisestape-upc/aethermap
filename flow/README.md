# Shipping AetherMap on the GitLab Duo Agent Platform

AetherMap ships in three layers. The first works today with nothing but a
GitLab project; the others light up once the project is provisioned with Orbit.

## 1. CI automation (works on any GitLab project)

[`../.gitlab-ci.yml`](../.gitlab-ci.yml) runs AetherMap on every merge request:
it installs `glab`, downloads the Orbit local binary, indexes the project into a
Knowledge Graph, traces the MR's diff, then acts three ways —
**posts the risk report as an MR note with the impact-map PNG embedded**
(rendered in pure stdlib; CI needs no browser), **applies an
`aethermap::<tier>` scoped label**, and **uploads the interactive impact map**
as a browsable artifact.

Other projects can adopt it with a single `include:` of
[`../ci/aethermap.gitlab-ci.yml`](../ci/aethermap.gitlab-ci.yml).

Set one CI/CD variable: `AETHERMAP_TOKEN` — a project access token with the
`api` scope.

When the project is provisioned with Orbit *remote*, the SDLC half of the graph
lights up through [`../aethermap/remote.py`](../aethermap/remote.py): reviewers
ranked by real merge-request participation, and open vulnerabilities overlaid on
the blast radius. Those queries are written in Orbit's official query DSL and
**schema-validated** against [`../docs/orbit_remote_dsl.json`](../docs/orbit_remote_dsl.json)
— see [`../examples/remote/`](../examples/remote/) (full ontology in
[`../docs/orbit_remote_schema.json`](../docs/orbit_remote_schema.json)). The
endpoint sits behind a per-user `knowledge_graph` feature flag; until it's
enabled the adapter degrades gracefully to the local `git log` reviewer signal.

## 2. Agent skill (published to the AI Catalog)

[`../skills/aethermap/SKILL.md`](../skills/aethermap/SKILL.md) follows the Agent
Skills specification, so any compatible agent — GitLab Duo, Claude Code, Codex,
Gemini CLI — can discover and use it. It teaches the agent when to run a
blast-radius review and the exact Orbit query to traverse the call graph.

Publish it from the provisioned project:

```bash
glab orbit setup            # verify Orbit access + install the Orbit skill
# add skills/aethermap/ to the project, then publish via the AI Catalog UI
```

## 3. Duo flow (merge-request trigger)

In the provisioned project, **Automate → Agents → New flow**, trigger on
*merge request* events, and have the flow call the `aethermap` skill on the
MR's changed files. The flow performs a concrete action — commenting on the MR
and attaching the impact map — which satisfies the Showcase Track's
"perform an action / workflow automation, not just chat" requirement.

### Local vs. provisioned graph

| Signal | Local / CI (`orbit local`) | Provisioned project (`orbit remote`) |
| --- | --- | --- |
| Call & inheritance graph | code indexed into DuckDB | the project's live Orbit graph |
| Suggested reviewers | `git log` over impacted files | Orbit's contributor / merge-request edges |

The engine is identical in both cases — it only ever speaks `orbit sql`.
