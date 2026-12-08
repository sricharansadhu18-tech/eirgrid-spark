"""Checks the Lesson 1 calculation on four hand-written readings."""

from datetime import date

import pytest
from pyspark.sql import SparkSession

from lesson_01 import api_stamp, hourly_wind, read_wind, write_jsonl


@pytest.fixture(scope="module")
def spark():
    session = (
        SparkSession.builder.appName("eirgrid-lesson-01-test")
        .master("local[1]")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "1")
        .getOrCreate()
    )
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


def test_api_stamp_matches_eirgrid_clock():
    assert api_stamp(date(2026, 11, 1), end_of_day=False) == "202611010000"
    assert api_stamp(date(2026, 11, 2), end_of_day=True) == "202611022359"


def test_write_jsonl_splits_the_blob(tmp_path):
    raw = tmp_path / "raw.json"
    raw.write_text(
        '{"Status":"Success","Rows":['
        '{"Effective_Date":"01-11-2026 00:00:00","MW_ACTUAL":"10","MW_FORECAST":"8","Region":"ROI"},'
        '{"Effective_Date":"01-11-2026 00:15:00","MW_ACTUAL":"12","MW_FORECAST":"8","Region":"ROI"}'
        "]}",
        encoding="utf-8",
    )
    dest = write_jsonl(raw, tmp_path / "rows.jsonl")
    lines = dest.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 2


def test_hourly_average_and_forecast_error(spark, tmp_path):
    # Two hours. The first hour has two readings so the average is easy to check.
    # 00:00 and 00:15 -> actual avg (100+200)/2 = 150, forecast avg 80, error 70.
    # 01:00 -> actual 40, forecast 50, error -10.
    jsonl = tmp_path / "wind.jsonl"
    jsonl.write_text(
        "\n".join(
            [
                '{"Effective_Date":"01-11-2026 00:00:00","MW_ACTUAL":"100","MW_FORECAST":"80","Region":"ROI"}',
                '{"Effective_Date":"01-11-2026 00:15:00","MW_ACTUAL":"200","MW_FORECAST":"80","Region":"ROI"}',
                '{"Effective_Date":"01-11-2026 01:00:00","MW_ACTUAL":"40","MW_FORECAST":"50","Region":"ROI"}',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    hourly = hourly_wind(read_wind(spark, jsonl)).collect()
    assert len(hourly) == 2
    first, second = hourly
    assert first.avg_wind_mw == 150.0
    assert first.avg_forecast_mw == 80.0
    assert first.forecast_error_mw == 70.0
    assert first.readings == 2
    assert second.avg_wind_mw == 40.0
    assert second.forecast_error_mw == -10.0
