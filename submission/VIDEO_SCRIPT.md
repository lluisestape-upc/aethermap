# AetherMap — 3-minute demo script (v2)

**Target:** ≤ 3:00. No copyrighted music — the soundtrack IS the product (the
sonification). Record at 1080p+. Capture clips first, narrate over the cut.

Legend: **[SCREEN]** = what's shown · **(VO)** = voiceover.

---

### 0:00–0:15 · Hook (the receipt, not a promise)
**[SCREEN]** Terminal replaying history: `python tools/backtest.py` output
scrolling — tiers landing commit after commit.
**(VO):** "We replayed thirty-six real Django commits through GitLab's
Knowledge Graph, rebuilding it at every point in history. The finding: the
*median routine commit* silently reaches thirty-nine downstream definitions.
Reviewers never see any of it. So we made it visible."

### 0:15–0:35 · The idea
**[SCREEN]** One-line diff on screen; zoom out to the GitLab Orbit docs graph motif.
**(VO):** "A diff shows you what changed — not what it was holding up. GitLab
Orbit indexes your whole codebase into a queryable Knowledge Graph. AetherMap
walks that graph backwards from your merge request's changed lines: callers,
their callers, all the way out. The blast radius. Before you merge."

### 0:35–1:05 · It acts on the merge request
**[SCREEN]** An MR: the AetherMap note appears — embedded impact-map PNG on
top, CRITICAL badge, impacted-files table, fragile cores, **untested blast
zone**, suggested reviewers; the `aethermap::critical` label pops on.
**(VO):** "On every merge request it posts the verdict — risk tier, the
widely-called fragile cores in the zone, who should review it — and the part
nobody else shows you: the *untested blast zone*, impacted code that no test
exercises. Then it labels the MR. Automation, not chat."

### 1:05–2:15 · The map (the star) — GitLab itself
**[SCREEN]** Open `examples/gitlab_can_impact.html`. Module flowers settle
around the glowing `can?` core.
**(VO):** "This is GitLab's own codebase. One million graph relationships,
indexed in two minutes. And this… is the blast radius of `can?` — GitLab's
permission check: 2,250 downstream definitions across 1,236 files. Every color
is a module. Every amber ring means: no test in the radius."
**[SCREEN]** Hover a hub → its callers light up, everything else dims. Zoom in
→ caller→callee arrows appear.
**(VO):** "Hover to isolate exactly what a symbol touches. Zoom for direction."
**[SCREEN]** Click **♪ hear it** — nodes pulse ring by ring with the sound.
**(VO):** "…and you can *hear* it. Depth becomes rhythm, modules become notes,
the risk tier picks the key. A critical change sounds like one."

### 2:15–2:40 · Receipts + how
**[SCREEN]** BACKTEST.md table; then the recursive SQL over `gl_edge`, briefly.
**(VO):** "Under the hood: one recursive query over Orbit's graph, through its
official SQL interface — same code locally and in CI. Zero dependencies; even
the PNG in your MR comment is encoded in pure Python. And we back-tested the
risk tier on history and published what we found — including the null result.
Blast radius is visibility, not prophecy: seventy-two percent of *ordinary*
commits carry high reach nobody can see in a diff."

### 2:40–3:00 · Close
**[SCREEN]** GitLab impact map full frame; title overlay; end card.
**(VO):** "AetherMap. Built on GitLab Orbit. One `include:` line to adopt. See
what your merge request really touches — before you click merge."
**[SCREEN]** End card: repo · AI Catalog `aethermap` · MIT.

---

## Shot checklist
- [ ] backtest.py output scrolling (regression tiers landing) — terminal.
- [ ] MR note with embedded PNG + label flip (capture on the provisioned project).
- [ ] `gitlab_can_impact.html`: settle → hover hub → zoom (arrows) → **♪ hear it** (record system audio!).
- [ ] BACKTEST.md results table + the recursive SQL from `skills/aethermap/SKILL.md`.
- [ ] End card.
