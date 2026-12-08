"""Lesson 1 — open two days of EirGrid wind data in Apache Spark.

Run from this folder:

    python lesson_01.py

That downloads Republic of Ireland wind readings for 1–2 Nov 2026
(every 15 minutes: actual MW and forecast MW), loads them into Spark,
and writes one row per hour.

    python lesson_01.py --sample

skips the download and uses the small file already saved in data/sample/.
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

# Two days is the right size for this step. Change the dates when you want
# a longer history; the rest of the program stays the same.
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
    """EirGrid wants YYYYMMDDHHMM, with HHMM glued on the date."""
    clock = "2359" if end_of_day else "0000"
    return day.strftime("%Y%m%d") + clock


def download_wind(region: str, start: date, end: date, dest: Path) -> Path:
    """Save the raw API response. This is the file the website would give you."""
    url = VARGEN_URL.format(
        start=api_stamp(start, end_of_day=False),
        end=api_stamp(end, end_of_day=True),
        region=region,
    )
    print(f"Downloading {region} wind from {start.isoformat()} to {end.isoformat()}")
    print(f"URL: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "eirgrid-spark-lesson/0.1"})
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
    """Turn the one big JSON blob into one reading per line.

    Spark reads that line-by-line form as a table. Each line is one
    15-minute wind reading.
    """
    payload = json.loads(raw_json.read_text(encoding="utf-8"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", encoding="utf-8") as handle:
        for row in payload["Rows"]:
            handle.write(json.dumps(row) + "\n")
    print(f"Wrote one JSON line per reading to {dest}")
    return dest


def start_spark() -> SparkSession:
    """Local mode: Spark runs on this laptop with 2 worker threads.

    A cluster uses the same SparkSession code. The master address is the
    only line that changes when the data moves to several machines.
    """
    spark = (
        SparkSession.builder.appName("eirgrid-lesson-01")
        .master("local[2]")
        .config("spark.driver.memory", "1g")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.ui.showConsoleProgress", "false")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def read_wind(spark: SparkSession, jsonl_path: Path) -> DataFrame:
    """Load readings and give the columns proper types.

    The feed sends megawatts as text ("958"). A later average would fail
    or concatenate if we left them as text, so we cast to double.
    Timestamps stay in the clock time EirGrid publishes (Ireland local).
    """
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
    """Collapse four 15-minute readings into one row per hour.

    forecast_error_mw = actual - forecast.
    Positive means the turbines made more power than the forecast.
    """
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
    print("\nTable columns:")
    readings.printSchema()
    print(f"15-minute readings: {readings.count()}")
    print("\nFirst 5 readings:")
    readings.orderBy("timestamp").show(5, truncate=False)
    busiest = hourly.orderBy(F.col("avg_wind_mw").desc()).first()
    if busiest is not None:
        hour = busiest.hour
        hour_text = hour.strftime("%Y-%m-%d %H:%M") if isinstance(hour, datetime) else str(hour)
        print(
            f"Highest wind hour: {hour_text}  "
            f"average {busiest.avg_wind_mw} MW  "
            f"(forecast {busiest.avg_forecast_mw} MW, error {busiest.forecast_error_mw} MW)"
        )
    print("\nFirst 8 hourly rows:")
    hourly.show(8, truncate=False)


def parse_day(text: str) -> date:
    return datetime.strptime(text, "%Y-%m-%d").date()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Lesson 1: EirGrid wind in Spark")
    parser.add_argument("--sample", action="store_true", help="use the saved sample, skip download")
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
        print(f"Using saved sample {jsonl_path}")
    else:
        raw_path = RAW_DIR / f"wind_{args.region}_{args.start.isoformat()}_{args.end.isoformat()}.json"
        download_wind(args.region, args.start, args.end, raw_path)
        jsonl_path = raw_path.with_suffix(".jsonl")
        write_jsonl(raw_path, jsonl_path)

    spark = start_spark()
    try:
        print("\nSpark is running in local mode on this machine (2 threads).")
        readings = read_wind(spark, jsonl_path)
        hourly = hourly_wind(readings)
        print_preview(readings, hourly)
        write_hourly_csv(hourly, HOURLY_CSV)
    finally:
        spark.stop()

    print(
        "\nDone. You now have a Spark table of Irish wind generation, "
        "and an hourly file you can open in a spreadsheet.\n"
        "Step 2 puts solar next to wind. "
        "Demand, carbon, weather, and the 'which source to increase' model come after that."
    )


if __name__ == "__main__":
    main()
