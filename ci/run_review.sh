#!/usr/bin/env bash
# AetherMap CI review: index the repo's Orbit graph, trace the MR's blast
# radius, post the review (with the impact-map PNG) onto the merge request, and
# apply the risk-tier label. Every enrichment step is best-effort so the review
# note always lands.
set -uo pipefail

BASE="${CI_MERGE_REQUEST_DIFF_BASE_SHA:-HEAD~1}"
HEAD="${CI_COMMIT_SHA:-HEAD}"
echo "[aethermap] reviewing ${BASE}...${HEAD}"

# 1. Build (or refresh) the local Knowledge Graph for this project.
glab orbit local --yes index . || echo "[aethermap] orbit index failed (continuing)"

# 2. Machine-readable result (risk tier) + the HTML map and PNG snapshot.
python -m aethermap --diff "$BASE" "$HEAD" --repo . --max-nodes 320 \
  --html impact.html --png impact.png --json > review.json 2>/dev/null || echo '{}' > review.json

# 3. Human-readable Markdown review.
python -m aethermap --diff "$BASE" "$HEAD" --repo . > review.md \
  || echo "_AetherMap could not produce a review for this change._" > review.md
echo "----- review.md -----"; cat review.md; echo "---------------------"

# 4. Best-effort: embed the impact-map PNG at the top of the note.
cp review.md note.md
if [ -f impact.png ]; then
  MD=$(curl -s --header "PRIVATE-TOKEN: $AETHERMAP_TOKEN" --form "file=@impact.png" \
        "$CI_API_V4_URL/projects/$CI_PROJECT_ID/uploads" \
        | python -c 'import sys,json;print(json.load(sys.stdin).get("markdown",""))' 2>/dev/null)
  if [ -n "${MD:-}" ]; then
    { printf '%s\n\n' "$MD"; cat review.md; } > note.md
    echo "[aethermap] embedded impact-map PNG in the note"
  fi
fi

# 5. Post the review as a merge-request note (the action).
glab mr note "$CI_MERGE_REQUEST_IID" --message "$(cat note.md)" \
  && echo "[aethermap] posted review to MR !$CI_MERGE_REQUEST_IID" \
  || echo "[aethermap] failed to post MR note"

# 6. Apply the risk-tier label.
TIER=$(python -c 'import json;print(json.load(open("review.json")).get("risk",{}).get("tier","").lower())' 2>/dev/null)
if [ -n "${TIER:-}" ]; then
  glab mr update "$CI_MERGE_REQUEST_IID" --label "aethermap::$TIER" \
    && echo "[aethermap] labelled MR aethermap::$TIER" || echo "[aethermap] label failed"
fi
echo "[aethermap] done."
