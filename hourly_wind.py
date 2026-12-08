"""Roll EirGrid 15-minute wind readings up to one row per hour.

    python hourly_wind.py
    python hourly_wind.py --sample
"""

from __future__ import annotations

import argparse
import csv
import json
import urllib.request
from datetime import date, datetime
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

DEFAULT_REGION = "ROI"
DEFAULT_START = date(2026, 11, 1)
DEFAULT_END = date(2026, 11, 2)

ROOT = Path(__file__).resolve().parent
RAW_DIR = ROOT / "data" / "raw"
SAMPLE_JSONL = ROOT / "data" / "sample" / "wind_roi_2026-11-01_to_02.jsonl"
HOURLY_CSV = ROOT / "data" / "hourly" / "hourly_wind.csv"

VARGEN_URL = (
    "https://www.vargen.smartgriddashboard.com/api/export/"
    "{start}/{end}/{region}/WIND?FORMAT=JSON"
)


def api_stamp(day: date, end_of_day: bool) -> str:
    """YYYYMMDDHHMM, which is the stamp the export URL expects."""
    clock = "2359" if end_of_day else "0000"
    return day.strftime("%Y%m%d") + clock


def download_wind(region: str, start: date, end: date, dest: Path) -> Path:
    """Save the raw export."""
    url = VARGEN_URL.format(
        start=api_stamp(start, end_of_day=False),
        end=api_stamp(end, end_of_day=True),
        region=region,
    )
    print(f"Downloading {region} wind from {start.isoformat()} to {end.isoformat()}")
    print(url)
    request = urllib.request.Request(url, headers={"User-Agent": "roi-wind-hourly"})
    with urllib.request.urlopen(request, timeout=60) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("Status") != "Success":
        raise RuntimeError(payload.get("ErrorMessage") or "EirGrid download failed")
    rows = payload.get("Rows") or []
    if not rows:
        raise RuntimeError("EirGrid returned no wind rows for that window")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload), encoding="utf-8")
    print(f"Saved {len(rows)} readings to {dest}")
    return dest


def write_jsonl(raw_json: Path, dest: Path) -> Path:
    """One JSON object per line, so Spark can read the readings as a table."""
    payload = json.loads(raw_json.read_text(encoding="utf-8"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8") as handle:
        for row in payload["Rows"]:
            handle.write(json.dumps(row) + "\n")
    print(f"Wrote {dest}")
    return dest


def start_spark() -> SparkSession:
    spark = (
        SparkSession.builder.appName("roi-wind-hourly")
        .master("local[2]")
        .config("spark.driver.memory", "1g")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def read_wind(spark: SparkSession, jsonl_path: Path) -> DataFrame:
    """MW values arrive as strings. Cast them before any average."""
    raw = spark.read.json(str(jsonl_path))
    return (
        raw.withColumn("timestamp", F.to_timestamp("Effective_Date", "dd-MM-yyyy HH:mm:ss"))
        .withColumn("mw_actual", F.col("MW_ACTUAL").cast("double"))
        .withColumn("mw_forecast", F.col("MW_FORECAST").cast("double"))
        .withColumn("region", F.col("Region"))
        .select("timestamp", "region", "mw_actual", "mw_forecast")
        .where(F.col("timestamp").isNotNull())
    )


def hourly_wind(readings: DataFrame) -> DataFrame:
    """Four 15-minute slots become one hour. Error is actual minus forecast."""
    return (
        readings.withColumn("hour", F.date_trunc("hour", "timestamp"))
        .groupBy("hour", "region")
        .agg(
            F.round(F.avg("mw_actual"), 1).alias("avg_wind_mw"),
            F.round(F.avg("mw_forecast"), 1).alias("avg_forecast_mw"),
            F.count("*").alias("readings"),
        )
        .withColumn(
            "forecast_error_mw",
            F.round(F.col("avg_wind_mw") - F.col("avg_forecast_mw"), 1),
        )
        .orderBy("hour")
    )


def write_hourly_csv(hourly: DataFrame, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    rows = hourly.collect()
    with dest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            [
                "hour",
                "region",
                "avg_wind_mw",
                "avg_forecast_mw",
                "forecast_error_mw",
                "readings",
            ]
        )
        for row in rows:
            hour = row.hour
            hour_text = hour.strftime("%Y-%m-%d %H:%M") if isinstance(hour, datetime) else str(hour)
            writer.writerow(
                [
                    hour_text,
                    row.region,
                    row.avg_wind_mw,
                    row.avg_forecast_mw,
                    row.forecast_error_mw,
                    row.readings,
                ]
            )
    print(f"Wrote {len(rows)} hourly rows to {dest}")


def print_preview(readings: DataFrame, hourly: DataFrame) -> None:
    print(f"{readings.count()} readings")
    readings.orderBy("timestamp").show(5, truncate=False)
    busiest = hourly.orderBy(F.col("avg_wind_mw").desc()).first()
    if busiest is not None:
        hour = busiest.hour
        hour_text = hour.strftime("%Y-%m-%d %H:%M") if isinstance(hour, datetime) else str(hour)
        print(
            f"Highest hour {hour_text}: {busiest.avg_wind_mw} MW "
            f"(forecast {busiest.avg_forecast_mw}, error {busiest.forecast_error_mw})"
        )
    hourly.show(8, truncate=False)


def parse_day(text: str) -> date:
    return datetime.strptime(text, "%Y-%m-%d").date()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Hourly ROI wind from EirGrid")
    parser.add_argument("--sample", action="store_true", help="use data/sample, skip the download")
    parser.add_argument("--region", default=DEFAULT_REGION)
    parser.add_argument("--start", type=parse_day, default=DEFAULT_START)
    parser.add_argument("--end", type=parse_day, default=DEFAULT_END)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.end < args.start:
        raise SystemExit("--end is before --start")

    if args.sample:
        jsonl_path = SAMPLE_JSONL
        print(f"Using {jsonl_path}")
    else:
        raw_path = RAW_DIR / f"wind_{args.region}_{args.start.isoformat()}_{args.end.isoformat()}.json"
        download_wind(args.region, args.start, args.end, raw_path)
        jsonl_path = raw_path.with_suffix(".jsonl")
        write_jsonl(raw_path, jsonl_path)

    spark = start_spark()
    try:
        readings = read_wind(spark, jsonl_path)
        hourly = hourly_wind(readings)
        print_preview(readings, hourly)
        write_hourly_csv(hourly, HOURLY_CSV)
    finally:
        spark.stop()


if __name__ == "__main__":
    main()
