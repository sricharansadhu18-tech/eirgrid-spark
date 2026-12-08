# Ireland's electricity system, 15 minutes at a time

I want to understand the all-island electricity system at 15-minute intervals: how much each generation source contributes, what demand looks like, and how that sits next to carbon emissions. The summaries are hourly, daily and weekly.

This is system demand and generation, not household consumption. EirGrid's system demand is the electricity production required to meet national consumption, including system losses.

Supported by EirGrid Group Data.

## Data sources

The history comes from EirGrid's quarter-hourly system workbooks on the [system and renewable data reports](https://www.eirgrid.ie/grid/system-and-renewable-data-reports) page. I checked the file names on 8 Dec 2026:

| Years | File |
| --- | --- |
| 2022 and 2023 | `System-Data-Qtr-Hourly-2022-2023_0.xlsx` |
| 2024 | `System-Data-Qtr-Hourly-2024.xlsx` |
| 2025 | `System-Data-Qtr-Hourly-2025-v13.xlsx` |
| 2026 | `System-Data-Qtr-Hourly-2026-V10.xlsx` (through 31 Oct 2026) |

They live under `https://cms.eirgrid.ie/sites/default/files/publications/`. The script downloads them. I do not commit the workbooks.

The annual fuel mix and the annual Ireland CO2 intensity come from `System-and-Renewable-Data-Summary-Report-V31.xlsx` on the same page. The CO2 row is labelled as SEAI, July 2026.

15-minute CO2 is not in the quarter-hourly workbooks. On 8 Dec 2026 the Smart Grid Dashboard chart API returned 0 CO2 rows (HTTP 200) and `DashboardService.svc` returned HTTP 503. SEMO's market-data pages do not list a CO2 series. For the hours the public Solas33 mirror of the dashboard actually has, I use that mirror and say so. I do not fill the gaps, and I do not spread the annual SEAI number across the year.

There is an optional poller for the live chart API. Wind and solar return rows. Demand and CO2 were empty when I tried them, so the poller is not part of the history build.

## How to run

Java 17 or 21, then:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python scripts/run_pipeline.py
python scripts/run_pipeline.py --year 2024 --month 6
pytest -q
jupyter notebook notebooks/system_15min.ipynb
streamlit run streamlit_app/app.py
python scripts/poll_dashboard.py 2026-12-07
```

`--year` can be repeated. `--month` keeps only those month numbers after the yearly file is downloaded. A run replaces `data/silver` and `data/gold` with whatever you asked for. The default is 2022 through the latest workbook.

`data/gold` is already filled, so the notebook and the app open without another download. Run the script again when you want a fresh copy.

## How the pieces fit

```mermaid
flowchart LR
  workbooks[Quarter-hourly workbooks] --> bronze[Bronze CSV]
  summary[Summary workbook] --> annual[Annual CO2 and fuel mix]
  mirror[Dashboard CO2 mirror] --> silver[Silver 15-minute table]
  bronze --> silver
  silver --> gold[Hourly, daily and weekly tables]
  annual --> app[Notebook and Streamlit]
  gold --> app
