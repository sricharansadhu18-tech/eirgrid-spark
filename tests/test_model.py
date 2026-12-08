import numpy as np
import pandas as pd

from eirgrid.model import fit_co2


def _hours(values: list[float]) -> pd.DataFrame:
    periods = pd.date_range("2025-09-01", periods=len(values), freq="h")
    return pd.DataFrame(
        {
            "period": periods,
            "co2_avg_g_per_kwh": values,
            "wind_share": np.linspace(0.2, 0.6, len(values)),
            "solar_share": 0.01,
            "demand_avg_mw": 4000,
        }
    )


def test_previous_hour_baseline_is_reported_beside_the_model():
    # Intensity rises by 1 g/kWh each hour, so repeating the previous hour is off by 1.
    values = list(np.cumsum(np.ones(80)))
    frame, metrics = fit_co2(_hours(values))
    assert metrics["baseline_mae_g_per_kwh"] == 1.0
    assert metrics["model_mae_g_per_kwh"] < metrics["baseline_mae_g_per_kwh"]
    assert metrics["kind"] == "predicted"
    assert "lag_co2_g_per_kwh" in metrics["features"]
    assert frame["co2_predicted_g_per_kwh"].isna().sum() > 0


def test_a_gap_does_not_use_an_older_hour_as_the_previous_hour():
    from eirgrid.model import prepare

    frame = _hours([10, 20, 30, 40])
    frame.loc[2, "period"] = frame.loc[1, "period"] + pd.Timedelta(hours=5)
    prepared = prepare(frame)
    assert pd.isna(prepared.loc[2, "lag_co2_g_per_kwh"])
    assert prepared.loc[1, "lag_co2_g_per_kwh"] == 10