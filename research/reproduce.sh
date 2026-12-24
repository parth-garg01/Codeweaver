#!/usr/bin/env bash
# Run committed study code in a new directory, preserving the published measurements.
set -euo pipefail
mode=${1:---quick}
if [[ $# -gt 1 || ( "$mode" != --quick && "$mode" != --full ) ]]; then
    echo "Usage: bash research/reproduce.sh [--quick|--full]" >&2
    exit 2
fi
cd "$(dirname "$0")/.."
python=${PYTHON:-python3.13}
revision=$(git rev-parse HEAD)
frozen=459cf8042ae7f441ef60ff6ec7e2330ee3733dd1
export GIT_DIR=$(git rev-parse --absolute-git-dir)
work=$(mktemp -d "${TMPDIR:-/tmp}/codeweaver-study.XXXXXXXX")
echo "Working directory $work"
git archive "$revision" src research benchmarks tests | tar -xf - -C "$work"
cd "$work"
export GIT_WORK_TREE="$work"
export PYTHONPATH=src:.
printf '%s\n%s\n' "$revision" "$mode" >run.txt
mv research/results recorded
mkdir -p research/results frozen
git archive "$frozen" src | tar -xf - -C frozen

# Run the original typed detector on both panels, then run the post-fix regression.
PYTHONPATH=frozen/src:. "$python" research/risks.py
PYTHONPATH=frozen/src:. "$python" research/stress.py
mv research/results/stress-regression.json research/results/stress.json
"$python" research/stress.py
for panel in risks stress stress-regression; do
    cmp "recorded/$panel.json" "research/results/$panel.json"
done
"$python" research/probes.py
"$python" research/sensitivity.py >research/results/sensitivity.json
cmp recorded/sensitivity.json research/results/sensitivity.json
"$python" - <<'PY'
import json
from pathlib import Path
def records(path):
    for line in Path(path, "programs.jsonl").read_text().splitlines():
        row = json.loads(line)
        del row["ns"]
        yield row
for i,(old,new) in enumerate(zip(records("recorded"),records("research/results"),strict=True)):
    if old != new:
        raise SystemExit(f"program {i} changed")
print("Risk panels, per-program results and sensitivity reproduced.")
PY

if [[ "$mode" == --full ]]; then
    "$python" research/toolchains.py
    "$python" research/kernels.py
    "$python" research/replay.py
    "$python" research/optimization.py
    "$python" -m research.check_results
fi
echo "Fresh results in $work/research/results"
