"""All-island demand, generation and CO2.

Measured series are EirGrid's published numbers. Conventional generation and
the interconnector net are calculated. The CO2 model, when it is shown, is a
prediction. Wind and solar forecasts are not on this page.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from eirgrid.insights import filter_summary
GOLD = ROOT / "data" / "gold"

st.set_page_config(page_title="Ireland electricity system", layout="wide")
st.title("Ireland's electricity system")
st.caption(
    "All-island system demand is the electricity production required to meet national consumption, including losses. "
    "Supported by EirGrid Group Data."
)


@st.cache_data
def load_table(name: str) -> pd.DataFrame:
    frame = pd.read_csv(GOLD / name, parse_dates=["period"])
    return frame


if not (GOLD / "hourly.csv").exists():
    st.error("The summary tables are not built yet. Run python scripts/run_pipeline.py first.")
    st.stop()

hourly = load_table("hourly.csv")
daily = load_table("daily.csv")
weekly = load_table("weekly.csv")
metrics = {}
metrics_path = GOLD / "model_metrics.json"
if metrics_path.exists():
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))

with st.sidebar:
    st.header("Filter")
    grain = st.radio("Summary", ["Hourly", "Daily", "Weekly"], index=1)
    tables = {"Hourly": hourly, "Daily": daily, "Weekly": weekly}
    chosen = tables[grain]
    start = chosen["period"].min().date()
    end = chosen["period"].max().date()
    picked = st.date_input("Dates", value=(start, end), min_value=start, max_value=end)

if isinstance(picked, tuple) and len(picked) == 2:
    date_from, date_to = picked
else:
    date_from = date_to = picked

view = chosen[chosen["period"].dt.date.between(date_from, date_to)].copy()
if view.empty:
    st.warning("Nothing in that date range.")
    st.stop()

st.subheader("What this filter shows")
for line in filter_summary(view):
    st.write(line)

stack = [
    ("wind_avg_mw", "Wind (measured)", "#2c7fb8"),
    ("solar_avg_mw", "Solar (derived)", "#fec44f"),
    ("hydro_avg_mw", "Hydro (measured)", "#7fcdbb"),
    ("conventional_avg_mw", "Conventional (derived)", "#bdbdbd"),
]
figure = go.Figure()
for column, label, colour in stack:
    figure.add_trace(
        go.Scatter(
            x=view["period"],
            y=view[column],
            name=label,
            mode="lines",
            stackgroup="mix",
            line={"width": 0.4, "color": colour},
        )
    )
figure.add_trace(
    go.Scatter(
        x=view["period"],
        y=view["demand_avg_mw"],
        name="Demand (measured)",
        mode="lines",
        line={"color": "#222222", "width": 1.5},
    )
)
figure.add_trace(
    go.Scatter(
        x=view["period"],
        y=view["interconnector_avg_mw"],
        name="Interconnector net (derived)",
        mode="lines",
        line={"color": "#6a3d9a", "width": 1.2},
    )
)
figure.update_layout(
    height=460,
    yaxis_title="MW",
    legend={"orientation": "h"},
    margin={"l": 40, "r": 40, "t": 30, "b": 40},
)
st.plotly_chart(figure, width="stretch")

co2 = go.Figure()
co2.add_trace(
    go.Scatter(
        x=view["period"],
        y=view["co2_avg_g_per_kwh"],
        name="CO2 intensity (measured)",
        mode="lines",
        line={"color": "#e34a33"},
    )
)
co2.update_layout(
    height=320,
    yaxis_title="g/kWh",
    legend={"orientation": "h"},
    margin={"l": 40, "r": 40, "t": 30, "b": 40},
)
st.plotly_chart(co2, width="stretch")

if metrics.get("note"):
    st.subheader("CO2 model (predicted)")
    st.write(metrics["note"])
    st.caption(
        "The prediction is not a measurement. Blank hours were left blank. "
        "The previous-hour baseline repeats the last measured intensity."
    )

st.caption(
    "Conventional generation is the remainder after wind, corrected solar, hydro, batteries and the interconnector net. "
    "It is mostly gas, but this file does not meter gas and coal separately. "
    "A blank stays blank. Solar plotted here is the derived series, with negative meter readings set to 0. "
    "CO2 intensity is the EirGrid dashboard series, kept only where the archive has a value "
    "(Solas33 Data Hub, original publisher EirGrid Group). "
    "The fossil split in the notes is ENTSO-E via energy-charts.info (Fraunhofer ISE) and is not drawn on these charts. "
    "Supported by EirGrid Group Data."
)
