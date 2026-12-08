#!/usr/bin/env python3
"""Save one day from the live Smart Grid Dashboard chart API."""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eirgrid.poll import poll


def main() -> None:
    day = date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else date.today()
    poll(day)


if __name__ == "__main__":
    main()
