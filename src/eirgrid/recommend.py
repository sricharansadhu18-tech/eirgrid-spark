"""Decide which source has room to increase in a given hour."""

from __future__ import annotations

import math

import pandas as pd


def _missing(value: float | None) -> bool:
    if value is None:
        return True
    try:
        return math.isnan(float(value))
    except (TypeError, ValueError):
        return True


def recommend_mode(
    demand_mw: float | None,
    wind_mw: float | None,
    solar_mw: float | None,
    wind_speed_kmh: float | None,
    shortwave_wm2: float | None,
) -> str:
    """wind, solar, flexible, or hold.

    flexible means the gap (demand minus wind minus solar) has to be covered
    by gas, other thermal plant, or imports. Weather in that hour is too weak
    to treat the gap as extra renewable output.
    """
    if any(_missing(v) for v in (demand_mw, wind_mw, solar_mw, wind_speed_kmh, shortwave_wm2)):
        return "hold"
    demand = float(demand_mw)
    if demand <= 0:
        return "hold"

    wind_share = max(float(wind_mw), 0.0) / demand
    solar_share = max(float(solar_mw), 0.0) / demand
    other_share = max(0.0, 1.0 - wind_share - solar_share)
    speed = float(wind_speed_kmh)
    radiation = float(shortwave_wm2)

    if other_share >= 0.60 and speed < 15 and radiation < 50:
        return "flexible"
    solar_room = radiation >= 100 and solar_share < 0.06
    wind_room = speed >= 20 and wind_share < 0.50
    if solar_room and wind_room:
        return "solar" if radiation >= 180 else "wind"
    if solar_room:
        return "solar"
    if wind_room:
        return "wind"
    return "hold"


def add_mode(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    out["mode"] = [
        recommend_mode(demand, wind, solar, speed, radiation)
        for demand, wind, solar, speed, radiation in zip(
            out["demand_mw"],
            out["wind_mw"],
            out["solar_mw"],
            out["wind_speed_kmh"],
            out["shortwave_wm2"],
        )
    ]
    return out
