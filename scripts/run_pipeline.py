#!/usr/bin/env python3
"""Build the 15-minute silver table and the hourly, daily and weekly summaries.

A run replaces data/silver and data/gold with the years and months you ask for.
The default is 2022 through the latest workbook.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eirgrid.catalog import QUARTER_HOURLY
from eirgrid.co2 import fetch_co2, parse_annual_co2, parse_annual_fuel_mix
from eirgrid.ingest import download_summary, download_workbooks, excel_to_csv
from eirgrid.insights import build_insights, write_insights
from eirgrid.transform import (
    build_gold,
    build_silver,
    read_bronze,
    silver_facts,
    start_spark,
    write_gold_csv,
    write_silver,
    _co2_frame,
)

import pandas as pd

GOLD = ROOT / "data" / "gold"
SILVER = ROOT / "data" / "silver" / "system_15min"


def _years(values: list[int] | None) -> list[int]:
    if values:
        return sorted(set(values))
    return sorted(QUARTER_HOURLY)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the Ireland electricity tables")
    parser.add_argument("--year", type=int, action="append", help="Year to keep. Repeat to add years.")
    parser.add_argument("--month", type=int, action="append", help="Month number to keep, 1 to 12.")
    parser.add_argument("--refresh", action="store_true", help="Download the workbooks again.")
    parser.add_argument("--skip-co2", action="store_true", help="Skip the CO2 download and the annual sheet.")
    args = parser.parse_args()

    years = _years(args.year)
    months = sorted(set(args.month)) if args.month else None
    if months and any(month < 1 or month > 12 for month in months):
        raise SystemExit("Month has to be from 1 to 12.")

    print("Years:", ", ".join(str(year) for year in years))
    if months:
        print("Months:", ", ".join(str(month) for month in months))
    print("This run replaces the silver and gold tables.")

    workbooks = download_workbooks(years, refresh=args.refresh)
    csv_dir = excel_to_csv(workbooks, years, months)

    fetch_note = None
    co2_csv = None
    annual_co2 = pd.DataFrame(columns=["year", "region", "intensity_g_per_kwh", "source"])
    fuel = pd.DataFrame(columns=["year", "region", "fuel", "gwh", "share_of_demand"])
    if not args.skip_co2:
        summary = download_summary(refresh=args.refresh)
        annual_co2 = parse_annual_co2(summary)
        fuel = parse_annual_fuel_mix(summary)
        GOLD.mkdir(parents=True, exist_ok=True)
        annual_co2.to_csv(GOLD / "annual_co2.csv", index=False)
        fuel.to_csv(GOLD / "annual_fuel_mix.csv", index=False)
        print(f"Annual Ireland CO2 rows: {len(annual_co2)}")
        print(f"Annual fuel-mix rows: {len(fuel)}")
        fetch_note, co2_csv = fetch_co2(years, months)

    spark = start_spark()
    try:
        bronze = read_bronze(spark, csv_dir)
        bronze_rows = bronze.count()
        silver = build_silver(bronze, _co2_frame(spark, co2_csv))
        facts = silver_facts(silver)
        print(f"Bronze rows: {bronze_rows}. Silver rows: {facts['rows']}.")
        write_silver(silver, SILVER)
        saved = spark.read.parquet(str(SILVER))
        gold = build_gold(saved)
        write_gold_csv(gold["hourly"], GOLD / "hourly.csv")
        write_gold_csv(gold["daily"], GOLD / "daily.csv")
        write_gold_csv(gold["weekly"], GOLD / "weekly.csv")
    finally:
        spark.stop()

    daily = pd.read_csv(GOLD / "daily.csv")
    hourly = pd.read_csv(GOLD / "hourly.csv")
    weekly = pd.read_csv(GOLD / "weekly.csv")
    payload = build_insights(facts, daily, hourly, weekly, annual_co2, fuel, fetch_note)
    write_insights(payload, GOLD / "insights.json")
    if fetch_note:
        (GOLD / "co2_fetch_note.json").write_text(json.dumps(fetch_note, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
