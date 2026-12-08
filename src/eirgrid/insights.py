"""Numbers for the questions I want the tables to answer.

Every figure here is computed from the gold CSVs. Shares use only the
slots where the inputs were present.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from eirgrid.paths import GOLD


def _pct(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    return f"{100 * float(value):.1f}%"


def _mw(value: float | None) -> str:
    if value is None or pd.isna(value):
        return "n/a"
    return f"{float(value):,.0f} MW"


def _num(frame: pd.DataFrame, column: str) -> pd.Series:
    if column not in frame.columns:
        return pd.Series(dtype="float64")
    return pd.to_numeric(frame[column], errors="coerce")


def build_insights(gold_dir: Path = GOLD, fossil: dict | None = None) -> dict:
    season = pd.read_csv(gold_dir / "profile_season.csv")
    hourly_profile = pd.read_csv(gold_dir / "profile_hour.csv")
    yearly = pd.read_csv(gold_dir / "yearly.csv")
    weekly = pd.read_csv(gold_dir / "weekly.csv")
    daily = pd.read_csv(gold_dir / "daily.csv")
    solar = pd.read_csv(gold_dir / "profile_solar.csv")
    week_part = pd.read_csv(gold_dir / "profile_week.csv")

    questions = [
        _wind_by_season(season),
        _conventional_when(hourly_profile, daily),
        _demand_growth(yearly),
        _co2_weeks(weekly),
        _imports_on_calm_days(daily),
        _solar_summer(solar),
        _renewable_by_year(yearly),
        _weekday(week_part),
    ]
    if fossil:
        questions.append(_fossil(fossil))
    payload = {"questions": questions}
    path = gold_dir / "insights.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return payload


def _wind_by_season(season: pd.DataFrame) -> dict:
    lines = []
    for _, row in season.sort_values("season").iterrows():
        lines.append(
            f"{row['season']}: wind was {_pct(row['wind_share'])} of demand "
            f"on {int(row['n_renewable']):,} valid slots"
        )
    return {
        "question": "How much of demand did wind cover in each season?",
        "answer": "; ".join(lines) + ".",
        "kind": "derived from measured wind and demand",
    }


def _conventional_when(profile: pd.DataFrame, daily: pd.DataFrame) -> dict:
    valid = profile.dropna(subset=["conventional_share_avg"])
    if valid.empty:
        text = "Conventional share is blank. The mix is not complete in this extract."
    else:
        peak = valid.loc[valid["conventional_share_avg"].idxmax()]
        text = (
            f"The highest average conventional share is at local hour {int(peak['hour_local']):02d}:00, "
            f"{_pct(peak['conventional_share_avg'])}, from {int(peak['n_conventional_share']):,} slots. "
        )
        mix = daily[pd.to_numeric(daily["n_mix_complete"], errors="coerce") >= 80].copy()
        if len(mix) >= 20:
            mix["wind_share"] = _num(mix, "wind_share")
            low = mix["wind_share"].quantile(0.2)
            high = mix["wind_share"].quantile(0.8)
            calm = mix[mix["wind_share"] <= low]["conventional_share"].mean()
            windy = mix[mix["wind_share"] >= high]["conventional_share"].mean()
            text += (
                f"On the calmest fifth of days with a complete mix, conventional covered {_pct(calm)} of demand. "
                f"On the windiest fifth it covered {_pct(windy)}."
            )
    return {
        "question": "When does the conventional remainder carry more of demand?",
        "answer": text,
        "kind": "derived",
    }


def _demand_growth(yearly: pd.DataFrame) -> dict:
    yearly = yearly.copy()
    yearly["year"] = yearly["year"].astype(int)
    yearly = yearly.sort_values("year")
    bits = []
    for _, row in yearly.iterrows():
        bits.append(
            f"{int(row['year'])}: average {_mw(row['demand_avg_mw'])}, "
            f"peak {_mw(row['demand_peak_mw'])} "
            f"({int(row['n_demand']):,} demand readings)"
        )
    first = yearly.iloc[0]
    full_years = yearly[yearly["n_intervals"] >= 35000]
    peak_row = full_years.loc[full_years["demand_peak_mw"].idxmax()]
    change = 100 * (peak_row["demand_peak_mw"] / first["demand_peak_mw"] - 1)
    partial = yearly[yearly["n_intervals"] < 35000]
    bits.append(
        f"The highest peak in a full year is {_mw(peak_row['demand_peak_mw'])} in {int(peak_row['year'])}, "
        f"{change:+.1f}% versus {int(first['year'])}."
    )
    if not partial.empty:
        row = partial.iloc[-1]
        bits.append(
            f"{int(row['year'])} is only part of the year in this file "
            f"(peak so far {_mw(row['demand_peak_mw'])})."
        )
    return {
        "question": "How has demand changed since 2022?",
        "answer": " ".join(bits),
        "kind": "measured demand",
    }


def _co2_weeks(weekly: pd.DataFrame) -> dict:
    frame = weekly.copy()
    frame["co2_readings"] = _num(frame, "co2_readings")
    frame["n_intervals"] = _num(frame, "n_intervals")
    frame["co2_avg_g_per_kwh"] = _num(frame, "co2_avg_g_per_kwh")
    covered = frame[(frame["co2_readings"] >= 0.8 * frame["n_intervals"]) & frame["co2_avg_g_per_kwh"].notna()]
    if covered.empty:
        text = "No week has CO2 on at least 80% of its slots, so I am not naming a cleanest or dirtiest week."
    else:
        clean = covered.loc[covered["co2_avg_g_per_kwh"].idxmin()]
        dirty = covered.loc[covered["co2_avg_g_per_kwh"].idxmax()]
        text = (
            f"Cleanest week starting {clean['period']}: average {clean['co2_avg_g_per_kwh']:.0f} g/kWh "
            f"({int(clean['co2_readings'])} readings). "
            f"Dirtiest week starting {dirty['period']}: average {dirty['co2_avg_g_per_kwh']:.0f} g/kWh "
            f"({int(dirty['co2_readings'])} readings). "
            "Weeks with thinner CO2 coverage are left out."
        )
    return {
        "question": "Which week was the cleanest, and which was the dirtiest?",
        "answer": text,
        "kind": "measured CO2 intensity",
    }


def _imports_on_calm_days(daily: pd.DataFrame) -> dict:
    mix = daily[pd.to_numeric(daily["n_mix_complete"], errors="coerce") >= 80].copy()
    if len(mix) < 20:
        text = (
            "The full interconnector net is only filled when Moyle, EWIC and Greenlink "
            "are all present. There are not enough complete days here to compare calm and windy days."
        )
    else:
        mix["wind_share"] = _num(mix, "wind_share")
        low = mix["wind_share"].quantile(0.2)
        high = mix["wind_share"].quantile(0.8)
        calm = mix[mix["wind_share"] <= low]
        windy = mix[mix["wind_share"] >= high]
        text = (
            f"On {len(calm)} calm days the average interconnector flow was {_mw(calm['interconnector_avg_mw'].mean())} "
            f"(positive means net import), {_pct(calm['interconnector_share'].mean())} of demand. "
            f"On {len(windy)} windy days it was {_mw(windy['interconnector_avg_mw'].mean())}, "
            f"{_pct(windy['interconnector_share'].mean())} of demand. "
            "Days missing any link are excluded, not treated as zero flow."
        )
    return {
        "question": "What do the interconnectors do on calm days?",
        "answer": text,
        "kind": "derived from measured flows",
    }


def _as_bool(series: pd.Series) -> pd.Series:
    return series.astype(str).str.lower().isin(["true", "1", "yes"])


def _solar_summer(solar: pd.DataFrame) -> dict:
    solar = solar.copy()
    solar["is_summer"] = _as_bool(solar["is_summer"])
    solar["is_daytime"] = _as_bool(solar["is_daytime"])

    def cell(is_summer: bool, is_daytime: bool) -> pd.Series:
        match = solar[(solar["is_summer"] == is_summer) & (solar["is_daytime"] == is_daytime)]
        if match.empty:
            return pd.Series(dtype="float64")
        return match.iloc[0]

    summer_day = cell(True, True)
    summer_night = cell(True, False)
    other_day = cell(False, True)
    if summer_day.empty:
        text = "No summer daytime solar slots in this extract."
    else:
        text = (
            f"Summer, local hours 10:00 to 16:00: solar was {_pct(summer_day['solar_share'])} of demand "
            f"({int(summer_day['n_solar']):,} slots). "
            f"Summer outside those hours: {_pct(summer_night.get('solar_share'))}. "
            f"Other seasons, same daytime hours: {_pct(other_day.get('solar_share')) if not other_day.empty else 'n/a'}. "
            "This uses the corrected solar column, so a negative meter reading counts as zero generation. Blanks are excluded."
        )
    return {
        "question": "How much demand does solar cover on a summer afternoon?",
        "answer": text,
        "kind": "derived from measured solar",
    }


def _renewable_by_year(yearly: pd.DataFrame) -> dict:
    bits = []
    for _, row in yearly.sort_values("year").iterrows():
        bits.append(
            f"{int(row['year'])}: {_pct(row['renewable_share'])} "
            f"({int(row['n_renewable']):,} slots with wind, solar and hydro)"
        )
    return {
        "question": "What share of demand came from wind, solar and hydro each year?",
        "answer": "; ".join(bits) + ". Batteries and imports are not in this share.",
        "kind": "derived",
    }


def _weekday(frame: pd.DataFrame) -> dict:
    bits = []
    for _, row in frame.iterrows():
        label = "weekend" if str(row["is_weekend"]).lower() in {"true", "1", "yes"} else "weekday"
        bits.append(f"{label} average demand {_mw(row['demand_avg_mw'])}, wind share {_pct(row['wind_share'])}")
    return {
        "question": "Does weekend demand look different from weekday demand?",
        "answer": "; ".join(bits) + ".",
        "kind": "measured demand, derived wind share",
    }


def _fossil(fossil: dict) -> dict:
    shares = fossil.get("share_of_fossil") or {}
    gas = shares.get("gas")
    text = (
        f"In the ENTSO-E 30-minute series for Ireland, gas was {_pct(gas)} of fossil generation "
        f"(coal {_pct(shares.get('coal'))}, peat {_pct(shares.get('peat'))}, oil {_pct(shares.get('oil'))}). "
        f"That uses {fossil.get('rows_with_all_fuels')} slots where all four fuels were present, "
        f"and drops {fossil.get('rows_dropped_as_incomplete')} incomplete slots. "
        "This is the Republic, not the all-island total, and I do not turn it into a CO2 intensity."
    )
    return {
        "question": "Is the thermal plant mostly gas?",
        "answer": text,
        "kind": "derived share of measured ENTSO-E fuels",
    }


def filter_summary(frame: pd.DataFrame) -> list[str]:
    """Short lines for the dashboard, from whatever grain is on screen."""
    if frame.empty:
        return ["Nothing in this filter."]
    demand = _num(frame, "demand_mwh").sum(min_count=1)
    wind = _num(frame, "wind_mwh").sum(min_count=1)
    lines = []
    if pd.notna(demand) and demand:
        lines.append(f"Demand energy in this filter: {demand:,.0f} MWh (measured).")
        wind_base = _num(frame, "demand_mwh_for_wind").sum(min_count=1)
        if pd.notna(wind) and pd.notna(wind_base) and wind_base:
            lines.append(f"Wind share on slots with wind: {_pct(wind / wind_base)} (derived).")
        renewable = _num(frame, "renewable_mwh").sum(min_count=1)
        base = _num(frame, "demand_mwh_for_renewable").sum(min_count=1)
        if pd.notna(renewable) and pd.notna(base) and base:
            lines.append(
                f"Wind, solar and hydro together: {_pct(renewable / base)} of demand on slots where all three were present (derived)."
            )
    mix_demand = _num(frame, "demand_mwh_when_mix_complete").sum(min_count=1)
    conventional = _num(frame, "conventional_mwh").sum(min_count=1)
    if pd.notna(mix_demand) and mix_demand and pd.notna(conventional):
        lines.append(f"Conventional remainder, where the mix is complete: {_pct(conventional / mix_demand)} (derived).")
    else:
        lines.append("Conventional remainder is blank in this filter because the mix is not complete.")
    co2 = _num(frame, "co2_avg_g_per_kwh")
    readings = _num(frame, "co2_readings").sum(min_count=1)
    if co2.notna().any() and pd.notna(readings) and readings > 0:
        weights = _num(frame, "co2_readings")
        average = float((co2 * weights).sum() / weights.sum())
        lines.append(f"Average CO2 intensity: {average:.0f} g/kWh across {int(readings):,} readings (measured).")
    else:
        lines.append("No CO2 intensity readings in this filter.")
    return lines
