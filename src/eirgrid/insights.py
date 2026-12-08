"""Plain-language findings from the gold tables.

Every number in the sentences is computed from the tables just built.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
GOLD = ROOT / "data" / "gold"


def _hours(frame: pd.DataFrame) -> float:
    return float(frame["intervals"].sum()) * 0.25


def _avg_mw(frame: pd.DataFrame, column: str = "demand_mwh") -> float:
    hours = _hours(frame)
    if hours == 0:
        return float("nan")
    return float(frame[column].sum()) / hours


def _has_values(frame: pd.DataFrame, column: str) -> bool:
    return column in frame.columns and bool(frame[column].notna().any())


def _share(frame: pd.DataFrame, column: str) -> float | None:
    if frame.empty or not _has_values(frame, column) or not _has_values(frame, "demand_mwh"):
        return None
    demand = float(frame.loc[frame[column].notna(), "demand_mwh"].sum())
    if demand == 0:
        return None
    return float(frame[column].sum()) / demand


def _pct(share: float) -> str:
    return f"{share * 100:.1f}%"


def _mw(value: float) -> str:
    return f"{value:,.0f} MW"


def _g(value: float) -> str:
    return f"{value:,.0f} g/kWh"


def _season(month: int) -> str:
    if month in (12, 1, 2):
        return "Winter"
    if month in (3, 4, 5):
        return "Spring"
    if month in (6, 7, 8):
        return "Summer"
    return "Autumn"


def _fuel(fuel: pd.DataFrame, year: int, name: str, region: str = "All Island") -> float | None:
    hit = fuel[(fuel["year"] == year) & (fuel["fuel"] == name) & (fuel["region"] == region)]
    if hit.empty:
        return None
    return float(hit["share_of_demand"].iloc[0])


def _co2_gap_sentence(hourly: pd.DataFrame) -> str | None:
    covered = hourly[hourly["co2_avg_g_per_kwh"].notna()].sort_values("hour_utc").reset_index(drop=True)
    if len(covered) < 2:
        return None
    covered["hour_utc"] = pd.to_datetime(covered["hour_utc"])
    gap_hours = covered["hour_utc"].diff().dt.total_seconds() / 3600
    if gap_hours.max() <= 48:
        return None
    later_index = int(gap_hours.idxmax())
    later = covered.loc[later_index, "hour_utc"]
    earlier = covered.loc[later_index - 1, "hour_utc"]
    days = float(gap_hours.loc[later_index]) / 24
    return (
        f"The longest hole inside that 15-minute CO2 record is about {days:.0f} days, "
        f"from {earlier:%Y-%m-%d %H:%M} UTC to {later:%Y-%m-%d %H:%M} UTC."
    )


def build_insights(
    facts: dict,
    daily: pd.DataFrame,
    hourly: pd.DataFrame,
    weekly: pd.DataFrame,
    annual_co2: pd.DataFrame,
    fuel: pd.DataFrame,
    fetch_note: dict | None,
) -> dict:
    daily = daily.copy()
    hourly = hourly.copy()
    weekly = weekly.copy()
    daily["local_date"] = pd.to_datetime(daily["local_date"])
    hourly["hour_utc"] = pd.to_datetime(hourly["hour_utc"])
    weekly["week_start"] = pd.to_datetime(weekly["week_start"])

    lines: list[str] = []
    start = facts.get("start_local") or str(daily["local_date"].min().date())
    end = facts.get("end_local") or str(daily["local_date"].max().date())
    lines.append(
        f"The quarter-hourly files give me {facts['rows']:,} all-island intervals "
        f"from {start} to {end} Irish local time. "
        f"{facts['complete_rows']:,} of those rows have a full generation mix."
    )

    peak_mw = facts.get("peak_demand_mw")
    peak_at = facts.get("peak_demand_local")
    lines.append(
        f"Average demand over that span is {_mw(_avg_mw(daily))}. "
        f"The highest 15-minute demand is {_mw(peak_mw)} at {peak_at} local time."
    )

    def _round_share(value: float | None) -> float | None:
        return None if value is None else round(value, 4)

    by_year = []
    for year, part in daily.groupby(daily["local_date"].dt.year):
        full_year = part[part["complete_intervals"] == part["intervals"]]
        by_year.append(
            {
                "year": int(year),
                "demand_avg_mw": round(_avg_mw(part), 1),
                "demand_mwh": round(float(part["demand_mwh"].sum()), 1),
                "renewable_share": _round_share(_share(part, "renewable_mwh")),
                "wind_share": _round_share(_share(part, "wind_mwh")),
                "solar_share": _round_share(_share(part, "solar_mwh")),
                "hydro_share": _round_share(_share(part, "hydro_mwh")),
                "conventional_share": _round_share(_share(full_year, "conventional_mwh")),
                "ic_net_share": _round_share(_share(full_year, "ic_net_mwh")),
                "intervals": int(part["intervals"].sum()),
                "complete_intervals": int(part["complete_intervals"].sum()),
            }
        )
    full_years = [row for row in by_year if row["year"] in (2022, 2023, 2024, 2025)]
    if len(full_years) >= 2:
        first, last = full_years[0], full_years[-1]
        change = (last["demand_avg_mw"] - first["demand_avg_mw"]) / first["demand_avg_mw"]
        lines.append(
            f"Average demand moved from {_mw(first['demand_avg_mw'])} in {first['year']} "
            f"to {_mw(last['demand_avg_mw'])} in {last['year']}, "
            f"a change of {change * 100:.1f}%. "
            f"2026 in this download only runs through {str(end)[:10]}, so I do not treat it as a full year."
        )

    weekday = daily[daily["is_weekend"] == 0]
    weekend = daily[daily["is_weekend"] == 1]
    if len(weekday) and len(weekend):
        wd = _avg_mw(weekday)
        we = _avg_mw(weekend)
        gap = (wd - we) / wd * 100
        if gap >= 0:
            comparison = f"{gap:.1f}% lower than weekdays"
        else:
            comparison = f"{-gap:.1f}% higher than weekdays"
        lines.append(
            f"Weekdays average {_mw(wd)} and weekends average {_mw(we)}, which is {comparison}."
        )

    daily["season"] = daily["local_date"].dt.month.map(_season)
    season_bits = []
    season_rows = []
    for name, part in daily.groupby("season"):
        season_rows.append({"season": name, "demand_avg_mw": round(_avg_mw(part), 1)})
        season_bits.append(f"{name} {_mw(_avg_mw(part))}")
    if season_bits:
        order = {"Winter": 0, "Spring": 1, "Summer": 2, "Autumn": 3}
        season_bits.sort(key=lambda text: order.get(text.split()[0], 9))
        lines.append("Average demand by season is " + ", ".join(season_bits) + ".")

    hour_rows = []
    for hour, part in hourly.groupby("local_hour"):
        hour_rows.append({"local_hour": int(hour), "demand_avg_mw": round(_avg_mw(part), 1)})
    if hour_rows:
        top = max(hour_rows, key=lambda row: row["demand_avg_mw"])
        low = min(hour_rows, key=lambda row: row["demand_avg_mw"])
        lines.append(
            f"Across the day, demand is highest around {top['local_hour']:02d}:00 local "
            f"({_mw(top['demand_avg_mw'])}) and lowest around {low['local_hour']:02d}:00 "
            f"({_mw(low['demand_avg_mw'])})."
        )

    full_mix = daily[daily["complete_intervals"] == daily["intervals"]]
    wind = _share(daily, "wind_mwh")
    solar = _share(daily, "solar_mwh")
    hydro = _share(daily, "hydro_mwh")
    renewable = _share(daily, "renewable_mwh")
    conventional = _share(full_mix, "conventional_mwh")
    ic_net = _share(full_mix, "ic_net_mwh")
    battery = _share(full_mix, "battery_mwh")
    lines.append(
        f"Over the whole period, wind supplied {_pct(wind)} of demand, "
        f"solar {_pct(solar)} and hydro {_pct(hydro)}. "
        f"Wind, solar and hydro together were {_pct(renewable)} of demand. "
        f"I leave imports out of that renewable share, because I cannot see what was generated in Britain."
    )
    if conventional is not None and ic_net is not None and battery is not None:
        lines.append(
            f"On intervals with a full mix, the conventional remainder was {_pct(conventional)} of demand, "
            f"net interconnector flow was {_pct(ic_net)} (positive means imports), "
            f"and batteries were {_pct(battery)}."
        )
    ewic_gap = [row for row in by_year if row["year"] == 2022 and row["complete_intervals"] == 0]
    if ewic_gap:
        lines.append(
            "EWIC is blank for every interval in 2022 in the quarter-hourly workbook, "
            "so I do not calculate conventional generation or the interconnector share for that year. "
            "I do not fill EWIC with zero. Demand, wind, solar and hydro for 2022 stay in the tables."
        )

    gap = facts.get("balance_gap_mw")
    if gap is not None:
        direction = "above" if gap >= 0 else "below"
        lines.append(
            f"All-island generation plus net interconnector imports sits about {abs(gap):,.0f} MW "
            f"{direction} demand on average. Conventional generation is the demand remainder, "
            f"so it absorbs that gap. The lowest remainder on a complete interval was "
            f"{_mw(facts['conventional_min_mw'])}."
        )

    gas_2024 = _fuel(fuel, 2024, "Gas")
    coal_2024 = _fuel(fuel, 2024, "Coal")
    gas_2025 = _fuel(fuel, 2025, "Gas")
    coal_2025 = _fuel(fuel, 2025, "Coal")
    if gas_2024 is not None and coal_2024 is not None:
        extra = ""
        if gas_2025 is not None and coal_2025 is not None:
            extra = f" In 2025 gas was {_pct(gas_2025)} and coal was {_pct(coal_2025)}."
        lines.append(
            "The 15-minute conventional column is mostly gas, but I do not split it into gas and coal. "
            f"The annual all-island fuel mix in the summary workbook puts gas at {_pct(gas_2024)} of demand "
            f"in 2024 and coal at {_pct(coal_2024)}.{extra} "
            "That yearly mix is a different table. I do not apply it to individual quarter hours."
        )

    battery_avg = facts.get("battery_avg_when_reported_mw")
    greenlink_avg = facts.get("greenlink_avg_when_reported_mw")
    if battery_avg is not None and greenlink_avg is not None:
        lines.append(
            f"Battery power is in the workbook from 2024. While it is reported, the average is "
            f"{battery_avg:,.1f} MW (positive means discharging). "
            f"Greenlink is in the workbook from 2025. While it is reported, the average flow is "
            f"{greenlink_avg:,.1f} MW. "
            "Before the first measured value I use zero in the balance and leave the measured column empty."
        )

    if facts.get("snsp_avg_pct") is not None:
        lines.append(
            f"Average SNSP is {facts['snsp_avg_pct']:.1f}%. "
            "The workbook stores SNSP as a fraction, and I multiply by 100."
        )

    full_days = daily[daily["intervals"] >= 92]
    if len(full_days):
        windy = full_days.loc[full_days["wind_avg_mw"].idxmax()]
        calm = full_days.loc[full_days["wind_avg_mw"].idxmin()]
        lines.append(
            f"The windiest full day by average wind output is {windy['local_date'].date()} "
            f"at {_mw(float(windy['wind_avg_mw']))}. "
            f"The calmest is {calm['local_date'].date()} at {_mw(float(calm['wind_avg_mw']))}."
        )
    full_weeks = weekly[weekly["days"] >= 6]
    if len(full_weeks):
        windy_w = full_weeks.loc[full_weeks["wind_avg_mw"].idxmax()]
        calm_w = full_weeks.loc[full_weeks["wind_avg_mw"].idxmin()]
        lines.append(
            f"The windiest week starts {pd.Timestamp(windy_w['week_start']).date()} "
            f"at {_mw(float(windy_w['wind_avg_mw']))}. "
            f"The calmest week starts {pd.Timestamp(calm_w['week_start']).date()} "
            f"at {_mw(float(calm_w['wind_avg_mw']))}."
        )

    covered = hourly[hourly["co2_avg_g_per_kwh"].notna()]
    if len(covered):
        low = covered[covered["renewable_share"] < 0.2]
        high = covered[covered["renewable_share"] >= 0.6]
        corr = covered["renewable_share"].corr(covered["co2_avg_g_per_kwh"])
        lines.append(
            f"15-minute CO2 intensity is available for {facts['co2_rows']:,} intervals, "
            f"from {facts.get('co2_start_local')} to {facts.get('co2_end_local')} local time. "
            f"On hours with a reading, intensity averages {_g(covered['co2_avg_g_per_kwh'].mean())}. "
            f"The correlation between hourly renewable share and CO2 intensity is {corr:.2f}."
        )
        if len(low) and len(high):
            lines.append(
                f"Hours with renewable share under 20% average {_g(low['co2_avg_g_per_kwh'].mean())} "
                f"({len(low):,} hours). "
                f"Hours at 60% or more average {_g(high['co2_avg_g_per_kwh'].mean())} "
                f"({len(high):,} hours)."
            )
        gap_line = _co2_gap_sentence(hourly)
        if gap_line:
            lines.append(gap_line)
        lines.append(
            "Those 15-minute CO2 values come from the Solas33 mirror of the Smart Grid Dashboard, "
            "joined on Irish local time. They are not in the quarter-hourly workbooks. "
            "Tonnes are intensity times all-island demand for that quarter hour. "
            "I leave the intensity blank where the mirror has no row."
        )
    else:
        lines.append(
            "I do not have a 15-minute CO2 series for this extract, so the hourly and daily CO2 columns are empty. "
            "I do not invent them from the annual figures."
        )

    if fetch_note:
        chart = fetch_note.get("chart_api") or {}
        service = fetch_note.get("dashboard_service") or {}
        if chart:
            row_count = chart.get("row_count")
            row_text = "no parsed rows" if row_count is None else f"{row_count} rows"
            lines.append(
                f"When I asked the dashboard chart API for CO2 on {chart.get('day')}, "
                f"it returned {row_text} (HTTP {chart.get('status')}). "
                f"DashboardService returned HTTP {service.get('status')}."
            )

    ireland = annual_co2[annual_co2["region"] == "Ireland"].sort_values("year")
    recent = ireland[ireland["year"].between(2022, 2025)]
    if len(recent):
        bits = [
            f"{int(row.year)} {row.intensity_g_per_kwh:.0f} g/kWh"
            for row in recent.itertuples(index=False)
        ]
        lines.append(
            "SEAI's annual CO2 intensity for electricity generation in Ireland, "
            "from the EirGrid summary workbook, is " + ", ".join(bits) + ". "
            "That is one number per year for Ireland, not the all-island 15-minute series."
        )

    solar_neg = facts.get("solar_negative_rows", 0)
    mirror_solar = None
    solar_path = ROOT / "data" / "bronze" / "co2_15min.solar.json"
    if solar_path.exists():
        mirror_solar = json.loads(solar_path.read_text(encoding="utf-8"))
    solar_line = (
        f"The quarter-hourly workbooks contain {solar_neg:,} negative all-island solar readings. "
        "I still floor solar on the 15-minute row, before the hourly average."
    )
    if mirror_solar and mirror_solar.get("all_island_solar_min_mw") is not None:
        solar_line += (
            f" On the dashboard mirror, all-island solar ranges from "
            f"{mirror_solar['all_island_solar_min_mw']:,.1f} MW to "
            f"{mirror_solar['all_island_solar_max_mw']:,.1f} MW."
        )
    lines.append(solar_line)

    numbers = {
        "by_year": by_year,
        "by_season": season_rows,
        "by_hour": hour_rows,
        "shares": {
            "wind": wind,
            "solar": solar,
            "hydro": hydro,
            "battery": battery,
            "ic_net": ic_net,
            "conventional": conventional,
            "renewable": renewable,
        },
        "facts": facts,
        "fuel_all_island_2024": {
            "gas": gas_2024,
            "coal": coal_2024,
        },
        "fuel_all_island_2025": {
            "gas": gas_2025,
            "coal": coal_2025,
        },
    }
    return {"lines": lines, "numbers": numbers}


def write_insights(payload: dict, dest: Path | None = None) -> Path:
    dest = dest or (GOLD / "insights.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {dest}")
    for line in payload["lines"]:
        print(line)
        print()
    return dest
