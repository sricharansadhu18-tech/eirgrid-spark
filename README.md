# EirGrid + Spark, step 1

This is its own project. It is about Irish electricity, starting with wind.

The page your friend sent is EirGrid’s system and renewable reports:

https://www.eirgrid.ie/grid/system-and-renewable-data-reports

Those reports describe Ireland’s electricity system: demand, wind, solar, and carbon. The machine-readable feed behind the wind and solar charts is the Smart Grid “variable generation” export. Lesson 1 uses that feed.

## What to tell your friend

We are building a forecast of Irish electricity carbon, using weather as an input, so we can say **which hours need more wind, more solar, or more flexible generation** (gas and imports).

Apache Spark is the engine that will do the table work. Big data here means years of 15-minute grid readings plus hourly weather. Spark runs the same calculation on each piece of that table. On a laptop it uses two threads (`local[2]`). On a cluster those pieces sit on different machines. The Python stays the same.

**This step only opens the wind file.** Solar, demand, carbon, weather, and the model are the next steps. Two days of wind is enough to learn the shape of the data.

## What one row is

Every 15 minutes EirGrid publishes, for a region:

| Column | Meaning |
| --- | --- |
| `Effective_Date` | Ireland local time, `dd-MM-yyyy HH:mm:ss` |
| `MW_ACTUAL` | Wind power on the grid, megawatts |
| `MW_FORECAST` | What the forecast said for that slot, megawatts |
| `Region` | `ROI` Republic of Ireland, `NI` Northern Ireland, `ALL` whole island |

`ROI` is the region for this step.

The feed sends megawatts as text (`"958"`). Spark casts them to numbers before any average.

## What you run

From this folder:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python lesson_01.py
```

`python lesson_01.py --sample` skips the download and uses `data/sample/`.

The program:

1. Downloads the raw JSON (the file the API returns).
2. Rewrites it as one JSON line per 15-minute reading, which Spark reads as a table.
3. Starts a local Spark session.
4. Builds one row per hour: average actual MW, average forecast MW, and `forecast_error_mw` (actual minus forecast).
5. Writes `data/hourly/hourly_wind.csv`.

A positive forecast error means the turbines made more power than the forecast.

## Check it worked

```bash
pytest -q
```

Open `data/hourly/hourly_wind.csv`. You should see 48 hours for 1–2 November 2026, four readings in each hour.

A finished run of this window looks like this. The first slot is 1 Nov 2026 00:00, Ireland time: actual wind averaged **963.8 MW**, the forecast said **790.0 MW**, so the error is **+173.8 MW**. The windiest hour in these two days was **1 Nov 2026 20:00**, average **1339.3 MW** against a forecast of **945.5 MW**.

The first launch also prints two Java warnings (hostname, and a missing Hadoop native library). The table above is the part that matters.

## Words worth keeping

- **SparkSession** — your connection to Spark. Everything else hangs off it.
- **DataFrame** — a table with named columns, split into partitions.
- **Transformation** (`withColumn`, `groupBy`) — a description of work. Spark waits.
- **Action** (`count`, `show`, `collect`) — the moment Spark actually runs the work.
- **Partition** — one piece of the table. `local[2]` works on two pieces at a time.

## Later steps

1. **Done here.** Wind, hourly, forecast error.
2. Solar beside wind (same feed, area `SOLAR`).
3. Demand and CO2 intensity from the Smart Grid dashboard service. That service was returning 503 when this lesson was written, so it is not in step 1.
4. Hourly weather (wind speed, cloud, solar radiation) joined on the hour.
5. A model that predicts carbon and points at the hours where wind, solar, or flexible generation has to rise.

Demand and CO2 API (use it in step 3, when it answers):

```text
https://www.smartgriddashboard.com/DashboardService.svc/data?area=co2intensity&region=ROI&datefrom=01-Nov-2026&dateto=03-Nov-2026
```

Areas you will want: `demandactual`, `generationactual`, `co2intensity`, `co2emission`.
