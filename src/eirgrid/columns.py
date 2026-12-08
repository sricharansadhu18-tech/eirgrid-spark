"""Column names I use after reading the quarter-hourly workbooks."""

from __future__ import annotations

# Headers I always try to keep. I also keep anything that looks like a
# measured flow (see keep_column) so a new interconnector is not dropped.
KEEP_EXACT = {
    "datetime",
    "gmt_offset",
    "snsp",
    "source_file",
    "source_has_batteries",
    "source_has_greenlink",
}

KEEP_TOKENS = (
    "demand",
    "generation",
    "hydro",
    "batteries",
    "i_c",
    "snsp",
    "oversupply",
    "flow",
)

META_STRINGS = {"datetime", "source_file"}
META_INTS = {"gmt_offset", "source_has_batteries", "source_has_greenlink"}


def clean_name(name: str) -> str:
    """Turn a workbook header into a plain column name."""
    return (
        str(name)
        .strip()
        .lower()
        .replace("/", "_")
        .replace("-", "_")
        .replace(" ", "_")
    )


def keep_column(name: str) -> bool:
    if name in KEEP_EXACT:
        return True
    return any(token in name for token in KEEP_TOKENS)
