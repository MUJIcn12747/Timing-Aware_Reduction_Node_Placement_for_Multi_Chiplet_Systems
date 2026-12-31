#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
mode="${1:-all}"
case "$mode" in
  all|check|isolate|matrix|scale) ;;
  *) printf 'Choose check, isolate, matrix, scale or all.\n' >&2; exit 2 ;;
esac
python3 --version
free -h
df -h .
python3 -B extension_selftest.py
python3 -B extend_pacing.py "$mode" --gem5 "${2:-$HOME/gem5}"
