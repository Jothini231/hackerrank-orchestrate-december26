"""Thin CLI entrypoint forwarding to `evaluator.run_eval`."""

from __future__ import annotations

import sys
from pathlib import Path

CODE_DIR = Path(__file__).resolve().parents[1]
if str(CODE_DIR) not in sys.path:
    sys.path.insert(0, str(CODE_DIR))

from evaluator.run_eval import main

if __name__ == "__main__":
    raise SystemExit(main())
