#!/usr/bin/env bash
# Grade one week's quiz for every section listed in a config file.
#
#   CANVAS_TOKEN=... bash scripts/grade_week.sh config/sections.json rubrics/week11/rubric.json week11
#
# For each section: fetch answers -> compile & grade -> CSV/HTML report.
# Nothing is sent back to Canvas here; run `python -m autograder upload` per
# section after reviewing the report (dry run first, then --yes).
set -euo pipefail

if [[ $# -lt 3 ]]; then
  echo "usage: $0 <sections.json> <rubric.json> <week-label> [jobs]" >&2
  exit 2
fi
CONFIG=$1 RUBRIC=$2 WEEK=$3 JOBS=${4:-4}
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WORK="$ROOT/work/$WEEK"
BASE_URL=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["base_url"])' "$CONFIG")

: "${CANVAS_TOKEN:?set CANVAS_TOKEN in the environment (never commit it)}"
command -v g++ >/dev/null || { echo "g++ not found" >&2; exit 1; }

cd "$ROOT"
python3 -m autograder sections --config "$CONFIG" | while read -r NAME COURSE ASSIGNMENT; do
  DIR="$WORK/$NAME"
  echo "== $NAME (course $COURSE, assignment $ASSIGNMENT)"
  python3 -m autograder fetch  --base-url "$BASE_URL" --course "$COURSE" --assignment "$ASSIGNMENT" --out "$DIR"
  python3 -m autograder grade  --rubric "$RUBRIC" --submissions "$DIR/submissions" --out "$DIR/results.jsonl" --jobs "$JOBS"
  python3 -m autograder report --results "$DIR/results.jsonl" --roster "$DIR/roster.json" \
                               --overrides "$DIR/overrides.json" --out-dir "$DIR" --title "$WEEK · $NAME"
done

echo
echo "Review $WORK/*/report.html, add corrections to <section>/overrides.json, then:"
echo "  python3 -m autograder upload --results <dir>/results.jsonl --roster <dir>/roster.json --overrides <dir>/overrides.json        # dry run"
echo "  python3 -m autograder upload ... --yes                                                                                          # send"
