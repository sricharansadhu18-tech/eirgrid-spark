# Notes

What I actually did, so I can pick this up later.

## Data

EirGrid publishes the 15-minute system figures. The dashboard download was returning 503 when I pulled this, so I used the November 2026 extract at `https://data.solas33.com/v1/eirgrid/grid_15min/2026-11.csv`. It is the same feed. I checked 1 Nov 00:00 wind for ROI: 958 MW in the extract, same as the variable-generation export.

Columns I kept:

- wind, solar, demand for ROI (MW)
- CO₂ intensity for ALL (g/kWh). There is no ROI intensity in the file. It also stops at 17 Nov 12:45, so later hours have no CO₂.

Weather is the hourly archive from Open-Meteo, mean of Dublin, Cork, Shannon and Belmullet. November is GMT, so those hours line up with the grid timestamps.

720 hours, 1 Nov 00:00 through 30 Nov 23:00. CO₂ is filled on 397 of them.

## Spark (`transform.py`)

The raw file is one long list: timestamp, series, region, value. Spark filters the four series, averages each hour (four readings), and pivots to columns. Weather joins on the hour.

Solar meters read about -1 MW at night. I floored the hourly solar average at 0 so the mix is not negative.

`other_mw` = demand − wind − solar. That gap is not “gas only”. Imports sit in it too.

`co2_tonnes_est` = intensity × demand_mw / 1000. That is all-island intensity applied to ROI demand, so I treat it as an estimate.

## Source call (`recommend.py`)

For each hour:

- **flexible** if the gap is at least 60% of demand, wind speed is under 15 km/h, and radiation is under 50 W/m²
- **solar** if radiation is at least 100 W/m² and solar is still under 6% of demand
- **wind** if wind speed is at least 20 km/h and wind is still under 50% of demand
- **hold** otherwise

If both solar and wind look open, I pick solar once radiation is at least 180 W/m².

November counts: hold 342, flexible 248, wind 79, solar 51.

Midnight on 1 Nov is flexible: wind 963.8 MW, solar 0, demand 3,719 MW, wind speed only 13 km/h. Intensity 243 g/kWh, estimate about 904 tonnes for that hour.

## Models (`model.py`)

Both models see the previous hour’s generation and the weather of the hour being forecast. They do not see that hour’s own wind or solar. First 75% of usable rows train, the rest is the test.

CO₂ linear regression, test 13 Nov 10:00 to 17 Nov 12:00 (99 hours). MAE 30 g/kWh. Those hours averaged 174 g/kWh.

Source-call logistic regression, test 23–30 Nov (180 hours). Accuracy 0.73. Macro F1 is 0.43. Accuracy is the easy part (lots of hold / flexible). It is weaker on the wind and solar hours.

`co2_pred` and `mode_pred` are blank outside the test slice.

## Commands I actually use

```bash
python scripts/run_pipeline.py
jupyter notebook notebooks/grid_hourly.ipynb
streamlit run streamlit_app/app.py
pytest -q
```

`--refresh` downloads the two source files again.
