#!/usr/bin/env python3
"""Download the workbooks, build silver and gold, and write the findings.

Bronze files that are already on disk are left as they are.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eirgrid.bronze import convert_workbooks
from eirgrid.columns import COLUMN_KINDS
from eirgrid.download import download_co2, download_history
from eirgrid.fossil import download_fossil, fossil_shares
from eirgrid.gold import build_gold, write_gold
from eirgrid.insights import build_insights
from eirgrid.model import fit_co2
from eirgrid.paths import BRONZE_CO2, BRONZE_CSV, GOLD
from eirgrid.silver import build_silver, write_silver
from eirgrid.spark_session import start_spark

import pandas as pd


def _years(args: argparse.Namespace) -> set[int]:
    if args.year:
        return set(args.year)
    return set(range(args.from_year, args.to_year + 1))


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the all-island electricity tables")
    parser.add_argument("--year", type=int, action="append", help="workbook year, repeatable")
    parser.add_argument("--month", type=int, help="limit the CO2 archive download to this month")
    parser.add_argument("--from-year", type=int, default=2022)
    parser.add_argument("--to-year", type=int, default=2026)
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()
    years = _years(args)

    if not args.skip_download:
        workbooks = download_history(years)
        convert_workbooks(workbooks)
        download_co2(years, month=args.month)
        download_fossil(date(min(years), 1, 1), date(max(years), 10, 31))
    else:
        workbooks = sorted(BRONZE_CSV.glob("System-Data-Qtr-Hourly-*.csv"))

    csv_paths = sorted(BRONZE_CSV.glob("System-Data-Qtr-Hourly-*.csv"))
    if args.year:
        wanted = []
        for path in csv_paths:
            if any(str(year) in path.name for year in years):
                wanted.append(path)
        csv_paths = wanted or csv_paths
    if not csv_paths:
        raise SystemExit("No bronze CSV files. Run without --skip-download.")

    spark = start_spark()
    try:
        silver = build_silver(spark, csv_paths, BRONZE_CO2)
        write_silver(silver)
        tables = build_gold(spark.read.parquet(str(ROOT / "data" / "silver" / "system_15min")))
        written = write_gold(tables)
    finally:
        spark.stop()

    fossil_path = ROOT / "data" / "bronze" / "fossil" / "ie_fossil_30min.csv"
    fossil = fossil_shares(fossil_path) if fossil_path.exists() else None
    if fossil:
        (GOLD / "fossil_summary.json").write_text(json.dumps(fossil, indent=2) + "\n", encoding="utf-8")

    kinds = pd.DataFrame(COLUMN_KINDS, columns=["column", "kind", "meaning"])
    kinds.to_csv(GOLD / "column_kinds.csv", index=False)

    insights = build_insights(GOLD, fossil)
    for item in insights["questions"]:
        print(item["question"])
        print(item["answer"])
        print()

    hourly = pd.read_csv(written["hourly"])
    try:
        _scored, metrics = fit_co2(hourly)
    except RuntimeError as error:
        metrics = {"kind": "predicted", "note": str(error), "beats_baseline": None}
    (GOLD / "model_metrics.json").write_text(json.dumps(metrics, indent=2) + "\n", encoding="utf-8")
    print(metrics.get("note"))


if __name__ == "__main__":
    main()
