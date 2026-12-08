"""Folders I use for the raw files and the tables I build from them."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
BRONZE = DATA / "bronze"
BRONZE_EXCEL = BRONZE / "excel"
BRONZE_CSV = BRONZE / "csv"
BRONZE_CO2 = BRONZE / "co2"
BRONZE_FOSSIL = BRONZE / "fossil"
LANDING = DATA / "landing" / "stream"
SILVER = DATA / "silver" / "system_15min"
GOLD = DATA / "gold"
CHECKPOINT = DATA / "checkpoints"
