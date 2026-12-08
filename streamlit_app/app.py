"""Hourly Ireland grid charts for November 2026."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
HOURLY_CSV = ROOT / "data" / "processed" / "hourly_grid.csv"
METRICS_JSON = ROOT / "data" / "processed" / "model_metrics.json"

st.set_page_config(page_title="Ireland grid, November 2026", layout="wide")
st.title("Ireland electricity, November 2026")
st.caption("Republic of Ireland demand, wind and solar. CO2 intensity is the all-island figure.")


@st.cache_data
def load_hourly() -> pd.DataFrame:
    frame = pd.read_csv(HOURLY_CSV, parse_dates=["hour"])
    return frame


if not HOURLY_CSV.exists():
    st.error("Missing data/processed/hourly_grid.csv. Run python scripts/run_pipeline.py first.")
    st.stop()

hourly = load_hourly()
metrics = json.loads(METRICS_JSON.read_text(encoding="utf-8")) if METRICS_JSON.exists() else {}

start = hourly["hour"].min().date()
end = hourly["hour"].max().date()
with st.sidebar:
    st.header("Filter")
    chosen = st.date_input("Dates", value=(start, end), min_value=start, max_value=end)
    modes = st.multiselect("Source call", ["wind", "solar", "flexible", "hold"], default=["wind", "solar", "flexible", "hold"])

if isinstance(chosen, tuple) and len(chosen) == 2:
    date_from, date_to = chosen
else:
    date_from = date_to = chosen

view = hourly[hourly["hour"].dt.date.between(date_from, date_to)].copy()
view = view[view["mode"].isin(modes)]

if view.empty:
    st.warning("Nothing in that filter.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Demand", f"{view['demand_mw'].mean():,.0f} MW")
c2.metric("Wind", f"{view['wind_mw'].mean():,.0f} MW")
c3.metric("Solar", f"{view['solar_mw'].mean():,.0f} MW")
co2_mean = view["co2_g_per_kwh"].mean()
c4.metric("CO2 intensity", "n/a" if pd.isna(co2_mean) else f"{co2_mean:,.0f} g/kWh")

long = view.melt(
    id_vars="hour",
    value_vars=["demand_mw", "wind_mw", "solar_mw"],
    var_name="series",
    value_name="mw",
)
long["series"] = long["series"].map(
    {"demand_mw": "Demand", "wind_mw": "Wind", "solar_mw": "Solar"}
)
st.plotly_chart(
    px.line(long, x="hour", y="mw", color="series", labels={"hour": "", "mw": "MW"}),
    width="stretch",
)

co2 = view.dropna(subset=["co2_g_per_kwh"]).rename(
    columns={"co2_g_per_kwh": "Actual", "co2_pred": "Forecast"}
)
if not co2.empty:
    st.plotly_chart(
        px.line(co2, x="hour", y=["Actual", "Forecast"], labels={"hour": "", "value": "g/kWh", "variable": ""}),
        width="stretch",
    )

counts = view["mode"].value_counts().rename_axis("mode").reset_index(name="hours")
left, right = st.columns([1, 2])
with left:
    st.plotly_chart(px.bar(counts, x="mode", y="hours", labels={"mode": "", "hours": "Hours"}), width="stretch")
with right:
    st.dataframe(
        view.loc[view["mode"] != "hold", ["hour", "mode", "mode_pred", "demand_mw", "wind_mw", "solar_mw", "co2_g_per_kwh"]]
        .sort_values("hour"),
        width="stretch",
        hide_index=True,
    )

if metrics:
    st.caption(
        f"CO2 test MAE {metrics['co2']['mae_g_per_kwh']} g/kWh "
        f"({metrics['co2']['test_from']} to {metrics['co2']['test_to']}). "
        f"Source-call accuracy on the later hours: {metrics['mode']['accuracy']}."
    )
