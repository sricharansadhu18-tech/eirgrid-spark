# Notes

## What I am measuring

System demand, not household meters. EirGrid's system demand is the electricity production required to meet national consumption, including losses. I use the all-island demand column.

## Files

Checked on 8 Dec 2026 from the system and renewable data reports page:

- System-Data-Qtr-Hourly-2022-2023_0.xlsx
- System-Data-Qtr-Hourly-2024.xlsx
- System-Data-Qtr-Hourly-2025-v13.xlsx
- System-Data-Qtr-Hourly-2026-V10.xlsx, last interval 31 Oct 2026 23:45
- System-and-Renewable-Data-Summary-Report-V31.xlsx

There is a shorter 2022-2023 file with a trailing underscore on an older publication page. I use the `_0` file linked from the reports page.

The 2026 workbook has 29,184 rows, which is every quarter hour from 1 Jan through 31 Oct. The other years match a full year as well, including the extra autumn hour and the missing spring hour.

## Time

`DateTime` is Irish local time. `GMT Offset` is 0 or 1 hour. UTC is local time minus that offset. On 25 Oct 2026 the local 01:00 hour appears twice, once with offset 1 and once with offset 0. Those become 00:00 UTC and 01:00 UTC. I dedupe on UTC, not on the local clock.

Spark's session timezone is UTC so it does not shift the clock digits a second time.

## Columns that appear and disappear

2022-2023 has no battery columns and no Greenlink. 2024 adds batteries. 2025 adds Greenlink.

Battery values start at 24 Jun 2024 15:00. Greenlink values start at 29 Jan 2025 00:00. Before the first value I use zero in the balance and leave the measured column empty. After the first value, a blank would stay blank and I would not build the remainder for that interval. In these files there are no blanks after the series starts.

EWIC is null for every 2022 interval and filled from 1 Jan 2023. Moyle is filled in 2022. I do not replace the blank EWIC with zero, and I do not pretend Moyle alone is the net import. 2022 has demand, wind, solar and hydro, and no conventional remainder.

I drop the availability and penetration columns. Penetration is just generation over demand, which I recompute.

## Signs

I checked the demand balance on the workbooks. With positive interconnector MW as a net import, and positive battery MW as discharge, the remainder of demand stays positive. Across complete intervals the minimum remainder is 670 MW.

All-island generation plus net imports averages about 53 MW above all-island demand. The remainder absorbs that. I do not have a separate losses series.

`Inter-Jurisdictional Flow` is the flow between Ireland and Northern Ireland. I keep it and I do not add it to the GB interconnectors.

## Solar

The quarter-hourly workbooks have no negative all-island solar. The dashboard mirror does, down to -167 MW. I floor solar on the 15-minute row anyway, before the hourly mean. Doing it after the mean lets one negative quarter pull the hour down.

## Conventional generation

conventional = demand - wind - floored solar - hydro - battery balance - interconnector net.

On a complete interval the six shares sum to 1. I checked the gold tables: on fully complete days the rounded share sum is 1.

The annual all-island fuel mix, from the summary workbook, has gas at 45.0% of demand in 2024 and 41.9% in 2025, and coal at 1.4% then 0.5%. That is why I say the remainder is mostly gas. I do not split the 15-minute remainder with those yearly percentages.

## CO2

Quarter-hourly files: no CO2 column.

Dashboard chart API, area co2intensity and co2emission, 1 Jan 2026: HTTP 200 and 0 rows.

DashboardService.svc: HTTP 503.

SEMO market-data page: no CO2 series that I could find.

Summary workbook, Fuel Mix and CO2 sheet: Ireland annual gCO2/kWh from SEAI, 1990 to 2025. I store that as `data/gold/annual_co2.csv`. For this study the values are 330, 253, 224 and 197 g/kWh in 2022, 2023, 2024 and 2025.

Solas33 mirror `data.solas33.com/v1/eirgrid/grid_15min/`: all-island CO2 from 28 Aug 2025 23:00 through 17 Nov 2026 12:45, with a gap from 6 Jun 2026 22:45 to 2 Jul 2026 23:00. The column is named like UTC but the demand matches the workbook's local clock, including in June when Irish summer time is in force. I join on local time. Where two physical intervals share one local clock time, I leave CO2 blank. The mirror skips the repeated 01:00 labels on 25 Oct 2026 anyway.

38,680 of the joined intervals have a CO2 value, ending 31 Oct 2026 because that is where the workbook ends. Hours under 20% renewable share average 231 g/kWh. Hours at 60% or above average 131 g/kWh. Hourly correlation is -0.80.

Tonnes for a quarter hour are intensity (g/kWh) times demand (MW) times 0.25 / 1000.

## SNSP

Stored as a fraction in these workbooks (about 0.09 to 0.77). I multiply by 100. A value above 1.5 would already be a percent, and I would leave it. Average SNSP over the whole extract is 46.0%.

## Gold tables

Hourly buckets are UTC hours, so the autumn change does not collapse two hours into one. Daily and weekly buckets use the Irish local date. Weeks start on Monday. A full day has at least 92 intervals, which keeps the 23-hour spring day and drops a clipped edge. Windiest and calmest use average wind MW on those full days, and on weeks with at least 6 days.

## Commands

```bash
python scripts/run_pipeline.py
python scripts/run_pipeline.py --year 2024 --month 6
pytest -q
jupyter notebook notebooks/system_15min.ipynb
streamlit run streamlit_app/app.py
```

Supported by EirGrid Group Data.
