# Ireland's electricity system, 15 minutes at a time

I want to understand the all-island electricity system at 15-minute intervals. I look at how much each generation source contributes, how demand and carbon intensity move, and I roll that up to hours, days and weeks.

EirGrid's system demand is the electricity production required to meet national consumption, including losses on the grid. I am looking at that system figure, not at household meter readings.

Supported by EirGrid Group Data.

## Live page

`streamlit run streamlit_app/app.py` serves the history page and the live day. The live day is [http://localhost:8501/live_dashboard](http://localhost:8501/live_dashboard).

`share/` is a web page of that same live day, for a link you can send to someone else. It reads the Smart Grid Dashboard when the page opens. Blanks stay blank, and forecasts stay labelled as forecasts. The public address is assigned when that page is published. Until then, the running app is only on a machine that has started it.

## Data handling

I keep three rules in the code.

1. I do not change a file once it is downloaded. The workbooks, the CO2 archive extracts and the ENTSO-E fossil file stay as they landed. A second run leaves those bytes alone. Cleaning writes new silver and gold tables.

2. A blank stays blank. I do not put a zero in a missing cell, and I do not treat a missing slot as zero megawatts when I add up energy or shares. Each share uses only the slots where that input is present, and the tables keep a count of those slots. A zero that EirGrid printed in the workbook stays a measured zero. The one derived zero is a negative solar reading, which I set to 0 in `solar_mw_corrected` so it cannot pull an hourly mean down. That 0 is a meter correction, not a confirmed night-time measurement. In these workbooks the published all-island solar column never goes below 0, so the correction did not change any row. The live dashboard solar series does go negative (down to about -167 MW in the archive). I do not use that series in the mix.

3. I keep measurements, calculations and predictions apart. Wind, demand, hydro, batteries, each interconnector, SNSP and CO2 intensity are measured. The interconnector net, the conventional remainder, the shares and the reconstructed tonnes are derived. The CO2 model output is predicted. EirGrid wind and solar forecasts from the live poll are forecasts. The labels are in `data/gold/column_kinds.csv`, and the same words are on the charts.

## Sources

System history is EirGrid's quarterly workbook, from the [system and renewable data reports](https://www.eirgrid.ie/grid/system-and-renewable-data-reports). I checked the file names on 8 December 2026:

- `System-Data-Qtr-Hourly-2022-2023_0.xlsx`
- `System-Data-Qtr-Hourly-2024.xlsx`
- `System-Data-Qtr-Hourly-2025-v13.xlsx`
- `System-Data-Qtr-Hourly-2026-V10.xlsx`

They sit under `https://cms.eirgrid.ie/sites/default/files/publications/`. The 2026 file runs through 31 October 2026. There is also a smaller 2022-2023 file without the `_0`. I use the `_0` file.

The workbook has all-island demand, wind, solar, hydro, batteries (from 15:00 on 24 June 2024), Moyle, EWIC (blank for all of 2022), Greenlink (blank until 29 January 2025) and SNSP. It does not have a gas or coal column, and it does not have CO2 intensity.

CO2 intensity is not available from the live dashboard right now. On 8 December 2026 the chart API returned no CO2 or demand rows, and `DashboardService.svc` returned HTTP 503. SEMO's report list has no CO2 intensity series. I use the Solas33 archive of the EirGrid dashboard, which still has 15-minute all-island intensity from 28 August 2025. The last value is 17 November 2026 12:45 UTC. Some months are thin (June 2026 has only 572 readings). I do not fill the gap, and I do not invent values after the archive stops. The joined table only goes to 31 October 2026, because that is where the workbook stops.

Credit for that archive: Solas33 Data Hub (data.solas33.com). The original publisher is EirGrid Group.

For the fossil split I use ENTSO-E generation for Ireland (the Republic, not the all-island total) at 30 minutes, via energy-charts.info (Fraunhofer ISE). I use it only to say what the thermal plant is made of. I do not turn it into a grammes per kWh series.

The live poll hits `smartgriddashboard.com/api/chart` for wind and solar, actual and forecast, and it also asks for demand and CO2. When a field comes back empty I keep the file and I do not fill it.

`python scripts/run_pipeline.py --year 2024` fetches the workbook that contains that year. `--year 2026 --month 11` limits the CO2 archive request to November 2026. The raw files are not stored in git.

## How the pieces fit

```mermaid
flowchart LR
  xlsx[EirGrid quarterly workbooks] --> bronze[Bronze files kept as downloaded]
  co2[CO2 archive where the live API is empty] --> bronze
  fuels[ENTSO-E fossil split] --> bronze
  live[Dashboard poll] --> landing[Landing folder]
  bronze --> silver[Silver 15-minute table]
  silver --> gold[Hourly daily and weekly tables]
  gold --> app[Streamlit]
  gold --> model[CO2 model and findings]
  landing --> stream[Structured Streaming hourly windows]
```

Silver is one table across the yearly files. The schemas differ, so I union by name and leave the new columns blank in the older files. `ts_local` is the Irish clock time from the workbook. `ts_utc` is that time minus the GMT Offset column. I keep both. On 27 October 2024 the 01:00 hour happens twice, once at offset 1 and once at offset 0, and both instants stay in the table. On 31 March 2024 the 01:00 hour is not in the file.

Conventional generation is derived. It is demand minus wind, corrected solar, hydro, batteries and the interconnector net. It is null unless every one of those inputs is present, which in practice means from 29 January 2025. I describe it as mostly thermal plant. The ENTSO-E split, which is a different geography, puts gas at about 72% of fossil output.

SNSP in the workbook is a fraction. 0.69 means 69%.

## Run

Java 17 or 21 is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python scripts/run_pipeline.py
python scripts/poll_dashboard.py
python scripts/run_stream.py
streamlit run streamlit_app/app.py
pytest -q
```

The gold CSVs are already in `data/gold`, so the app and the notebook can open without a download. Spark still builds them when you run the pipeline.

The notebook is `notebooks/ireland_electricity.ipynb`.

Airflow DAGs are in `airflow/dags`. One polls every 15 minutes. One rebuilds the history tables at 06:00 on the 2nd of each month. They are plain Python and the tests parse them. Airflow itself is not installed in CI. If EirGrid publishes a workbook under a new file name, I have to add that name in `src/eirgrid/download.py` before the monthly job will fetch it. An existing bronze file is never replaced.

## Findings

These numbers are computed from the gold tables.

Wind covered 40.6% of demand in winter, 32.0% in spring, 26.0% in summer and 35.4% in autumn. That is wind energy over demand on slots where both were present.

The conventional remainder is highest around 19:00 Irish time, about 49% of demand on the slots where the mix is complete. On the calmest fifth of those days it covered 60.5% of demand. On the windiest fifth it covered 30.9%.

Average demand rose from 4,455 MW in 2022 to 4,762 MW in 2025, and the partial year 2026 (through 31 October) averages 4,842 MW. The highest 15-minute peak in a full year is 7,493 MW in 2025, 6.8% above the 2022 peak of 7,015 MW. The 2026 peak so far is 7,339 MW.

Weekday demand averages 4,770 MW. Weekend demand averages 4,327 MW. The wind share is a bit higher at the weekend (35.3% against 33.0%).

Wind, solar and hydro together were 37.0% of demand in 2022, 38.0% in 2023, 36.0% in 2024, 36.9% in 2025 and 39.5% in 2026 through October. Batteries and imports are not in that share.

On a summer afternoon (local hours 10:00 to 16:00) solar was 8.4% of demand. Outside those hours in summer it was 1.8%. In other seasons the same daytime hours were 3.9%.

Where CO2 intensity is present on at least 80% of the week, the cleanest week starts 27 October 2025 at 135 g/kWh. The dirtiest starts 10 August 2026 at 223 g/kWh.

On 129 calm days with a complete interconnector net, the links averaged 1,170 MW of net import, 24.9% of demand. On 129 windy days the net import was 221 MW, 4.6% of demand. Positive means power flowing onto the island.

In the ENTSO-E series for Ireland, gas was 71.6% of fossil generation, coal 11.7%, oil 12.6% and peat 4.1%. I dropped 14,020 slots where a fuel was blank rather than calling it zero. That supports calling the all-island remainder mostly gas, with coal and oil still large enough to matter. It is not an all-island meter and it is not a CO2 series.

## CO2 model

I predict the hour's CO2 intensity with a linear model. The features are the previous hour's intensity, the hour of the day, wind share, solar share and demand. The test is the last quarter of the hours that have a real previous hour: 23 July 2026 05:00 UTC through 31 October 2026 23:00 UTC (2,417 hours). The mean intensity on those hours is 175 g/kWh.

The model MAE is 7.7 g/kWh. The naive previous-hour baseline is 8.4 g/kWh. The model is a bit closer. The margin is small. The predictions are blank outside the test hours.

## Limits

The 2026 workbook stops on 31 October 2026. EWIC is blank for 2022, batteries start on 24 June 2024, and Greenlink starts on 29 January 2025, so the conventional remainder and the full interconnector net exist only from that January date. CO2 intensity is missing before 28 August 2025, thin in places after that, and absent after 17 November 2026 on the archive. The live page shows demand and CO2 only for the slots the dashboard actually returns. I do not have a metered gas and coal split for the all-island system.

## App

`streamlit run streamlit_app/app.py` opens a date filter, an hourly, daily or weekly toggle, a stacked mix, demand and interconnector lines, and a CO2 line. The short notes above the charts change with the filter. The page carries the EirGrid credit, and it says which series are measured and which are derived.

The Live dashboard page polls one day from the Smart Grid Dashboard. It draws wind and solar actuals and forecasts, demand, CO2 and the interconnectors. A slot the dashboard left blank stays blank, including hours that have not happened yet. Each poll writes a new file under `data/landing/stream` and leaves the previous file as it was.
