# Orbit *remote* queries — the SDLC half of the graph

These are AetherMap's queries against the **remote** GitLab Knowledge Graph,
written in Orbit's official query DSL and **schema-validated** against
[`../../docs/orbit_remote_dsl.json`](../../docs/orbit_remote_dsl.json) (the
authoritative DSL JSON Schema, pulled live via `glab orbit remote dsl`). The
full ontology is in [`../../docs/orbit_remote_schema.json`](../../docs/orbit_remote_schema.json):
6 domains (core, code_review, ci, plan, security, source_code) and edges like
`REVIEWER`, `APPROVED`, `AUTHORED`, `FIXES`, `HAS_FINDING`.

| File | Type | What it answers |
| --- | --- | --- |
| [`reviewers_in_project.json`](reviewers_in_project.json) | aggregation | Who reviews/authors this project's MRs the most? (real ownership signal) |
| [`vulnerabilities_in_project.json`](vulnerabilities_in_project.json) | traversal | Which open vulnerabilities live in this project? (overlay on the blast radius) |

Each file is a full, runnable query envelope (`{"query": …, "response_format": "raw"}`).
Run one once your namespace has the Knowledge Graph enabled (verified live —
returns `rc=0`; rows populate once the project is indexed):

```bash
cat examples/remote/reviewers_in_project.json | glab orbit remote query - --format raw
```

This is what makes AetherMap *Orbit*, not a static analyzer: the local graph
gives the call edges, the remote graph adds reviewers and vulnerabilities, and
[`aethermap/remote.py`](../../aethermap/remote.py) fuses them. The endpoint is
behind a per-user `knowledge_graph` feature flag; until it's on, the adapter
degrades gracefully to the local `git log` reviewer heuristic.
