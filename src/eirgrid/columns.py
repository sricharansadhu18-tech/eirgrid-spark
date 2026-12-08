"""Column names and the dates each series actually starts in the workbooks.

I read the workbooks on 8 December 2026 and noted where a column is blank
because EirGrid had not started publishing it, rather than because a single
interval was missing.
"""

# EWIC has run for years, but this workbook leaves it blank for all of 2022.
EWIC_FROM = "2023-01-01 00:00:00"
# All-island batteries are empty until this interval, then the column is filled.
BATTERY_FROM = "2024-06-24 15:00:00"
# Greenlink is empty until this interval, then it is filled.
GREENLINK_FROM = "2025-01-29 00:00:00"

REQUIRED = (
    "datetime",
    "gmt_offset",
    "ai_demand",
    "ai_wind_generation",
    "ai_solar_generation",
    "ai_hydro",
    "moyle_i_c",
    "snsp",
)

OPTIONAL = (
    "ewic_i_c",
    "greenlink_i_c",
    "ai_batteries",
)

# measured: a number EirGrid or ENTSO-E published
# derived: a number I calculated from measured inputs
# predicted: a number from the CO2 model
# forecast: a number EirGrid published as a forecast, not an outturn
COLUMN_KINDS = (
    ("demand_mw", "measured", "All-island system demand in MW, as published."),
    ("wind_mw", "measured", "All-island wind generation in MW, as published."),
    ("solar_mw_measured", "measured", "All-island solar in MW, as published. A negative stays negative. A blank stays blank."),
    ("solar_mw_corrected", "derived", "Published solar, with a negative reading set to 0. A blank stays blank. This 0 corrects the meter. It is not a confirmed night-time measurement."),
    ("hydro_mw", "measured", "All-island hydro in MW, as published."),
    ("battery_mw", "measured", "All-island batteries in MW. Positive is discharge. Blank before the series starts, and blank if a later cell is empty."),
    ("moyle_mw", "measured", "Moyle flow in MW. Positive is an import into Northern Ireland."),
    ("ewic_mw", "measured", "EWIC flow in MW. Positive is an import into Ireland. Blank for all of 2022 in this workbook."),
    ("greenlink_mw", "measured", "Greenlink flow in MW. Positive is an import. Blank until 29 January 2025 in this workbook."),
    ("interconnector_net_mw", "derived", "Moyle + EWIC + Greenlink. Null if any one of the three is null. I do not fill the gap with zero."),
    ("conventional_mw", "derived", "Demand minus wind, corrected solar, hydro, batteries and the interconnector net. Null if any of those inputs is null. This is the thermal remainder, not a metered gas or coal figure."),
    ("snsp", "measured", "System non-synchronous penetration as a fraction, as published."),
    ("co2_g_per_kwh", "measured", "All-island CO2 intensity in g/kWh from the EirGrid dashboard archive. Blank where that archive has no value."),
    ("co2_tonnes", "derived", "Intensity times demand energy for that quarter hour. I reconstructed it. It is not a separate emissions meter."),
    ("renewable_share", "derived", "(Wind + corrected solar + hydro) / demand, only when all four are present."),
    ("co2_predicted_g_per_kwh", "predicted", "CO2 intensity from the linear model. Not a measurement."),
    ("wind_forecast_mw", "forecast", "EirGrid wind forecast from the live dashboard. Not an outturn."),
    ("solar_forecast_mw", "forecast", "EirGrid solar forecast from the live dashboard. Not an outturn."),
)


def clean_name(name: str) -> str:
    text = str(name).strip().lower()
    for old, new in (("/", "_"), ("-", "_"), (" ", "_"), (":", "")):
        text = text.replace(old, new)
    while "__" in text:
        text = text.replace("__", "_")
    return text
