"""Download the November 2026 grid extract and hourly weather."""

from __future__ import annotations

import csv
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
GRID_CSV = RAW / "grid_15min_2026-11.csv"
WEATHER_CSV = RAW / "weather_hourly_2026-11.csv"

GRID_URL = "https://data.solas33.com/v1/eirgrid/grid_15min/2026-11.csv"
WEATHER_URL = (
    "https://archive-api.open-meteo.com/v1/archive"
    "?latitude=53.35,51.90,52.70,54.22"
    "&longitude=-6.26,-8.47,-8.92,-9.99"
    "&start_date=2026-11-01&end_date=2026-11-30"
    "&hourly=temperature_2m,wind_speed_10m,shortwave_radiation,cloud_cover"
    "&timezone=Europe%2FDublin"
)

# Dublin, Cork, Shannon, Belmullet. November is GMT, so these hours match EirGrid.
STATIONS = ("Dublin", "Cork", "Shannon", "Belmullet")


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "eirgrid-hourly"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return response.read()


def download_grid(dest: Path = GRID_CSV) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(_get(GRID_URL))
    return dest


def download_weather(dest: Path = WEATHER_CSV) -> Path:
    payload = json.loads(_get(WEATHER_URL))
    if not isinstance(payload, list) or len(payload) != 4:
        raise RuntimeError("Open-Meteo did not return the four stations")

    hours = payload[0]["hourly"]["time"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(
            ["hour", "temperature_c", "wind_speed_kmh", "shortwave_wm2", "cloud_cover"]
        )
        for index, hour in enumerate(hours):
            temps, speeds, radiation, clouds = [], [], [], []
            for site in payload:
                hourly = site["hourly"]
                temps.append(hourly["temperature_2m"][index])
                speeds.append(hourly["wind_speed_10m"][index])
                radiation.append(hourly["shortwave_radiation"][index])
                clouds.append(hourly["cloud_cover"][index])
            if None in temps + speeds + radiation + clouds:
                continue
            stamp = hour.replace("T", " ") + ":00"
            writer.writerow(
                [
                    stamp,
                    round(sum(temps) / len(temps), 2),
                    round(sum(speeds) / len(speeds), 2),
                    round(sum(radiation) / len(radiation), 1),
                    round(sum(clouds) / len(clouds), 1),
                ]
            )
    return dest


def ensure_raw(refresh: bool = False) -> tuple[Path, Path]:
    if refresh or not GRID_CSV.exists():
        download_grid()
    if refresh or not WEATHER_CSV.exists():
        download_weather()
    return GRID_CSV, WEATHER_CSV
