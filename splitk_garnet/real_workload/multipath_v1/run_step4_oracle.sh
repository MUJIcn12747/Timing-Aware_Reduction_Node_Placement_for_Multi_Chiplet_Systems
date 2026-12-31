#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
GEM5_ROOT="${GEM5_ROOT:-$HOME/gem5}"
python3 -B multipath_v1/prepare.py --stage oracle
python3 -B multipath_v1/run_campaign.py --stage oracle --gem5 "$GEM5_ROOT"
python3 -B multipath_v1/analyze_campaign.py --stage oracle
