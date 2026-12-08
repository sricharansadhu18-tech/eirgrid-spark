"""CO2 intensity.

The quarter-hourly workbooks do not have CO2. The Smart Grid Dashboard is the
15-minute source. When I built this, its chart API returned no CO2 rows and
DashboardService.svc returned HTTP 503. SEMO's market-data pages do not list
a CO2 series.

What I use instead:
- 15-minute all-island intensity from the Solas33 mirror of the dashboard,
  for the months that mirror actually has. Those stamps are Irish local time
  even though the file labels them as UTC.
- Annual Ireland intensity (gCO2/kWh) from the "Fuel Mix & CO2" sheet of
  EirGrid's system and renewable summary workbook. That sheet says the
  figures come from SEAI. It is one number per year, not 15-minute data.
  I do not spread it across the year.
"""

from __future__ import annotations

import csv
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from io import StringIO
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook

from eirgrid.catalog import CHART_API, DASHBOARD_SERVICE, MIRROR_FILE, MIRROR_INDEX

ROOT = Path(__file__).resolve().parents[2]
BRONZE = ROOT / "data" / "bronze"
CO2_CSV = BRONZE / "co2_15min.csv"
CO2_NOTE = BRONZE / "co2_fetch_note.json"


def _get(url: str, timeout: int = 60) -> tuple[int, bytes]:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/csv,*/*"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read() if exc.fp else b""
        return exc.code, body


def probe_dashboard() -> dict:
    """Ask the live dashboard for one winter day and record what comes back."""
    note: dict = {"checked_on": date.today().isoformat()}
    chart_day = "01-Jan-2026"
    query = urllib.parse.urlencode(
        {
            "region": "ALL",
            "chartType": "default",
            "dateRange": "day",
            "dateFrom": chart_day,
            "dateTo": chart_day,
            "areas": "co2intensity,co2emission",
        }
    )
    status, body = _get(CHART_API + "?" + query)
    rows = None
    try:
        payload = json.loads(body.decode("utf-8", "replace"))
        rows = payload.get("Rows") if isinstance(payload, dict) else None
    except json.JSONDecodeError:
        payload = None
    note["chart_api"] = {
        "url": CHART_API,
        "status": status,
        "row_count": len(rows) if isinstance(rows, list) else None,
        "areas": "co2intensity,co2emission",
        "day": chart_day,
    }

    service = (
        DASHBOARD_SERVICE
        + "?area=co2intensity&region=ALL&datefrom=01-Jan-2026+00:00&dateto=02-Jan-2026+00:00"
    )
    status, body = _get(service)
    note["dashboard_service"] = {
        "url": DASHBOARD_SERVICE,
        "status": status,
        "body_start": body[:120].decode("utf-8", "replace"),
    }
    return note


def _mirror_months(years: list[int], months: list[int] | None) -> list[tuple[int, int]]:
    status, body = _get(MIRROR_INDEX)
    found: list[tuple[int, int]] = []
    if status != 200:
        return found
    try:
        payload = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError:
        return found
    wanted_years = set(years)
    wanted_months = set(months) if months else None
    for item in payload.get("files", []):
        name = str(item.get("path", "")).rsplit("/", 1)[-1]
        if not name.endswith(".csv") or len(name) < 11:
            continue
        try:
            year = int(name[0:4])
            month = int(name[5:7])
        except ValueError:
            continue
        if year not in wanted_years:
            continue
        if wanted_months is not None and month not in wanted_months:
            continue
        found.append((year, month))
    return sorted(set(found))


def download_mirror_co2(years: list[int], months: list[int] | None) -> Path | None:
    """Save all-island CO2 rows from the mirror. Stamps are kept as local time."""
    pairs = _mirror_months(years, months)
    records: list[dict] = []
    used_files: list[str] = []
    solar_min = None
    solar_max = None
    for year, month in pairs:
        url = MIRROR_FILE.format(year=year, month=month)
        status, body = _get(url)
        if status != 200:
            print(f"CO2 mirror {year}-{month:02d}: HTTP {status}")
            continue
        reader = csv.DictReader(StringIO(body.decode("utf-8", "replace")))
        count = 0
        for row in reader:
            series = row.get("series")
            if row.get("region") != "ALL":
                continue
            raw = (row.get("value") or "").strip()
            if raw == "":
                continue
            if series == "solar":
                value = float(raw)
                solar_min = value if solar_min is None else min(solar_min, value)
                solar_max = value if solar_max is None else max(solar_max, value)
                continue
            if series != "co2":
                continue
            stamp = row.get("ts_utc", "").replace("T", " ").replace("Z", "")
            records.append(
                {
                    "ts_local": stamp,
                    "co2_g_per_kwh": float(raw),
                    "co2_source": "solas33_dashboard_mirror",
                }
            )
            count += 1
        if count:
            used_files.append(f"{year}-{month:02d}")
            print(f"CO2 mirror {year}-{month:02d}: {count} readings")

    CO2_CSV.parent.mkdir(parents=True, exist_ok=True)
    if not records:
        print("No 15-minute CO2 rows from the mirror.")
        return None
    frame = pd.DataFrame(records).drop_duplicates("ts_local", keep="first")
    frame.to_csv(CO2_CSV, index=False)
    print(f"Wrote {CO2_CSV.name} ({len(frame)} rows) from {', '.join(used_files)}")
    if solar_min is not None:
        # Stashed beside the CSV so the notes can quote a solar value I actually saw.
        CO2_CSV.with_suffix(".solar.json").write_text(
            json.dumps({"all_island_solar_min_mw": solar_min, "all_island_solar_max_mw": solar_max}),
            encoding="utf-8",
        )
        print(f"Mirror all-island solar ranged from {solar_min} MW to {solar_max} MW")
    return CO2_CSV


def fetch_co2(years: list[int], months: list[int] | None) -> tuple[dict, Path | None]:
    note = probe_dashboard()
    chart_rows = (note.get("chart_api") or {}).get("row_count") or 0
    if chart_rows:
        note["used_15min"] = "eirgrid_dashboard_chart"
        # I have not seen this succeed. If it does, the mirror is still a
        # fallback only when the chart is empty. A non-empty chart would
        # need its own parser. I record it and still load the mirror so the
        # historical months, which the chart does not page through here, remain.
    path = download_mirror_co2(years, months)
    note["used_15min"] = "solas33_dashboard_mirror" if path else None
    note["mirror_index"] = MIRROR_INDEX
    note["note"] = (
        "15-minute CO2 is not in the quarter-hourly workbooks. "
        "The dashboard chart API and DashboardService did not return history. "
        "I use the Solas33 mirror of the dashboard where it has rows, "
        "and the annual SEAI series in the EirGrid summary workbook for the long record. "
        "I do not fill the gaps."
    )
    CO2_NOTE.parent.mkdir(parents=True, exist_ok=True)
    CO2_NOTE.write_text(json.dumps(note, indent=2) + "\n", encoding="utf-8")
    return note, path


def _rows(path: Path, sheet: str) -> list[tuple]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        worksheet = workbook[sheet]
        return [tuple(row) for row in worksheet.iter_rows(values_only=True)]
    finally:
        workbook.close()


def parse_annual_co2(summary_xlsx: Path) -> pd.DataFrame:
    """Ireland annual gCO2/kWh from the summary workbook."""
    rows = _rows(summary_xlsx, "Fuel Mix & CO2")
    for index, row in enumerate(rows[:-1]):
        if not row or row[0] != "Year":
            continue
        nxt = rows[index + 1]
        label = str(nxt[0]) if nxt and nxt[0] is not None else ""
        if not label.startswith("Intensity"):
            continue
        records = []
        for column, year in enumerate(row):
            if isinstance(year, (int, float)) and 1900 <= int(year) <= 2100:
                value = nxt[column] if column < len(nxt) else None
                if isinstance(value, (int, float)):
                    records.append(
                        {
                            "year": int(year),
                            "region": "Ireland",
                            "intensity_g_per_kwh": float(value),
                            "source": "SEAI, via EirGrid system and renewable summary workbook",
                        }
                    )
        if not records:
            break
        return pd.DataFrame(records)
    raise RuntimeError(f"No annual CO2 intensity table in {summary_xlsx}")


def parse_annual_fuel_mix(summary_xlsx: Path) -> pd.DataFrame:
    """Calendar-year fuel mix as a share of demand, from the same sheet.

    This is the annual metered fuel mix. It is not a split of the 15-minute
    conventional remainder.
    """
    rows = _rows(summary_xlsx, "Fuel Mix & CO2")
    year_index = None
    for index, row in enumerate(rows[:-1]):
        years = [
            value
            for value in row
            if isinstance(value, (int, float)) and 1990 <= int(value) <= 2035
        ]
        nxt = rows[index + 1]
        if len(years) >= 4 and nxt and nxt[0] == "Fuel Type":
            year_index = index
            break
    if year_index is None:
        raise RuntimeError(f"No calendar-year fuel mix table in {summary_xlsx}")

    year_row = rows[year_index]
    label_row = rows[year_index - 1]
    region_starts = [
        (column, str(value).strip())
        for column, value in enumerate(label_row)
        if isinstance(value, str) and value.strip() in {"Ireland", "Northern Ireland", "All Island"}
    ]
    if not region_starts:
        raise RuntimeError("Fuel mix table has no Ireland / Northern Ireland / All Island headers")

    specs = []
    for position, (start, region) in enumerate(region_starts):
        stop = region_starts[position + 1][0] if position + 1 < len(region_starts) else len(year_row)
        for column in range(start, stop):
            year = year_row[column] if column < len(year_row) else None
            if isinstance(year, (int, float)) and 1990 <= int(year) <= 2035:
                specs.append((region, int(year), column, column + 1))

    records = []
    for row in rows[year_index + 2 :]:
        name = row[0] if row else None
        if not isinstance(name, str) or not name.strip():
            break
        if name.startswith("Note") or name.startswith("Updated"):
            break
        for region, year, gwh_col, share_col in specs:
            gwh = row[gwh_col] if gwh_col < len(row) else None
            share = row[share_col] if share_col < len(row) else None
            if not isinstance(gwh, (int, float)) or not isinstance(share, (int, float)):
                continue
            records.append(
                {
                    "year": year,
                    "region": region,
                    "fuel": name.strip(),
                    "gwh": float(gwh),
                    "share_of_demand": float(share),
                }
            )
    if not records:
        raise RuntimeError("Fuel mix table had years but no fuel rows")
    return pd.DataFrame(records)
