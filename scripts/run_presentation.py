"""Prepare a clean presentation state and start Rapid Rescue."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if __name__ == "__main__":
    raise SystemExit(subprocess.call([sys.executable, "run_system.py", "--reset-active-state"], cwd=ROOT))
