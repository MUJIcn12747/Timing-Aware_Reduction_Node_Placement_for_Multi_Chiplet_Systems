#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
mode="${1:-all}"
case "$mode" in
  check|pilot|ideal|order|all|masks) ;;
  *) echo 'Use check, pilot, ideal, order, all or masks' >&2; exit 2 ;;
esac
python3 --version
free -h
df -h . /tmp
python3 -B timing_selftest.py
python3 -B run_timing.py "$mode" --gem5 "${2:-$HOME/gem5}"
case "$mode" in
  order|all|masks) python3 -B balanced_links.py measured ;;
esac
