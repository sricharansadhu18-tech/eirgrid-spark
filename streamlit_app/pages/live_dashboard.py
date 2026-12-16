"""One day from the Smart Grid Dashboard.

Actuals are measured. Forecasts are EirGrid's forecasts, not outturns.
A slot the dashboard left blank stays blank.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from eirgrid.live import (
    CHART_SERIES,
    CO2_CHART,
    EMISSIONS_CHART,
    INTER_SERIES,
    MW_CHART,
    load_latest,
    series_with_values,
)
from eirgrid.paths import LANDING
from eirgrid.poll import format_poll_stamp, poll

st.set_page_config(page_title="Live dashboard", layout="wide")
st.title("Live dashboard")
st.caption(
    "15-minute readings from the EirGrid Smart Grid Dashboard for one day. "
    "A blank stays blank. A forecast is not an outturn."
)

LABELS = {key: (label, kind, unit) for key, label, kind, unit in (*CHART_SERIES, *INTER_SERIES)}
COLOURS = {
    "SYSTEM_DEMAND": "#222222",
    "WIND_ACTUAL": "#2c7fb8",
    "WIND_FCAST": "#7fcdbb",
    "SOLAR_ACTUAL": "#fe9929",
    "SOLAR_FCAST": "#fec44f",
    "CO2_INTENSITY": "#e34a33",
    "CO2_EMISSIONS": "#e34a33",
    "INTER_EWIC": "#6a3d9a",
    "INTER_GRNLK": "#33a02c",
    "INTER_MOYLE": "#1f78b4",
    "INTER_NET": "#222222",
}


def _legend(key: str) -> str:
    label, kind, _unit = LABELS[key]
    return f"{label} ({kind})"


def _add_lines(figure: go.Figure, frame, keys: tuple[str, ...]) -> None:
    for key in series_with_values(frame, keys):
        _label, kind, _unit = LABELS[key]
        figure.add_trace(
            go.Scatter(
                x=frame["time"],
                y=frame[key],
                name=_legend(key),
                mode="lines",
                connectgaps=False,
                line={
                    "color": COLOURS.get(key, "#444444"),
                    "width": 1.6,
                    "dash": "dash" if kind == "forecast" else "solid",
                },
            )
        )


def _chart(frame, keys: tuple[str, ...], y_title: str) -> go.Figure | None:
    if not series_with_values(frame, keys):
        return None
    figure = go.Figure()
    _add_lines(figure, frame, keys)
    figure.update_layout(
        height=420,
        yaxis_title=y_title,
        legend={"orientation": "h"},
        margin={"l": 40, "r": 40, "t": 30, "b": 40},
    )
    return figure


today = date.today()
if st.button("Poll the dashboard") or "live_attempted" not in st.session_state:
    st.session_state["live_attempted"] = True
    try:
        with st.spinner("Polling the dashboard"):
            poll(today)
        st.session_state.pop("live_error", None)
    except Exception as error:  # noqa: BLE001
        st.session_state["live_error"] = str(error)

if st.session_state.get("live_error"):
    st.error(f"The dashboard poll failed: {st.session_state['live_error']}")

snapshot = load_latest(LANDING)
if snapshot is None:
    st.info("No poll has been saved yet. Use Poll the dashboard to fetch one day.")
    st.stop()

status = snapshot["status"]
chart = snapshot["chart"]
links = snapshot["interconnectors"]
st.write(
    f"Latest poll {format_poll_stamp(str(status.get('polled_at_utc', '')))} "
    f"for {status.get('day', '')}, region {status.get('region', '')}. "
    f"{status.get('rows', 0)} chart rows."
)
empty = [key for key in (status.get("empty_fields") or []) if key in LABELS]
if empty:
    names = ", ".join(_legend(key) for key in empty)
    st.write(f"These fields came back with no values, so they are not drawn as zero: {names}.")

figure = _chart(chart, MW_CHART, "MW")
if figure is None:
    st.warning("This poll has no wind, solar or demand values.")
else:
    st.plotly_chart(figure, width="stretch")

co2 = _chart(chart, CO2_CHART, "g/kWh")
if co2 is not None:
    st.plotly_chart(co2, width="stretch")

emissions = _chart(chart, EMISSIONS_CHART, "t/h")
if emissions is not None:
    st.plotly_chart(emissions, width="stretch")

if snapshot.get("inter_error"):
    st.write(f"The interconnector request failed: {snapshot['inter_error']}")
else:
    inter = _chart(links, tuple(key for key, *_rest in INTER_SERIES), "MW")
    if inter is not None:
        st.plotly_chart(inter, width="stretch")

st.caption(
    "Wind and solar actuals, demand, CO2 intensity and CO2 emissions are the dashboard's published numbers. "
    "Wind and solar forecasts are the dashboard's forecasts. "
    "CO2 emissions are the published tonnes-per-hour rate, not a quarter-hour total I calculated. "
    "The interconnector net is the dashboard's figure. Positive is an import. "
    "Solar can be negative on this feed. I leave that reading as it arrived, and I leave later hours blank "
    "when the dashboard has not published them. "
    "Each poll writes a new file and leaves the previous file untouched. "
    "Supported by EirGrid Group Data."
)
