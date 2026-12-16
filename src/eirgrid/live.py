"""Turn one dashboard poll into tables for the live page.

A null from the dashboard stays null. I do not put a zero in a slot that
has not been published yet, and I do not treat a forecast as an outturn.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

# Chart times use English month abbreviations. I do not use %b, because that
# follows the machine locale.
_MONTHS = {
    "Jan": 1,
    "Feb": 2,
    "Mar": 3,
    "Apr": 4,
    "May": 5,
    "Jun": 6,
    "Jul": 7,
    "Aug": 8,
    "Sep": 9,
    "Oct": 10,
    "Nov": 11,
    "Dec": 12,
}

# key, label, kind, unit
CHART_SERIES = (
    ("WIND_ACTUAL", "Wind actual", "measured", "MW"),
    ("WIND_FCAST", "Wind forecast", "forecast", "MW"),
    ("SOLAR_ACTUAL", "Solar actual", "measured", "MW"),
    ("SOLAR_FCAST", "Solar forecast", "forecast", "MW"),
    ("SYSTEM_DEMAND", "Demand", "measured", "MW"),
    ("CO2_INTENSITY", "CO2 intensity", "measured", "g/kWh"),
    ("CO2_EMISSIONS", "CO2 emissions", "measured", "t/h"),
)

INTER_SERIES = (
    ("INTER_EWIC", "EWIC", "measured", "MW"),
    ("INTER_GRNLK", "Greenlink", "measured", "MW"),
    ("INTER_MOYLE", "Moyle", "measured", "MW"),
    ("INTER_NET", "Interconnector net", "measured", "MW"),
)

MW_CHART = ("WIND_ACTUAL", "WIND_FCAST", "SOLAR_ACTUAL", "SOLAR_FCAST", "SYSTEM_DEMAND")
CO2_CHART = ("CO2_INTENSITY",)
EMISSIONS_CHART = ("CO2_EMISSIONS",)


def parse_chart_time(text: str) -> datetime:
    day_text, time_text = text.split(" ")
    day, month, year = day_text.split("-")
    hour, minute, second = time_text.split(":")
    return datetime(int(year), _MONTHS[month], int(day), int(hour), int(minute), int(second))


def parse_inter_time(text: str) -> datetime:
    return datetime.strptime(text, "%d-%m-%Y %H:%M:%S")


def _frame(rows: list[dict], series: tuple, time_key: str, field_key: str, parse_time) -> pd.DataFrame:
    known = {item[0] for item in series}
    by_time: dict[str, dict] = {}
    for row in rows:
        stamp = row.get(time_key)
        field = row.get(field_key)
        if not stamp or field not in known:
            continue
        slot = by_time.setdefault(str(stamp), {})
        value = row.get("Value")
        slot[field] = None if value is None else float(value)

    columns = ["time", *[item[0] for item in series]]
    records = []
    for stamp in sorted(by_time, key=parse_time):
        record = {"time": parse_time(stamp)}
        record.update(by_time[stamp])
        records.append(record)
    frame = pd.DataFrame(records, columns=columns)
    for key, _label, _kind, _unit in series:
        frame[key] = pd.to_numeric(frame[key], errors="coerce")
    return frame


def chart_frame(rows: list[dict]) -> pd.DataFrame:
    return _frame(rows, CHART_SERIES, "EffectiveTime", "FieldName", parse_chart_time)


def inter_frame(rows: list[dict]) -> pd.DataFrame:
    return _frame(rows, INTER_SERIES, "Effective_Date", "Field_Name", parse_inter_time)


def series_with_values(frame: pd.DataFrame, keys: tuple[str, ...]) -> list[str]:
    present = []
    for key in keys:
        if key in frame.columns and frame[key].notna().any():
            present.append(key)
    return present


def _stamp(path: Path) -> str:
    return path.stem.rsplit("_", 1)[-1]


def _read_jsonl(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def load_latest(landing: Path) -> dict | None:
    """The newest poll in the landing folder, or None when nothing has been polled."""
    notes = sorted(landing.glob("chart_status_*.json"), key=_stamp)
    if not notes:
        return None
    note_path = notes[-1]
    stamp = _stamp(note_path)
    status = json.loads(note_path.read_text(encoding="utf-8"))
    rows_paths = sorted(landing.glob(f"chart_rows_*_{stamp}.jsonl"))
    inter_paths = sorted(landing.glob(f"interconn_*_{stamp}.json"))
    chart_rows = _read_jsonl(rows_paths[-1]) if rows_paths else []
    inter_error = None
    inter_rows: list[dict] = []
    if inter_paths:
        payload = json.loads(inter_paths[-1].read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            inter_error = payload.get("error")
            inter_rows = payload.get("Rows") or []
    return {
        "status": status,
        "chart": chart_frame(chart_rows),
        "interconnectors": inter_frame(inter_rows),
        "inter_error": inter_error,
    }
