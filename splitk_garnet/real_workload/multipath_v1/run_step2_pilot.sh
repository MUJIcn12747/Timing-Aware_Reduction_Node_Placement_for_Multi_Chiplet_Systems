#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
GEM5_ROOT="${GEM5_ROOT:-$HOME/gem5}"
REPEATS="${REPEATS:-1}"
python3 -B multipath_v1/prepare.py --stage pilot
python3 -B multipath_v1/run_campaign.py --stage pilot --gem5 "$GEM5_ROOT" --repeats "$REPEATS"
python3 -B multipath_v1/analyze_campaign.py --stage pilot
