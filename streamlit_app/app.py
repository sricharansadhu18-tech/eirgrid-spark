"""Charts for the all-island electricity tables.

Run scripts/run_pipeline.py first. The insight sentences are computed in that run.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
GOLD = ROOT / "data" / "gold"

st.set_page_config(page_title="Ireland electricity system", layout="wide")
st.title("Ireland's electricity system")
st.write(
    "I am looking at electricity demand and generation, not household consumption. "
    "EirGrid's system demand is the electricity production required to meet national consumption, "
    "including system losses."
)
st.caption("All-island quarter-hour data, rolled up to hours, days and weeks. Supported by EirGrid Group Data.")


@st.cache_data
def load_table(name: str) -> pd.DataFrame:
    frame = pd.read_csv(GOLD / name)
    for column in ("hour_utc", "hour_local", "local_date", "week_start"):
        if column in frame.columns:
            frame[column] = pd.to_datetime(frame[column])
    return frame


@st.cache_data
def load_json(name: str) -> dict:
    path = GOLD / name
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


if not (GOLD / "daily.csv").exists():
    st.error("I cannot find data/gold/daily.csv. Run python scripts/run_pipeline.py first.")
    st.stop()

daily = load_table("daily.csv")
hourly = load_table("hourly.csv")
weekly = load_table("weekly.csv")
insights = load_json("insights.json")
annual = load_table("annual_co2.csv") if (GOLD / "annual_co2.csv").exists() else pd.DataFrame()
fuel = load_table("annual_fuel_mix.csv") if (GOLD / "annual_fuel_mix.csv").exists() else pd.DataFrame()

start = daily["local_date"].min().date()
end = daily["local_date"].max().date()
with st.sidebar:
    st.header("Filter")
    grain = st.radio("Summary", ["Hourly", "Daily", "Weekly"], index=1)
    chosen = st.date_input("Dates", value=(start, end), min_value=start, max_value=end)
    st.caption("Supported by EirGrid Group Data")

if isinstance(chosen, tuple) and len(chosen) == 2:
    date_from, date_to = chosen
else:
    date_from = date_to = chosen

if grain == "Hourly":
    view = hourly[hourly["hour_local"].dt.date.between(date_from, date_to)].copy()
    x_col = "hour_utc"
    x_title = "Time (UTC)"
elif grain == "Daily":
    view = daily[daily["local_date"].dt.date.between(date_from, date_to)].copy()
    x_col = "local_date"
    x_title = "Date (Irish local)"
else:
    week_end = weekly["week_start"] + pd.Timedelta(days=6)
    view = weekly[(weekly["week_start"].dt.date <= date_to) & (week_end.dt.date >= date_from)].copy()
    x_col = "week_start"
    x_title = "Week starting Monday (Irish local)"

if view.empty:
    st.warning("Nothing in that date range.")
    st.stop()

demand_mwh = float(view["demand_mwh"].sum())
hours = float(view["intervals"].sum()) * 0.25
average_demand = demand_mwh / hours if hours else float("nan")
renewable_share = float(view["renewable_mwh"].sum()) / demand_mwh if demand_mwh else float("nan")
co2_hours = view[view["co2_avg_g_per_kwh"].notna()]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Average demand", f"{average_demand:,.0f} MW")
c2.metric("Peak demand", f"{view['demand_peak_mw'].max():,.0f} MW")
c3.metric("Renewable share", f"{renewable_share * 100:.1f}%")
if co2_hours.empty:
    c4.metric("CO2 intensity", "no reading")
else:
    c4.metric("CO2 intensity", f"{co2_hours['co2_avg_g_per_kwh'].mean():,.0f} g/kWh")

stack = [
    ("conventional_avg_mw", "Conventional", "#7a7a7a"),
    ("hydro_avg_mw", "Hydro", "#4c78a8"),
    ("solar_avg_mw", "Solar", "#e6b325"),
    ("wind_avg_mw", "Wind", "#2e7d32"),
]
mix = go.Figure()
for column, name, color in stack:
    mix.add_trace(
        go.Scatter(
            x=view[x_col],
            y=view[column],
            name=name,
            mode="lines",
            stackgroup="mix",
            line=dict(width=0),
            fillcolor=color,
        )
    )
mix.add_trace(
    go.Scatter(
        x=view[x_col],
        y=view["demand_avg_mw"],
        name="Demand",
        mode="lines",
        line=dict(color="#111111", width=1.5),
    )
)
mix.add_trace(
    go.Scatter(
        x=view[x_col],
        y=view["ic_net_avg_mw"],
        name="Interconnector net",
        mode="lines",
        line=dict(color="#008c96", width=1.2),
    )
)
mix.add_trace(
    go.Scatter(
        x=view[x_col],
        y=view["battery_avg_mw"],
        name="Batteries",
        mode="lines",
        line=dict(color="#8f1860", width=1.2),
    )
)
mix.update_layout(
    title="Generation mix",
    yaxis_title="MW",
    xaxis_title=x_title,
    legend_title="",
    hovermode="x unified",
)
st.plotly_chart(mix, width="stretch")
st.caption(
    "Conventional is the remainder of demand after wind, solar, hydro, batteries and the "
    "interconnector net flow. Positive interconnector MW is a net import. "
    "Positive battery MW is discharging. I do not split conventional into gas and coal."
)

co2_fig = make_subplots(specs=[[{"secondary_y": True}]])
if not co2_hours.empty:
    co2_fig.add_trace(
        go.Scatter(x=co2_hours[x_col], y=co2_hours["co2_avg_g_per_kwh"], name="CO2 intensity", line=dict(color="#d25e15")),
        secondary_y=False,
    )
    co2_fig.add_trace(
        go.Scatter(
            x=co2_hours[x_col],
            y=co2_hours["renewable_share"] * 100,
            name="Renewable share",
            line=dict(color="#2e7d32"),
        ),
        secondary_y=True,
    )
    co2_fig.update_yaxes(title_text="g/kWh", secondary_y=False)
    co2_fig.update_yaxes(title_text="Renewable share (%)", secondary_y=True)
    co2_fig.update_layout(title="CO2 intensity and renewable share", xaxis_title=x_title, hovermode="x unified")
    st.plotly_chart(co2_fig, width="stretch")
    st.caption(
        "15-minute CO2 is the Smart Grid Dashboard series, from the Solas33 mirror, "
        "joined on Irish local time. Hours with no reading are left off this chart."
    )
else:
    st.info("No CO2 readings in this date range. I do not fill the gap from the annual figures.")

if not hourly.empty:
    profile_hours = hourly[hourly["hour_local"].dt.date.between(date_from, date_to)].copy()
    if not profile_hours.empty:
        def _by_hour(part: pd.DataFrame) -> pd.Series:
            if part.empty:
                return pd.Series(dtype=float)
            grouped = part.groupby("local_hour")[["demand_mwh", "intervals"]].sum()
            return grouped["demand_mwh"] / (grouped["intervals"] * 0.25)

        weekday = _by_hour(profile_hours[profile_hours["is_weekend"] == 0])
        weekend = _by_hour(profile_hours[profile_hours["is_weekend"] == 1])
        profile = go.Figure()
        profile.add_trace(go.Scatter(x=weekday.index, y=weekday.values, name="Weekday", mode="lines"))
        profile.add_trace(go.Scatter(x=weekend.index, y=weekend.values, name="Weekend", mode="lines"))
        profile.update_layout(
            title="Demand by hour of day",
            xaxis_title="Hour (Irish local)",
            yaxis_title="MW",
            xaxis=dict(dtick=1),
        )
        st.plotly_chart(profile, width="stretch")

if not annual.empty:
    show = annual[annual["year"] >= 2010].sort_values("year")
    bar = go.Figure(
        go.Bar(x=show["year"], y=show["intensity_g_per_kwh"], marker_color="#d25e15", name="Ireland")
    )
    bar.update_layout(
        title="Ireland annual CO2 intensity",
        yaxis_title="g/kWh",
        xaxis_title="Year",
    )
    st.plotly_chart(bar, width="stretch")
    st.caption("SEAI figures, copied from the EirGrid summary workbook. One number per year, for Ireland.")

if not fuel.empty:
    keep = ["Coal", "Peat", "Oil", "Gas", "Wind", "Solar", "Hydro", "Net Imports", "Renewables"]
    subset = fuel[
        (fuel["region"] == "All Island") & (fuel["year"] >= 2022) & (fuel["fuel"].isin(keep))
    ].copy()
    if not subset.empty:
        table = subset.pivot(index="fuel", columns="year", values="share_of_demand") * 100
        table = table.reindex([name for name in keep if name in table.index]).round(1)
        st.subheader("Annual all-island fuel mix, percent of demand")
        st.dataframe(table, width="stretch")
        st.caption(
            "This is the yearly fuel mix from the summary workbook. "
            "It is not a split of the 15-minute conventional remainder."
        )

st.subheader("Findings")
for line in insights.get("lines", []):
    st.write(line)
if not insights.get("lines"):
    st.write("Run the pipeline to fill this section.")

st.caption("Supported by EirGrid Group Data.")
