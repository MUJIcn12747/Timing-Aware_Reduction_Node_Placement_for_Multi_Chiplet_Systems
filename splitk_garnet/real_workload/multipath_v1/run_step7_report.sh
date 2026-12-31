#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -B multipath_v1/compare_stages.py
python3 -B multipath_v1/report_v2.py
