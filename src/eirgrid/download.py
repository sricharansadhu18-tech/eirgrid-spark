"""Download EirGrid's quarterly workbooks and the CO2 series I can still get.

The system workbooks are the official files on eirgrid.ie. I checked the
names on 8 December 2026. CO2 intensity is not in those workbooks. The
Smart Grid Dashboard API that used to serve it was down when I tried, so
I fall back to the Solas33 archive of that same dashboard feed and I do
not fill the gap after the archive stops.
"""

from __future__ import annotations

import csv
import io
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

from eirgrid.paths import BRONZE_CO2, BRONZE_EXCEL, GOLD
from eirgrid.storage import write_bytes_new, write_text_new

PUBLICATIONS = "https://cms.eirgrid.ie/sites/default/files/publications/"

# Both System-Data-Qtr-Hourly-2022-2023.xlsx and the _0 file answer HTTP 200.
# I use the _0 file. It is the larger workbook.
WORKBOOKS = (
    {"years": (2022, 2023), "name": "System-Data-Qtr-Hourly-2022-2023_0.xlsx"},
    {"years": (2024,), "name": "System-Data-Qtr-Hourly-2024.xlsx"},
    {"years": (2025,), "name": "System-Data-Qtr-Hourly-2025-v13.xlsx"},
    {"years": (2026,), "name": "System-Data-Qtr-Hourly-2026-V10.xlsx"},
)

CHART = "https://www.smartgriddashboard.com/api/chart/"
SERVICE = "https://www.smartgriddashboard.com/DashboardService.svc/data"
SOLAS = "https://data.solas33.com/v1/eirgrid/grid_15min/{month}.csv"
USER_AGENT = "Mozilla/5.0"


