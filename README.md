# Ireland grid, November 2026

Hourly demand, wind, solar and CO₂ for the Republic of Ireland. Spark rolls the 15-minute feed up to one row per hour. Weather is joined on the hour. Two small models then forecast CO₂ intensity and the source call for later hours.

Data page: [EirGrid system and renewable reports](https://www.eirgrid.ie/grid/system-and-renewable-data-reports)

**What you get**

- November 2026 wind, solar and demand for ROI, plus all-island CO₂ intensity
- Hourly weather (wind speed, solar radiation, temperature, cloud) averaged across Dublin, Cork, Shannon and Belmullet
- One row per hour in `data/processed/hourly_grid.csv`
- A CO₂ forecast and a source call: wind, solar, flexible, or hold
- Jupyter charts and a Streamlit app
- Notes on what each part is doing

> Raw downloads stay in `data/raw/`. The hourly file the notebook and app read is in `data/processed/`.

---

## Project structure

```text
├── data/
│   ├── raw/                         # 15-minute grid extract + hourly weather
│   └── processed/                   # hourly table and model metrics
├── src/eirgrid/                     # download → hourly Spark job → models
│   ├── ingest.py
│   ├── transform.py
│   ├── recommend.py
│   └── model.py
├── scripts/run_pipeline.py
├── notebooks/grid_hourly.ipynb
├── streamlit_app/app.py
└── notes/ANALYSIS_NOTES.md
```

---

## What an hour contains

| Column | What it is |
|--------|------------|
| `wind_mw`, `solar_mw`, `demand_mw` | ROI, megawatts, average of the four 15-minute readings |
| `co2_g_per_kwh` | All-island CO₂ intensity. Present through 17 Nov, missing after that |
| `co2_tonnes_est` | Intensity × ROI demand. An estimate, not an official tonne series |
| `mode` | wind, solar, flexible, or hold |
| `co2_pred`, `mode_pred` | Filled on the test hours only |

`flexible` means demand minus wind minus solar still has to be met by gas, other thermal plant, or imports, and the weather that hour is too weak to call it extra renewable output.

On 1 Nov 2026 at midnight: wind **963.8 MW**, solar **0 MW**, demand **3,719 MW**, intensity **243 g/kWh**. The call for that hour is **flexible**.

---

## Quick start

### 1) Install and build the hourly table

```bash
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python scripts/run_pipeline.py
```

Outputs:

- `data/processed/hourly_grid.csv` (720 hours)
- `data/processed/model_metrics.json`

CO₂ forecast on 13–17 Nov: mean absolute error **30 g/kWh**. Those test hours averaged **174 g/kWh**.

### 2) Notebook

```bash
jupyter notebook notebooks/grid_hourly.ipynb
```

### 3) Streamlit

```bash
streamlit run streamlit_app/app.py
```

Open http://localhost:8501

Sidebar: date range and which source calls to keep. Charts: demand / wind / solar, CO₂ actual against the forecast, and the hours that are not “hold”.

```bash
pytest -q
```

---

## Streamlit Community Cloud

1. Repo: https://github.com/sricharansadhu18-tech/eirgrid-spark
2. Go to https://share.streamlit.io and sign in with GitHub
3. New app →
   - Repository: `sricharansadhu18-tech/eirgrid-spark`
   - Branch: `main`
   - Main file path: `streamlit_app/app.py`
4. Deploy

The app only needs the processed CSV, so use `streamlit_app/requirements.txt` if Cloud asks for a requirements file in that folder. The processed file is already in the repo.

---

## Tech stack

| Layer | Tools |
|-------|--------|
| 15-minute rollup | PySpark |
| Models | scikit-learn |
| Charts | Matplotlib, Plotly |
| App | Streamlit |
| Notes | Markdown |

---

## Credit

Code in this repo is MIT. Grid figures are EirGrid’s. Weather is from Open-Meteo. Cite EirGrid if you reuse the numbers.
