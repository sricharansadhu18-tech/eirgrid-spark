"""Optional poll of the live Smart Grid Dashboard chart API.

I call this by hand or from cron. It is not part of the history build.
Wind and solar return rows. Demand and CO2 were empty when I tried them,
and the old DashboardService returns HTTP 503, so I do not use this poll
to fill history.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

from eirgrid.catalog import CHART_API

ROOT = Path(__file__).resolve().parents[2]
LANDING = ROOT / "data" / "landing" / "stream"

# I ask for demand and CO2 as well so a later fix is visible in the saved file.
AREAS = "windactual,windforecast,solaractual,solarforecast,demandactual,co2intensity,co2emission"


def _get(url: str) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0", "Eirgrid-Content-Request": "Nextjs"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read().decode("utf-8"))


def poll(day: date, region: str = "ALL") -> Path:
    stamp = day.strftime("%d-%b-%Y")
    query = urllib.parse.urlencode(
        {
            "region": region,
            "chartType": "default",
            "dateRange": "day",
            "dateFrom": stamp,
            "dateTo": stamp,
            "areas": AREAS,
        }
    )
    payload = _get(CHART_API + "?" + query)
    LANDING.mkdir(parents=True, exist_ok=True)
    dest = LANDING / f"chart_{region}_{day.isoformat()}.json"
    dest.write_text(json.dumps(payload), encoding="utf-8")
    counts: dict[str, int] = {}
    for row in payload.get("Rows", []):
        name = str(row.get("FieldName") or "unknown")
        counts[name] = counts.get(name, 0) + 1
    print(f"Wrote {dest} ({dest.stat().st_size} bytes)")
    if counts:
        for name, count in sorted(counts.items()):
            print(f"  {name}: {count}")
    else:
        print("  no rows")
    return dest
