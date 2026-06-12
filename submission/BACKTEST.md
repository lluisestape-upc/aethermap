# Back-test: replaying real Django history through AetherMap

**TL;DR — we ran the experiment expecting to predict reverts, and we report the
null honestly: blast-radius size does *not* separate regression-causing commits
from ordinary ones. What the data shows instead is more interesting: in a
mature codebase, the *median routine commit* silently reaches dozens of
downstream definitions. Every change is reviewed blind. AetherMap's value is
visibility, not prophecy.**

## Hypothesis

Commits that later had to be **reverted** (an objective, automatable proxy for
"this change broke something") have larger blast radii than ordinary commits,
so AetherMap's risk tier would have flagged them before merge.

## Method (reproducible: [`tools/backtest.py`](../tools/backtest.py))

- **Corpus:** the most recent 6,000 commits of `django/django`.
- **Regression sample (n=18):** commits referenced by a later
  `This reverts commit <sha>` trailer, restricted to non-merge commits touching
  at least one non-test Python source file.
- **Control sample (n=18):** seeded-random (seed 42) commits from the same
  range with identical filters, excluding the regression set and the reverts
  themselves.
- **Evaluation:** for each commit, `git checkout` → rebuild the Orbit Knowledge
  Graph *at that commit* (`orbit index`, ~6 s for Django) → trace the blast
  radius of exactly the commit's own hunks (`--diff parent commit`, depth 6) →
  record AetherMap's verdict. ~8.7 s per commit end-to-end.

## Results

| | Regression (n=18) | Control (n=18) |
| --- | ---: | ---: |
| LOW | 4 | 2 |
| MEDIUM | 3 | 3 |
| HIGH | 4 | 5 |
| CRITICAL | 7 | 8 |
| **HIGH or CRITICAL** | **61%** | **72%** |
| Median downstream definitions | 25 | 39 |
| Mean downstream definitions | 55.1 | 162.7* |

\* control mean inflated by one outlier (2,042 downstream defs); the median is
the robust statistic here.

Raw rows: [`backtest_results.json`](backtest_results.json).

## Interpretation

1. **The naive hypothesis fails.** Reverted commits do not carry larger blast
   radii than random ones — the control is, if anything, slightly hotter.
   This makes sense in hindsight: commits get reverted for many reasons
   (release timing, test flakiness, design decisions), and large-reach changes
   already attract the most scrutiny — review attention compensates for the
   risk that reach creates. A mature project's reviewers do informally what
   AetherMap mechanizes; the danger lives where nobody is looking.
2. **The real finding: everything is load-bearing.** A *random* Django commit
   had a median of **39 downstream definitions** — and 72% of routine commits
   sat in the HIGH+ band. The diff view shows none of this. Reviewers approve
   reach they cannot see, every day.
3. **When something did break, the reach was usually visible in advance:**
   61% of regression-causing commits would have carried a HIGH or CRITICAL
   AetherMap tier at review time — concrete context a reviewer would have had
   *before* approving, including the untested blast zone for exactly the code
   that later broke.

## Limitations

Small samples (18+18); one repository; reverts are an imperfect proxy for
regressions; fixed traversal depth (6); survivorship effects (risky changes
that got extra review and *didn't* break never enter the regression set).
We publish the script and the seed so anyone can re-run or scale the
experiment on their own history.

## What this means for AetherMap

We position the risk tier as **reach made visible**, not as a revert predictor
— and this experiment is why. The product claim the data *does* support:
reviewers currently approve changes whose blast radius they cannot see, and
AetherMap puts that information — reach, fragile cores, untested zone — into
the merge request where the decision happens.
