#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
export GARNET_TRACE_TMP="${GARNET_TRACE_TMP:-/tmp}"
export GARNET_GZIP="${GARNET_GZIP:-1}"
export GARNET_JOBS="${GARNET_JOBS:-3}"
for stage in fixed2 fixed8; do
    python3 -B multipath_v1/prepare.py --stage "$stage"
    python3 -B multipath_v1/run_campaign.py --stage "$stage" --gem5 "${GEM5_ROOT:-$HOME/gem5}"
    python3 -B multipath_v1/analyze_campaign.py --stage "$stage"
done
