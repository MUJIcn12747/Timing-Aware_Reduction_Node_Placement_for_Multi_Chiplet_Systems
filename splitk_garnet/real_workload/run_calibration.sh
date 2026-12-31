#!/usr/bin/env bash
# Six serial diagnostics without a rebuild or additional dependencies.
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
GEM5_ROOT="${1:-$HOME/gem5}"
OUTPUT="${2:-$ROOT/real_workload/calibration_v1}"
free -h
python3 --version
test -x "$GEM5_ROOT/build/NULL/gem5.opt" || {
    printf 'Missing gem5 executable\n' >&2
    exit 1
}
python3 -B "$ROOT/real_workload/selftest.py"
python3 -B "$ROOT/real_workload/diagnostic_selftest.py"
python3 -B "$ROOT/real_workload/calibrate.py" --gem5 "$GEM5_ROOT" --output "$OUTPUT"
printf 'Diagnostic report written to %s/calibration.md\n' "$OUTPUT"
