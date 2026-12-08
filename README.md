# Hourly wind, Republic of Ireland

EirGrid publishes wind output every 15 minutes. This script turns that into one row per hour: average actual MW, average forecast MW, and the difference.

Reports page: https://www.eirgrid.ie/grid/system-and-renewable-data-reports

The download is the variable-generation wind export for region `ROI`. Each reading has a timestamp in Ireland local time, actual MW, forecast MW, and the region. Megawatts come through as text, so the script casts them before averaging.

Default dates are 1–2 November 2026. Edit `DEFAULT_START` and `DEFAULT_END` in `hourly_wind.py` for another window.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Run

```bash
python hourly_wind.py
```

Output lands in `data/hourly/hourly_wind.csv`.

```bash
python hourly_wind.py --sample
```

That uses `data/sample/` and skips the download.

On that sample, 1 Nov 2026 00:00 averages 963.8 MW against a 790.0 MW forecast. The highest hour is 1 Nov 20:00, 1339.3 MW. `forecast_error_mw` is actual minus forecast, so a positive value means the turbines beat the forecast.

```bash
pytest -q
```
