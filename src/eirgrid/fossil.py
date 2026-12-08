"""Fossil split for Ireland from ENTSO-E, via the energy-charts API.

EirGrid's quarterly workbook does not split the thermal remainder into gas,
coal, peat and oil. energy-charts.info does, at 30-minute resolution, for
Ireland (the Republic, not the all-island system). I keep this table separate
from the EirGrid mix. I do not turn these megawatts into a CO2 intensity.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

from eirgrid.paths import BRONZE_FOSSIL
from eirgrid.storage import write_text_new

API = "https://api.energy-charts.info/public_power"
NAMES = {
    "Fossil gas": "gas_mw",
    "Fossil hard coal": "coal_mw",
    "Fossil peat": "peat_mw",
    "Fossil oil": "oil_mw",
}


def _year_slices(start: date, end: date) -> list[tuple[date, date]]:
    slices = []
    year = start.year
    while year <= end.year:
        slice_start = date(year, 1, 1) if year > start.year else start
        slice_end = date(year, 12, 31) if year < end.year else end
        slices.append((slice_start, slice_end))
        year += 1
    return slices


def download_fossil(start: date, end: date, dest: Path = BRONZE_FOSSIL) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / "ie_fossil_30min.csv"
    if path.exists():
        print(f"Left existing {path.name} untouched")
        return path
    frames = []
    for slice_start, slice_end in _year_slices(start, end):
        url = f"{API}?country=ie&start={slice_start.isoformat()}&end={slice_end.isoformat()}"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = json.loads(response.read())
        stamps = [
            datetime.fromtimestamp(second, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            for second in payload["unix_seconds"]
        ]
        frame = pd.DataFrame({"ts_utc": stamps})
        for item in payload["production_types"]:
            column = NAMES.get(item["name"])
            if column:
                frame[column] = item["data"]
        frames.append(frame)
        print(f"Fossil split {slice_start} to {slice_end}: {len(frame)} rows")

    out = pd.concat(frames, ignore_index=True)
    for column in NAMES.values():
        if column not in out.columns:
            out[column] = pd.NA
    payload = out.to_csv(index=False)
    if not write_text_new(path, payload):
        print(f"Left existing {path.name} untouched")
    return path


def fossil_shares(path: Path) -> dict:
    """Energy shares of the fossil fuels. 30 minutes is half a megawatt hour."""
    frame = pd.read_csv(path)
    for column in NAMES.values():
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    # A blank fuel reading is not zero. Shares use only slots where every fuel is present.
    complete = frame.dropna(subset=list(NAMES.values()))
    totals = {column: float(complete[column].sum() * 0.5) for column in NAMES.values()}
    fossil = sum(totals.values())
    shares = {name.replace("_mw", ""): (value / fossil if fossil else None) for name, value in totals.items()}
    return {
        "source": "ENTSO-E generation for Ireland, via energy-charts.info (Fraunhofer ISE)",
        "resolution": "30 minutes",
        "geography": "Ireland (Republic). This is not the all-island EirGrid total.",
        "kind": "measured fuels, derived shares",
        "rows": int(len(frame)),
        "rows_with_all_fuels": int(len(complete)),
        "rows_dropped_as_incomplete": int(len(frame) - len(complete)),
        "first": None if frame.empty else str(frame["ts_utc"].iloc[0]),
        "last": None if frame.empty else str(frame["ts_utc"].iloc[-1]),
        "energy_mwh": {name.replace("_mw", ""): round(value, 1) for name, value in totals.items()},
        "share_of_fossil": {name: None if value is None else round(value, 4) for name, value in shares.items()},
        "note": (
            "I use this only to say what the thermal plant is made of. "
            "I do not convert it into a grammes per kWh series."
        ),
    }
