"""Turn each official workbook into a CSV without renaming or filling anything.

The xlsx stays in data/bronze/excel as I downloaded it. The CSV is the same
sheet, with the long note column dropped, so Spark can read it.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from eirgrid.paths import BRONZE_CSV
from eirgrid.storage import write_text_new


def _keep_column(name) -> bool:
    if not isinstance(name, str):
        return False
    text = name.strip()
    if text == "" or text.startswith("Unnamed"):
        return False
    if len(text) > 40:
        return False
    return True


def workbook_to_csv(path: Path, dest: Path = BRONZE_CSV) -> Path:
    """Copy one sheet to CSV. The xlsx is not edited. An existing CSV is not replaced."""
    dest.mkdir(parents=True, exist_ok=True)
    out = dest / f"{path.stem}.csv"
    if out.exists():
        print(f"Left existing {out.name} untouched")
        return out
    frame = pd.read_excel(path, sheet_name=0)
    keep = [column for column in frame.columns if _keep_column(column)]
    frame = frame.loc[:, keep]
    frame = frame.dropna(subset=["DateTime"])
    frame["DateTime"] = pd.to_datetime(frame["DateTime"]).dt.strftime("%Y-%m-%d %H:%M:%S")
    payload = frame.to_csv(index=False)
    if not write_text_new(out, payload):
        print(f"Left existing {out.name} untouched")
        return out
    print(f"Bronze CSV {out.name}: {len(frame)} rows, {len(frame.columns)} columns")
    return out


def convert_workbooks(paths: list[Path], dest: Path = BRONZE_CSV) -> list[Path]:
    return [workbook_to_csv(path, dest) for path in paths]
