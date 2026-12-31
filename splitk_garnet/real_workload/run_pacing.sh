#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
GEM5_ROOT="${1:-$HOME/gem5}"
test -x "$GEM5_ROOT/build/NULL/gem5.opt" || { printf 'Missing gem5 binary\n' >&2; exit 1; }
python3 -B "$HERE/model_selftest.py"
python3 -B "$HERE/pacing_check.py" --gem5 "$GEM5_ROOT"
