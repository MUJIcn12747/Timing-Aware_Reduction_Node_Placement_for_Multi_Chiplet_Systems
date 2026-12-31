#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -B multipath_v1/selftest.py
python3 -B multipath_v1/prepare.py --check