```

Spark reads the bronze CSVs, unions the years even though the columns differ, and writes one 15-minute table as Parquet partitioned by UTC year and month. Each row keeps Irish local time and UTC. UTC is the local clock minus the GMT offset in the workbook, so the two 01:00 hours on the autumn change stay separate.

I floor negative solar on the 15-minute row, before any hourly average. A blank cell stays blank. I do not fill it with zero. Batteries and Greenlink are missing from the earlier files, and their first measured values are 24 Jun 2024 and 29 Jan 2025. Before that first value I use zero in the balance and leave the measured column empty. EWIC is blank for all of 2022, and I do not treat that as zero.

Conventional generation is whatever is left of all-island demand after wind, solar, hydro, batteries and the interconnector net flow. Positive interconnector MW is a net import. Positive battery MW is discharging. The remainder is mostly gas, but the 15-minute file does not split it into gas, coal, peat or oil. The annual fuel-mix sheet does, and I keep that as its own table.

## What I found

169,440 intervals, from 1 Jan 2022 00:00 to 31 Oct 2026 23:45 Irish local time. 134,400 of them have a full generation mix. The other 35,040 are 2022, where EWIC is blank.

Average demand over the whole span is 4,643 MW. The highest 15-minute demand is 7,493 MW at 17:30 on 8 Jan 2025. Average demand rose from 4,455 MW in 2022 to 4,762 MW in 2025, which is 6.9%. 2026 in this file only runs through October, and its average so far is 4,842 MW.

Weekdays average 4,770 MW and weekends 4,327 MW, 9.3% lower. Winter averages 5,061 MW and summer 4,276 MW. Across the day the high point is about 17:00 local (5,418 MW) and the low point is about 04:00 (3,633 MW).

Wind supplied 33.6% of demand over the whole period, solar 2.1% and hydro 1.6%. Together that is 37.4%. I leave imports out of that share. Solar's share of demand grew from 0.3% in 2022 to 2.8% in 2025 and 4.6% in 2026 through October.

On the intervals with a full mix, conventional generation was 49.1% of demand, net imports 13.5%, and batteries -0.1% (they charge a bit more than they discharge). In the annual all-island fuel mix, gas was 45.0% of demand in 2024 and 41.9% in 2025. Coal was 1.4% and then 0.5%. I do not apply those yearly shares to individual quarter hours.

Net imports rose from 9.2% of demand in 2023 to 16.0% in 2025. Greenlink's average flow, once it is in the file, is 338 MW into the all-island system. While battery readings exist, the average is -10.0 MW.

Average SNSP is 46.0%. The workbook stores it as a fraction.

The windiest full day is 18 Feb 2025, average wind 4,091 MW. The calmest is 27 Aug 2022, 45 MW. The windiest week starts 17 Feb 2025 (3,573 MW). The calmest week starts 8 Aug 2022 (147 MW).

Generation plus net imports sits about 53 MW above demand on average. The conventional remainder absorbs that gap. The lowest remainder on a complete interval was 670 MW.

15-minute CO2 covers 38,680 intervals, from 28 Aug 2025 23:00 to 31 Oct 2026 23:45 local time. Average intensity on those hours is 174 g/kWh. The correlation with hourly renewable share is -0.80. Hours under 20% renewable share average 231 g/kWh (2,151 hours). Hours at 60% or more average 131 g/kWh (2,124 hours). There is a hole of about 26 days from 6 Jun 2026 to 2 Jul 2026.

SEAI's annual intensity for electricity generation in Ireland, from the summary workbook, is 330 g/kWh in 2022, 253 in 2023, 224 in 2024 and 197 in 2025. That is one number a year for Ireland, not the all-island 15-minute series.

The quarter-hourly workbooks have no negative all-island solar. The dashboard mirror does: all-island solar in that file runs from -167 MW to 1,402 MW. I still floor solar before the hourly average.

## Limits

- The 2026 workbook ends on 31 Oct 2026. The CO2 mirror goes on to 17 Nov 2026, but I have no official generation row to join after 31 Oct, so those later CO2 readings are not in the tables.
- I do not have a 15-minute CO2 series for 2022 through most of 2025. I do not invent one.
- EWIC is empty for 2022. Conventional generation and the import share start in 2023.
- Conventional generation is a remainder. It is mostly gas on the annual fuel mix, and it also picks up the roughly 53 MW gap between generation, interconnectors and demand. It is not a metered gas series.
- Tonnes of CO2 are the dashboard intensity times all-island demand for that quarter hour. The intensity is a dashboard series and the demand is the quarter-hourly workbook, so they are close but not the same meter.
- The annual hydro note in the summary workbook says pumped storage is excluded there. I have not checked whether the quarter-hourly hydro column uses the same rule.

## Layout

```text
src/eirgrid/ingest.py     download the workbooks and write bronze CSV
src/eirgrid/co2.py        annual SEAI table, and the 15-minute mirror where it exists
src/eirgrid/transform.py  Spark silver table and hourly, daily, weekly gold tables
src/eirgrid/insights.py   the sentences in data/gold/insights.json
src/eirgrid/poll.py       optional live chart poll
scripts/run_pipeline.py
notebooks/system_15min.ipynb
streamlit_app/app.py
notes/ANALYSIS_NOTES.md
data/gold/                tables the app reads
```

Code in this repo is MIT. The system figures are EirGrid's. The annual intensity is SEAI's, via EirGrid's summary workbook. The 15-minute CO2 mirror is Solas33's copy of the Smart Grid Dashboard.

Supported by EirGrid Group Data.
