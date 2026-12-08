#!/usr/bin/env python3
"""One streaming pass over data/landing/stream."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eirgrid.spark_session import start_spark
from eirgrid.streaming import run_available_now


def main() -> None:
    spark = start_spark("eirgrid-stream")
    try:
        run_available_now(spark)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
