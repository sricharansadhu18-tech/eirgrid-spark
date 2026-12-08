"""Download the official quarter-hourly workbooks and write one CSV per file.

The workbooks are yearly (2022 and 2023 share a file). A month filter only
drops rows after the download. I do not commit the workbooks or the CSVs.
"""

from __future__ import annotations

import urllib.request
from pathlib import Path

import pandas as pd

from eirgrid.catalog import quarter_hourly_urls, summary_url
from eirgrid.columns import clean_name, keep_column

ROOT = Path(__file__).resolve().parents[2]
BRONZE = ROOT / "data" / "bronze"
XLSX_DIR = BRONZE / "xlsx"
CSV_DIR = BRONZE / "csv"


def _download(url: str, dest: Path, refresh: bool) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and not refresh:
        print(f"Already have {dest.name}")
        return dest
    print(f"Downloading {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(request, timeout=180) as response, tmp.open("wb") as handle:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            handle.write(chunk)
    if tmp.stat().st_size < 1000 or tmp.read_bytes()[:2] != b"PK":
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Download did not look like an Excel file: {url}")
    tmp.replace(dest)
    print(f"Wrote {dest} ({dest.stat().st_size} bytes)")
    return dest


def download_workbooks(years: list[int], refresh: bool = False) -> list[Path]:
    paths = []
    for name, url in quarter_hourly_urls(years):
        paths.append(_download(url, XLSX_DIR / name, refresh))
    return paths


def download_summary(refresh: bool = False) -> Path:
    return _download(summary_url(), XLSX_DIR / "summary.xlsx", refresh)


def _drop_junk_columns(frame: pd.DataFrame) -> pd.DataFrame:
    keep = []
    for column in frame.columns:
        text = str(column).strip()
        if not text or text.lower().startswith("unnamed"):
            continue
        if len(text) > 60 or "queries relating" in text.lower():
            continue
        keep.append(column)
    return frame.loc[:, keep]


def excel_to_csv(
    workbooks: list[Path],
    years: list[int],
    months: list[int] | None,
) -> Path:
    """Write bronze CSVs for the years and months I asked for."""
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    for old in CSV_DIR.glob("*.csv"):
        old.unlink()

    year_set = set(years)
    month_set = set(months) if months else None
    written = 0
    for path in workbooks:
        frame = pd.read_excel(path, sheet_name="System Data", engine="openpyxl")
        frame = _drop_junk_columns(frame)
        if "DateTime" not in frame.columns:
            raise RuntimeError(f"{path.name} has no DateTime column")
        frame["DateTime"] = pd.to_datetime(frame["DateTime"])
        frame = frame[frame["DateTime"].dt.year.isin(year_set)]
        if month_set is not None:
            frame = frame[frame["DateTime"].dt.month.isin(month_set)]
        if frame.empty:
            print(f"{path.name}: no rows in the requested years and months")
            continue

        cleaned_headers = {clean_name(column) for column in frame.columns}
        has_batteries = int("ai_batteries" in cleaned_headers)
        has_greenlink = int("greenlink_i_c" in cleaned_headers)
        frame.insert(0, "source_file", path.name)
        frame.insert(1, "source_has_batteries", has_batteries)
        frame.insert(2, "source_has_greenlink", has_greenlink)
        frame["DateTime"] = frame["DateTime"].dt.strftime("%Y-%m-%d %H:%M:%S")

        renamed = {column: clean_name(column) for column in frame.columns}
        frame = frame.rename(columns=renamed)
        dropped = [column for column in frame.columns if not keep_column(column)]
        if dropped:
            pretty = ", ".join(column.replace("\n", " ") for column in dropped)
            print(f"{path.name}: leaving out {pretty}")
        frame = frame.loc[:, [column for column in frame.columns if keep_column(column)]]

        out = CSV_DIR / f"{path.stem}.csv"
        frame.to_csv(out, index=False)
        written += len(frame)
        print(f"Wrote {out.name} ({len(frame)} rows, batteries={has_batteries}, greenlink={has_greenlink})")

    if written == 0:
        raise RuntimeError("No quarter-hourly rows matched the year and month filter.")
    return CSV_DIR
