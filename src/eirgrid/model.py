"""Forecast CO2 intensity, and the source call, from the previous hour plus weather."""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, mean_absolute_error
from sklearn.preprocessing import StandardScaler

CO2_FEATURES = [
    "hour_of_day",
    "wind_speed_kmh",
    "shortwave_wm2",
    "temperature_c",
    "cloud_cover",
    "lag_wind_mw",
    "lag_solar_mw",
    "lag_demand_mw",
]
MODE_FEATURES = [
    "hour_of_day",
    "wind_speed_kmh",
    "shortwave_wm2",
    "temperature_c",
    "cloud_cover",
    "lag_wind_share",
    "lag_solar_share",
    "lag_demand_mw",
]


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.sort_values("hour").reset_index(drop=True).copy()
    out["hour_of_day"] = pd.to_datetime(out["hour"]).dt.hour
    demand = out["demand_mw"].replace(0, np.nan)
    out["lag_wind_mw"] = out["wind_mw"].shift(1)
    out["lag_solar_mw"] = out["solar_mw"].shift(1)
    out["lag_demand_mw"] = out["demand_mw"].shift(1)
    out["lag_wind_share"] = (out["wind_mw"] / demand).shift(1)
    out["lag_solar_share"] = (out["solar_mw"] / demand).shift(1)
    return out


def _split(frame: pd.DataFrame, feature_cols: list[str], target: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    ready = frame.dropna(subset=feature_cols + [target])
    if len(ready) < 8:
        raise RuntimeError(f"not enough rows to fit {target}")
    cut = max(int(len(ready) * 0.75), 1)
    if cut >= len(ready):
        cut = len(ready) - 1
    return ready.iloc[:cut].copy(), ready.iloc[cut:].copy()


def fit_co2(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    train, test = _split(frame, CO2_FEATURES, "co2_g_per_kwh")
    model = LinearRegression()
    model.fit(train[CO2_FEATURES], train["co2_g_per_kwh"])
    pred = model.predict(test[CO2_FEATURES])
    mae = float(mean_absolute_error(test["co2_g_per_kwh"], pred))
    scored = frame.copy()
    scored["co2_pred"] = np.nan
    scored.loc[test.index, "co2_pred"] = [round(float(value), 1) for value in pred]
    metrics = {
        "target": "co2_g_per_kwh",
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "test_from": str(test["hour"].iloc[0]),
        "test_to": str(test["hour"].iloc[-1]),
        "mae_g_per_kwh": round(mae, 1),
        "mean_actual_g_per_kwh": round(float(test["co2_g_per_kwh"].mean()), 1),
    }
    return scored, metrics


def fit_mode(frame: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    train, test = _split(frame, MODE_FEATURES, "mode")
    scaler = StandardScaler()
    x_train = scaler.fit_transform(train[MODE_FEATURES])
    x_test = scaler.transform(test[MODE_FEATURES])
    model = LogisticRegression(max_iter=500)
    model.fit(x_train, train["mode"])
    pred = model.predict(x_test)
    accuracy = float(accuracy_score(test["mode"], pred))
    report = classification_report(test["mode"], pred, output_dict=True, zero_division=0)
    scored = frame.copy()
    scored["mode_pred"] = pd.NA
    scored.loc[test.index, "mode_pred"] = pred
    metrics = {
        "target": "mode",
        "train_rows": int(len(train)),
        "test_rows": int(len(test)),
        "test_from": str(test["hour"].iloc[0]),
        "test_to": str(test["hour"].iloc[-1]),
        "accuracy": round(accuracy, 3),
        "macro_f1": round(float(report["macro avg"]["f1-score"]), 3),
        "labels": sorted(model.classes_.tolist()),
        "test_counts": {k: int(v) for k, v in test["mode"].value_counts().to_dict().items()},
    }
    return scored, metrics