def _request(url: str, timeout: int = 180) -> tuple[int, bytes, str]:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/csv, */*",
            "Eirgrid-Content-Request": "Nextjs",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as error:
        return error.code, error.read() if error.fp else b"", ""


def workbooks_for_years(years: set[int]) -> list[dict]:
    chosen = []
    for item in WORKBOOKS:
        if years.intersection(item["years"]):
            chosen.append(item)
    if not chosen:
        known = sorted({year for item in WORKBOOKS for year in item["years"]})
        raise ValueError(f"No workbook covers {sorted(years)}. I have files for {known}.")
    return chosen


def download_history(years: set[int], dest: Path = BRONZE_EXCEL) -> list[Path]:
    """Save the official xlsx files that cover the requested years."""
    dest.mkdir(parents=True, exist_ok=True)
    written = []
    for item in workbooks_for_years(years):
        url = PUBLICATIONS + item["name"]
        status, body, _ = _request(url)
        if status != 200 or len(body) < 1000:
            raise RuntimeError(f"Workbook download failed ({status}) for {url}")
        path = dest / item["name"]
        if write_bytes_new(path, body):
            print(f"Downloaded {path.name} ({len(body)} bytes)")
        else:
            print(f"Left existing {path.name} untouched")
        written.append(path)
    return written


def _chart_co2(day: date) -> dict:
    stamp = day.strftime("%d-%b-%Y")
    query = urllib.parse.urlencode(
        {
            "region": "ALL",
            "chartType": "default",
            "dateRange": "day",
            "dateFrom": stamp,
            "dateTo": stamp,
            "areas": "co2intensity,co2emission",
        }
    )
    status, body, _ = _request(CHART + "?" + query, timeout=40)
    rows = []
    if status == 200 and body:
        try:
            payload = json.loads(body)
            rows = [row for row in payload.get("Rows", []) if row.get("Value") is not None]
        except json.JSONDecodeError:
            rows = []
    return {"url": CHART, "status": status, "rows_with_values": len(rows)}


def _service_co2(day: date) -> dict:
    start = day.strftime("%d-%b-%Y")
    end = day.strftime("%d-%b-%Y")
    query = urllib.parse.urlencode(
        {
            "area": "co2intensity",
            "region": "ALL",
            "datefrom": start,
            "dateto": end,
        }
    )
    status, body, _ = _request(SERVICE + "?" + query, timeout=40)
    return {
        "url": SERVICE,
        "status": status,
        "bytes": len(body),
        "looks_like_rows": b"Rows" in body[:500] or b"EffectiveTime" in body[:500],
    }


def probe_official_co2(day: date | None = None) -> dict:
    """Ask the live dashboard once. I record the answer and I do not invent rows."""
    day = day or date(2026, 11, 1)
    chart = _chart_co2(day)
    service = _service_co2(day)
    return {
        "probed_on": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "day": day.isoformat(),
        "chart": chart,
        "dashboard_service": service,
        "official_15min_available": chart["rows_with_values"] > 0 or service["looks_like_rows"],
    }


def _month_key(year: int, month: int) -> str:
    return f"{year:04d}-{month:02d}"


def download_co2_month(year: int, month: int, dest: Path = BRONZE_CO2) -> dict:
    """One month of all-island CO2 intensity, or a note that the month is absent."""
    dest.mkdir(parents=True, exist_ok=True)
    key = _month_key(year, month)
    path = dest / f"co2_{key}.csv"
    if path.exists():
        existing = _summarise_existing_co2(path)
        existing["month"] = key
        existing["solas_status"] = "left untouched"
        print(f"Left existing {path.name} untouched")
        return existing
    url = SOLAS.format(month=key)
    status, body, _ = _request(url, timeout=90)
    result = {
        "month": key,
        "solas_status": status,
        "rows": 0,
        "first": None,
        "last": None,
        "min_dashboard_solar_mw": None,
        "path": None,
    }
    if status == 404:
        result["note"] = "No archive file for this month."
        return result
    if status != 200:
        result["note"] = f"Archive request failed with HTTP {status}."
        return result

    text = body.decode("utf-8", "replace")
    reader = csv.DictReader(text.splitlines())
    rows = []
    solar_min = None
    for row in reader:
        if row.get("series") == "solar" and row.get("region") == "ALL" and row.get("value"):
            try:
                value = float(row["value"])
            except ValueError:
                value = None
            if value is not None and (solar_min is None or value < solar_min):
                solar_min = value
        if row.get("series") != "co2" or row.get("region") != "ALL":
            continue
        raw = (row.get("value") or "").strip()
        if raw == "":
            continue
        rows.append((row["ts_utc"], raw))

    result["min_dashboard_solar_mw"] = solar_min
    if not rows:
        result["note"] = "The archive file has no CO2 intensity values."
        return result

    path = dest / f"co2_{key}.csv"
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["ts_utc", "co2_g_per_kwh", "source"])
    for stamp, value in rows:
        writer.writerow([stamp, value, "solas33 archive of EirGrid Smart Grid Dashboard"])
    if write_text_new(path, buffer.getvalue()):
        print(f"Saved CO2 archive {path.name} ({len(rows)} rows)")
    else:
        print(f"Left existing {path.name} untouched")
    result["rows"] = len(rows)
    result["first"] = rows[0][0]
    result["last"] = rows[-1][0]
    result["path"] = str(path)
    result["source"] = "Solas33 Data Hub archive of the EirGrid dashboard"
    return result


def download_co2(years: set[int], month: int | None = None, dest: Path = BRONZE_CO2) -> dict:
    """Probe the official API, then pull archive months. Blank months stay blank."""
    dest.mkdir(parents=True, exist_ok=True)
    probe = probe_official_co2()
    months = []
    for year in sorted(years):
        month_numbers = [month] if month else list(range(1, 13))
        for month_number in month_numbers:
            months.append(download_co2_month(year, month_number, dest))
    summary = {
        "official_probe": probe,
        "archive": "https://data.solas33.com/v1/eirgrid/grid_15min/",
        "archive_credit": "Solas33 Data Hub (data.solas33.com). Original publisher: EirGrid Group.",
        "months": months,
    }
    # The status file is a derived note. The month CSVs under bronze are the raw archive and are not replaced.
    GOLD.mkdir(parents=True, exist_ok=True)
    public = {
        "official_15min_available": probe["official_15min_available"],
        "probed_on": probe["probed_on"],
        "chart_status": probe["chart"]["status"],
        "chart_rows_with_values": probe["chart"]["rows_with_values"],
        "dashboard_service_status": probe["dashboard_service"]["status"],
        "archive_months_with_values": [
            {"month": item["month"], "rows": item["rows"], "first": item["first"], "last": item["last"]}
            for item in months
            if item["rows"]
        ],
        "dashboard_solar_min_mw": _min_solar(months),
        "credit": summary["archive_credit"],
    }
    (GOLD / "co2_sources.json").write_text(json.dumps(public, indent=2) + "\n", encoding="utf-8")
    print(
        "Official CO2 probe: "
        f"chart HTTP {probe['chart']['status']} with {probe['chart']['rows_with_values']} values, "
        f"DashboardService HTTP {probe['dashboard_service']['status']}"
    )
    filled = [item for item in months if item["rows"]]
    print(f"Archive months with CO2 values: {len(filled)}")
    return summary


def _summarise_existing_co2(path: Path) -> dict:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    stamps = [row["ts_utc"] for row in rows if row.get("ts_utc")]
    return {
        "rows": len(rows),
        "first": stamps[0] if stamps else None,
        "last": stamps[-1] if stamps else None,
        "min_dashboard_solar_mw": None,
        "path": str(path),
        "source": "Solas33 Data Hub archive of the EirGrid dashboard",
        "note": "File was already on disk. I did not download it again or change it.",
    }


def _min_solar(months: list[dict]) -> float | None:
    values = [item["min_dashboard_solar_mw"] for item in months if item["min_dashboard_solar_mw"] is not None]
    if not values:
        return None
    return min(values)
