"""Poll the Smart Grid Dashboard once and land a new file.

Each call writes a new file. I do not replace an earlier landing file.
Wind and solar actuals and forecasts come back. Demand and CO2 were empty
when I tried, so those files record the empty response and I do not invent rows.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from eirgrid.paths import LANDING
from eirgrid.storage import write_text_new

CHART = "https://www.smartgriddashboard.com/api/chart/"
INTERCONN = "https://www.interconn.smartgriddashboard.com/api/Interconnector/{start}/{end}/{region}"

# FieldName values the chart API uses. demandactual arrives as SYSTEM_DEMAND.
WATCHED_FIELDS = (
    "WIND_ACTUAL",
    "WIND_FCAST",
    "SOLAR_ACTUAL",
    "SOLAR_FCAST",
    "SYSTEM_DEMAND",
    "CO2_INTENSITY",
    "CO2_EMISSIONS",
)


def fields_without_values(counts: dict[str, int]) -> list[str]:
    """Series we asked for that came back with no numbers at all."""
    return [name for name in WATCHED_FIELDS if counts.get(name, 0) == 0]


def format_poll_stamp(stamp: str) -> str:
    """20261216T192932Z becomes 2026-12-16 19:29:32 UTC. Anything else is returned as it arrived."""
    if len(stamp) == 16 and stamp[8] == "T" and stamp.endswith("Z") and stamp[:8].isdigit():
        return f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]} UTC"
    return stamp


def _get(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0", "Eirgrid-Content-Request": "Nextjs"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())


def poll(day: date, region: str = "ALL", landing: Path = LANDING) -> list[Path]:
    landing.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    day_text = day.strftime("%d-%b-%Y")
    written = []

    areas = "windactual,windforecast,solaractual,solarforecast,demandactual,co2intensity,co2emission"
    query = urllib.parse.urlencode(
        {
            "region": region,
            "chartType": "default",
            "dateRange": "day",
            "dateFrom": day_text,
            "dateTo": day_text,
            "areas": areas,
        }
    )
    chart = _get(CHART + "?" + query)
    rows = chart.get("Rows") or []
    chart_path = landing / f"chart_{region}_{day.strftime('%Y%m%d')}_{stamp}.json"
    if write_text_new(chart_path, json.dumps(chart)):
        written.append(chart_path)

    jsonl_path = landing / f"chart_rows_{region}_{day.strftime('%Y%m%d')}_{stamp}.jsonl"
    body = "".join(json.dumps(row) + "\n" for row in rows)
    if write_text_new(jsonl_path, body):
        written.append(jsonl_path)

    counts: dict[str, int] = {}
    for row in rows:
        name = str(row.get("FieldName") or "")
        if row.get("Value") is not None:
            counts[name] = counts.get(name, 0) + 1
    note = {
        "polled_at_utc": stamp,
        "day": day.isoformat(),
        "region": region,
        "rows": len(rows),
        "fields_with_values": counts,
        "empty_fields": fields_without_values(counts),
    }
    note_path = landing / f"chart_status_{region}_{day.strftime('%Y%m%d')}_{stamp}.json"
    if write_text_new(note_path, json.dumps(note, indent=2) + "\n"):
        written.append(note_path)

    url = INTERCONN.format(
        start=day.strftime("%Y%m%d") + "0000",
        end=day.strftime("%Y%m%d") + "2359",
        region=region,
    )
    try:
        inter = _get(url)
    except Exception as error:  # noqa: BLE001
        inter = {"error": str(error)}
    inter_path = landing / f"interconn_{region}_{day.strftime('%Y%m%d')}_{stamp}.json"
    if write_text_new(inter_path, json.dumps(inter)):
        written.append(inter_path)
    return written
