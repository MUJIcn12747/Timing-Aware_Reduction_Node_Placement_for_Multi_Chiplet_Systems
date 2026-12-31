#!/usr/bin/env bash
# Run from Ubuntu. No new gem5 C++ parameters are introduced by this experiment.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
GEM5_ROOT="${1:-$HOME/gem5}"
OUTPUT="${2:-$ROOT/real_workload/results_s16_v1}"
printf 'Checking Ubuntu memory and gem5 binary\n'
free -h
python3 --version
test -x "$GEM5_ROOT/build/NULL/gem5.opt" || {
    printf 'Missing executable %s/build/NULL/gem5.opt\n' "$GEM5_ROOT" >&2
    exit 1
}
python3 -B "$ROOT/real_workload/selftest.py"
python3 -B "$ROOT/real_workload/run.py" \
    --profiles "$ROOT/real_workload/profiles_s16" \
    --gem5 "$GEM5_ROOT" --stage smoke --output "$OUTPUT"
printf 'Finished initial tests. Inspect %s/analysis.md and results.csv\n' "$OUTPUT"
