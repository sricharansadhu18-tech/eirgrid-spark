# Ireland grid, November 2026

Hourly demand, wind, solar and CO2 for the Republic of Ireland. Spark turns the 15-minute readings into one row per hour. Weather is joined on that hour. Two models then forecast CO2 intensity and whether the hour needs more wind, more solar, or flexible generation.

Data page: [EirGrid system and renewable reports](https://www.eirgrid.ie/grid/system-and-renewable-data-reports)

## What is in here

- November 2026 wind, solar and demand for ROI, plus all-island CO2 intensity
- Hourly weather (wind speed, solar radiation, temperature, cloud) averaged across Dublin, Cork, Shannon and Belmullet
- `data/processed/hourly_grid.csv`
- Jupyter charts and a Streamlit app
- Notes in `notes/ANALYSIS_NOTES.md`

Raw downloads are in `data/raw/`. The notebook and the app read `data/processed/`.

## Project structure

```text
data/raw/                  15-minute grid file and hourly weather
data/processed/            hourly table and model metrics
src/eirgrid/ingest.py      downloads
src/eirgrid/transform.py   Spark hourly rollup
src/eirgrid/recommend.py   wind / solar / flexible / hold
src/eirgrid/model.py       CO2 and mode models
scripts/run_pipeline.py
notebooks/grid_hourly.ipynb
streamlit_app/app.py
notes/ANALYSIS_NOTES.md
```

## Columns

| Column | Meaning |
|--------|---------|
| wind_mw, solar_mw, demand_mw | ROI megawatts, average of the four 15-minute readings |
| co2_g_per_kwh | All-island CO2 intensity. Filled through 17 Nov, blank after that |
| co2_tonnes_est | Intensity times ROI demand. An estimate, not an official tonne series |
| mode | wind, solar, flexible, or hold |
| co2_pred, mode_pred | Filled on the test hours only |

`flexible` means demand minus wind minus solar still has to come from gas, other thermal plant, or imports, and the weather that hour is too weak to count it as extra renewable output.

1 Nov 2026 at midnight: wind 963.8 MW, solar 0 MW, demand 3719 MW, intensity 243 g/kWh. Mode for that hour is flexible.

## Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python scripts/run_pipeline.py
jupyter notebook notebooks/grid_hourly.ipynb
streamlit run streamlit_app/app.py
pytest -q
```

`run_pipeline.py` writes:

- `data/processed/hourly_grid.csv` (720 hours)
- `data/processed/model_metrics.json`

CO2 forecast on 13-17 Nov: mean absolute error 30 g/kWh. Those test hours averaged 174 g/kWh.

Streamlit is on http://localhost:8501. Sidebar has the date range and the mode filter.

## Streamlit Community Cloud

1. Repo: https://github.com/sricharansadhu18-tech/eirgrid-spark
2. https://share.streamlit.io
3. New app
   - Repository: `sricharansadhu18-tech/eirgrid-spark`
   - Branch: `main`
   - Main file path: `streamlit_app/app.py`

Use `streamlit_app/requirements.txt` if Cloud asks for a requirements file in that folder. The processed CSV is already in the repo.

## Tools

| Part | Tool |
|------|------|
| 15-minute rollup | PySpark |
| Models | scikit-learn |
| Charts | Matplotlib, Plotly |
| App | Streamlit |

Code in this repo is MIT. Grid figures are EirGrid's. Weather is from Open-Meteo.
