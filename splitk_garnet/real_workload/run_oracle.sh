#!/usr/bin/env bash
# Extend the existing smoke results without changing measured inputs or the simulator.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
GEM5_ROOT="${1:-$HOME/gem5}"
OUTPUT="${2:-$ROOT/real_workload/results_s16_v1}"
free -h
python3 --version
test -x "$GEM5_ROOT/build/NULL/gem5.opt" || {
    printf 'Missing gem5 executable\n' >&2
    exit 1
}
python3 -B "$ROOT/real_workload/selftest.py"
python3 -B "$ROOT/real_workload/evaluation_selftest.py"
python3 -B "$ROOT/real_workload/run.py" \
    --profiles "$ROOT/real_workload/profiles_s16" \
    --gem5 "$GEM5_ROOT" --stage oracle --output "$OUTPUT"
python3 -B "$ROOT/real_workload/evaluate.py" --input "$OUTPUT"
printf 'Finished exhaustive runs and evaluation in %s\n' "$OUTPUT"
