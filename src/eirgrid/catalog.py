"""Official files I download.

I checked these names on 8 Dec 2026 against
https://www.eirgrid.ie/grid/system-and-renewable-data-reports
and the publication pages linked from there.
"""

from __future__ import annotations

BASE = "https://cms.eirgrid.ie/sites/default/files/publications/"

# 2022 and 2023 share one workbook. The reports page links the "_0" file.
# A shorter file with a trailing underscore is on an older page. I use the
# reports-page file.
QUARTER_HOURLY = {
    2022: "System-Data-Qtr-Hourly-2022-2023_0.xlsx",
    2023: "System-Data-Qtr-Hourly-2022-2023_0.xlsx",
    2024: "System-Data-Qtr-Hourly-2024.xlsx",
    2025: "System-Data-Qtr-Hourly-2025-v13.xlsx",
    2026: "System-Data-Qtr-Hourly-2026-V10.xlsx",
}

SUMMARY_NAME = "System-and-Renewable-Data-Summary-Report-V31.xlsx"

CHART_API = "https://www.smartgriddashboard.com/api/chart/"
DASHBOARD_SERVICE = "https://www.smartgriddashboard.com/DashboardService.svc/data"
MIRROR_INDEX = "https://data.solas33.com/v1/eirgrid/grid_15min/"
MIRROR_FILE = "https://data.solas33.com/v1/eirgrid/grid_15min/{year}-{month:02d}.csv"

# Positive interconnector MW in these workbooks is a net import into the
# all-island system. I checked that against the demand and generation columns.
CREDIT = "Supported by EirGrid Group Data"


def quarter_hourly_urls(years: list[int]) -> list[tuple[str, str]]:
    """Unique (filename, url) pairs for the requested years, in year order."""
    seen: dict[str, str] = {}
    for year in sorted(years):
        if year not in QUARTER_HOURLY:
            known = ", ".join(str(y) for y in sorted(QUARTER_HOURLY))
            raise ValueError(f"I do not have a workbook mapped for {year}. Known years: {known}.")
        name = QUARTER_HOURLY[year]
        seen.setdefault(name, BASE + name)
    return list(seen.items())


def summary_url() -> str:
    return BASE + SUMMARY_NAME
