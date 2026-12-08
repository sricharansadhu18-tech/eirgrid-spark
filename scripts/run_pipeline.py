#!/usr/bin/env python3
"""Download November 2026, build the hourly table, fit the two models."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eirgrid.ingest import ensure_raw
from eirgrid.model import fit_co2, fit_mode, prepare
from eirgrid.recommend import add_mode
from eirgrid.transform import hourly_grid, start_spark

PROCESSED = ROOT / "data" / "processed"
HOURLY_CSV = PROCESSED / "hourly_grid.csv"
METRICS_JSON = PROCESSED / "model_metrics.json"


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the hourly Ireland grid table")
    parser.add_argument("--refresh", action="store_true", help="download the source files again")
    args = parser.parse_args()

    grid_csv, weather_csv = ensure_raw(refresh=args.refresh)
    print(f"Grid file: {grid_csv}")
    print(f"Weather file: {weather_csv}")

    spark = start_spark()
    try:
        hourly = hourly_grid(spark, grid_csv, weather_csv).toPandas()
    finally:
        spark.stop()

    hourly["hour"] = hourly["hour"].dt.strftime("%Y-%m-%d %H:%M")
    hourly = add_mode(hourly)
    hourly = prepare(hourly)
    hourly, co2_metrics = fit_co2(hourly)
    hourly, mode_metrics = fit_mode(hourly)

    PROCESSED.mkdir(parents=True, exist_ok=True)
    hourly.to_csv(HOURLY_CSV, index=False)
    metrics = {
        "rows": int(len(hourly)),
        "co2_hours": int(hourly["co2_g_per_kwh"].notna().sum()),
        "mode_counts": {k: int(v) for k, v in hourly["mode"].value_counts().to_dict().items()},
        "co2": co2_metrics,
        "mode": mode_metrics,
    }
    METRICS_JSON.write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(f"Hourly rows: {len(hourly)}")
    print(f"Wrote {HOURLY_CSV}")
    print(f"Wrote {METRICS_JSON}")
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
