#!/usr/bin/env python3
"""Compatibility entry point. New installs should use tools/install_tester.py."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.install_tester import main


if __name__ == "__main__":
    main()
