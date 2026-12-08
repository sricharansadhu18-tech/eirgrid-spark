"""CO2 intensity on the next hour, with the previous hour as a feature.

I fit one linear model and I score it next to a naive forecast that just
repeats the previous hour. Predictions stay blank where I did not score
the row. I do not fill them with zero.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

FEATURES = [
    "lag_co2_g_per_kwh",
    "hour_utc",
    "wind_share",
    "solar_share",
    "demand_avg_mw",
]
TARGET = "co2_avg_g_per_kwh"


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.sort_values("period").reset_index(drop=True).copy()
    out["period"] = pd.to_datetime(out["period"])
    out["hour_utc"] = out["period"].dt.hour
    out["lag_co2_g_per_kwh"] = out[TARGET].shift(1)
    # A gap longer than an hour is not a previous hour. Leave the lag blank.
    gap_hours = out["period"].diff().dt.total_seconds() / 3600.0
    out.loc[gap_hours > 1.5, "lag_co2_g_per_kwh"] = np.nan
    return out


def fit_co2(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    ready = prepare(frame)
    usable = ready.dropna(subset=FEATURES + [TARGET]).copy()
    if len(usable) < 48:
        raise RuntimeError(f"not enough hours with CO2 to fit a model ({len(usable)})")
    cut = int(len(usable) * 0.75)
    if cut >= len(usable):
        cut = len(usable) - 1
    train = usable.iloc[:cut]
    test = usable.iloc[cut:]
    model = LinearRegression()
    model.fit(train[FEATURES], train[TARGET])
    predicted = model.predict(test[FEATURES])
    baseline = test["lag_co2_g_per_kwh"].to_numpy()
    actual = test[TARGET].to_numpy()
    model_mae = float(mean_absolute_error(actual, predicted))
    baseline_mae = float(mean_absolute_error(actual, baseline))
    scored = ready.copy()
    scored["co2_predicted_g_per_kwh"] = np.nan
    scored["co2_baseline_g_per_kwh"] = np.nan
    scored.loc[test.index, "co2_predicted_g_per_kwh"] = np.round(predicted, 2)
    scored.loc[test.index, "co2_baseline_g_per_kwh"] = np.round(baseline, 2)
    beats = model_mae < baseline_mae - 0.05
    if beats:
        note = (
            f"The model MAE is {model_mae:.1f} g/kWh and the previous-hour baseline "
            f"is {baseline_mae:.1f} g/kWh, so the model is a bit closer on this test."
        )
    else:
        note = (
            f"The model MAE is {model_mae:.1f} g/kWh. The previous-hour baseline is "
            f"{baseline_mae:.1f} g/kWh. The model does not beat that baseline."
        )
    metrics = {
        "target": TARGET,
        "kind": "predicted",
        "features": FEATURES,
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "test_from": str(test["period"].iloc[0]),
        "test_to": str(test["period"].iloc[-1]),
        "model_mae_g_per_kwh": round(model_mae, 2),
        "baseline_mae_g_per_kwh": round(baseline_mae, 2),
        "beats_baseline": bool(beats),
        "mean_actual_g_per_kwh": round(float(actual.mean()), 2),
        "note": note,
    }
    return scored, metrics
