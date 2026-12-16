"""The live page keeps blanks blank and tells a forecast from an outturn."""

import json
from pathlib import Path

import pandas as pd

from eirgrid.live import chart_frame, inter_frame, load_latest, series_with_values
from eirgrid.poll import fields_without_values, format_poll_stamp


def test_demand_is_system_demand_and_an_unknown_name_is_not_called_empty():
    counts = {"SYSTEM_DEMAND": 78, "WIND_ACTUAL": 78, "CO2_INTENSITY": 0}
    assert fields_without_values(counts) == [
        "WIND_FCAST",
        "SOLAR_ACTUAL",
        "SOLAR_FCAST",
        "CO2_INTENSITY",
        "CO2_EMISSIONS",
    ]
    assert "DEMAND_ACTUAL" not in fields_without_values(counts)
    assert format_poll_stamp("20261216T192932Z") == "2026-12-16 19:29:32 UTC"
    assert format_poll_stamp("later") == "later"


def test_a_missing_dashboard_value_stays_blank_and_a_published_zero_stays_zero():
    frame = chart_frame(
        [
            {"EffectiveTime": "16-Dec-2026 00:00:00", "FieldName": "WIND_ACTUAL", "Value": 620, "Region": "ALL"},
            {"EffectiveTime": "16-Dec-2026 00:00:00", "FieldName": "SOLAR_ACTUAL", "Value": 0, "Region": "ALL"},
            {"EffectiveTime": "16-Dec-2026 00:00:00", "FieldName": "SYSTEM_DEMAND", "Value": None, "Region": "ALL"},
            {"EffectiveTime": "16-Dec-2026 00:15:00", "FieldName": "WIND_ACTUAL", "Value": None, "Region": "ALL"},
            {"EffectiveTime": "16-Dec-2026 00:00:00", "FieldName": "NOT_A_SERIES", "Value": 5, "Region": "ALL"},
        ]
    )
    midnight = frame.loc[frame["time"] == pd.Timestamp("2026-12-16 00:00:00")].iloc[0]
    quarter = frame.loc[frame["time"] == pd.Timestamp("2026-12-16 00:15:00")].iloc[0]

    assert midnight["WIND_ACTUAL"] == 620
    assert midnight["SOLAR_ACTUAL"] == 0
    assert pd.isna(midnight["SYSTEM_DEMAND"])
    assert pd.isna(quarter["WIND_ACTUAL"])
    assert "NOT_A_SERIES" not in frame.columns
    assert series_with_values(frame, ("WIND_ACTUAL", "SYSTEM_DEMAND", "CO2_INTENSITY")) == ["WIND_ACTUAL"]


def test_forecast_column_is_separate_from_the_actual():
    frame = chart_frame(
        [
            {"EffectiveTime": "16-Dec-2026 12:00:00", "FieldName": "WIND_ACTUAL", "Value": 1000},
            {"EffectiveTime": "16-Dec-2026 12:00:00", "FieldName": "WIND_FCAST", "Value": 1100},
        ]
    )
    assert frame.loc[0, "WIND_ACTUAL"] == 1000
    assert frame.loc[0, "WIND_FCAST"] == 1100


def test_interconnector_times_parse_and_a_blank_stays_blank():
    frame = inter_frame(
        [
            {"Effective_Date": "16-12-2026 00:00:00", "Field_Name": "INTER_EWIC", "Value": 495},
            {"Effective_Date": "16-12-2026 00:15:00", "Field_Name": "INTER_EWIC", "Value": None},
            {"Effective_Date": "16-12-2026 00:00:00", "Field_Name": "INTER_NET", "Value": -20},
        ]
    )
    assert list(frame["time"]) == [pd.Timestamp("2026-12-16 00:00:00"), pd.Timestamp("2026-12-16 00:15:00")]
    assert frame.loc[0, "INTER_NET"] == -20
    assert pd.isna(frame.loc[1, "INTER_EWIC"])


def test_load_latest_uses_the_newest_poll_and_keeps_an_interconnector_error(tmp_path: Path):
    landing = tmp_path / "landing"
    landing.mkdir()
    older = {
        "polled_at_utc": "20261216T120000Z",
        "day": "2026-12-16",
        "rows": 1,
        "empty_fields": [],
    }
    newer = {
        "polled_at_utc": "20261216T190000Z",
        "day": "2026-12-16",
        "rows": 1,
        "empty_fields": ["CO2_INTENSITY"],
    }
    (landing / "chart_status_ALL_20261216_20261216T120000Z.json").write_text(json.dumps(older), encoding="utf-8")
    (landing / "chart_rows_ALL_20261216_20261216T120000Z.jsonl").write_text(
        json.dumps({"EffectiveTime": "16-Dec-2026 12:00:00", "FieldName": "WIND_ACTUAL", "Value": 1}) + "\n",
        encoding="utf-8",
    )
    (landing / "chart_status_ALL_20261216_20261216T190000Z.json").write_text(json.dumps(newer), encoding="utf-8")
    (landing / "chart_rows_ALL_20261216_20261216T190000Z.jsonl").write_text(
        json.dumps({"EffectiveTime": "16-Dec-2026 19:00:00", "FieldName": "WIND_ACTUAL", "Value": 2}) + "\n",
        encoding="utf-8",
    )
    (landing / "interconn_ALL_20261216_20261216T190000Z.json").write_text(
        json.dumps({"error": "timed out"}),
        encoding="utf-8",
    )

    loaded = load_latest(landing)
    assert loaded is not None
    assert loaded["status"]["polled_at_utc"] == "20261216T190000Z"
    assert loaded["chart"].loc[0, "WIND_ACTUAL"] == 2
    assert loaded["inter_error"] == "timed out"
    assert loaded["interconnectors"].empty
