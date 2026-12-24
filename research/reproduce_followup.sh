#!/usr/bin/env bash
# Rebuild deterministic follow-up panels. The separate timed contest has its own protocol.
set -euo pipefail
cd "$(dirname "$0")/.."
python=${PYTHON:-python3.13}
export PYTHONPATH=src:.
temp=$(mktemp -d "${TMPDIR:-/tmp}/codeweaver-followup.XXXXXXXX")
echo "Comparison files in $temp"
git archive 29d29fd src | tar -xf - -C "$temp"
"$python" -m research.comparison.check research/results/comparison.json
rerun() {
    "$python" -m "research.$1" >"$temp/$2"
    cmp "$temp/$2" "research/results/$2"
    echo "Reproduced $2"
}
PYTHONPATH="$temp/src:." rerun fault_transfer fault-transfer-initial.json
rerun fault_transfer fault-transfer-revised.json
rerun fault_fresh fault-fresh.json
rerun adaptive_panel adaptive.json
rerun adaptive_holdout adaptive-holdout.json
rerun adaptive_routes adaptive-routes.jsonl
