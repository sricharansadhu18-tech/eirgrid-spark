# Notes

## Data

EirGrid publishes the 15-minute system figures. The dashboard download was returning 503, so I used the November 2026 extract:

https://data.solas33.com/v1/eirgrid/grid_15min/2026-11.csv

Same feed. 1 Nov 00:00 wind for ROI is 958 MW in the extract, same as the variable-generation export.

Kept:

- wind, solar, demand for ROI (MW)
- CO2 intensity for ALL (g/kWh). No ROI intensity in the file. It stops at 17 Nov 12:45, so later hours have no CO2.

Weather is the hourly Open-Meteo archive, mean of Dublin, Cork, Shannon and Belmullet. November is GMT, so the hours match the grid timestamps.

720 hours, 1 Nov 00:00 through 30 Nov 23:00. CO2 is filled on 397 of them.

## Spark (transform.py)

The raw file is one long list: timestamp, series, region, value. Spark keeps the four series, averages each hour (four readings), and pivots to columns. Weather joins on the hour.

Solar meters read about -1 MW at night. I set the hourly solar average to 0 when it was negative.

other_mw = demand - wind - solar. That gap is not gas only. Imports are in it too.

co2_tonnes_est = intensity * demand_mw / 1000. All-island intensity applied to ROI demand, so it is an estimate.

## Mode (recommend.py)

- flexible: gap is at least 60% of demand, wind speed under 15 km/h, radiation under 50 W/m2
- solar: radiation at least 100 W/m2 and solar still under 6% of demand
- wind: wind speed at least 20 km/h and wind still under 50% of demand
- hold: everything else

If both solar and wind look open, I pick solar once radiation is at least 180 W/m2.

November counts: hold 342, flexible 248, wind 79, solar 51.

Midnight on 1 Nov is flexible: wind 963.8 MW, solar 0, demand 3719 MW, wind speed 13 km/h. Intensity 243 g/kWh, about 904 tonnes for that hour.

## Models (model.py)

Both models use the previous hour's generation and the weather of the hour being forecast. They do not use that hour's own wind or solar. First 75% of usable rows train, the rest is the test.

CO2 linear regression, test 13 Nov 10:00 to 17 Nov 12:00 (99 hours). MAE 30 g/kWh. Those hours averaged 174 g/kWh.

Mode logistic regression, test 23-30 Nov (180 hours). Accuracy 0.73. Macro F1 is 0.43, because most hours are hold or flexible and the wind and solar hours are harder.

co2_pred and mode_pred are blank outside the test hours.

## Commands

```bash
python scripts/run_pipeline.py
jupyter notebook notebooks/grid_hourly.ipynb
streamlit run streamlit_app/app.py
pytest -q
```

`--refresh` downloads the two source files again.
