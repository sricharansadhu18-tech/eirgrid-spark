"""The two handling rules I can check without the full history download."""

from datetime import datetime
from pathlib import Path

from openpyxl import Workbook

from eirgrid.bronze import workbook_to_csv
from eirgrid.fossil import fossil_shares
from eirgrid.gold import build_gold
from eirgrid.silver import build_silver, write_silver
from eirgrid.storage import write_bytes_new

HEADER = (
    "datetime,gmt_offset,ai_demand,ai_wind_generation,ai_solar_generation,"
    "ai_hydro,ai_batteries,moyle_i_c,ewic_i_c,greenlink_i_c,snsp"
)


def write_rows(path: Path, rows: list[str], header: str = HEADER) -> Path:
    path.write_text(header + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


def test_existing_raw_bytes_are_left_alone(tmp_path: Path):
    path = tmp_path / "System-Data.xlsx"
    path.write_bytes(b"original-workbook")
    wrote = write_bytes_new(path, b"replacement")
    assert wrote is False
    assert path.read_bytes() == b"original-workbook"


def test_bronze_csv_and_workbook_are_not_rewritten(tmp_path: Path):
    workbook = tmp_path / "sample.xlsx"
    book = Workbook()
    sheet = book.active
    sheet.append(["DateTime", "GMT Offset", "AI Demand"])
    sheet.append([datetime(2024, 1, 1, 0, 0), 0, 100])
    book.save(workbook)
    before = workbook.read_bytes()

    dest = tmp_path / "bronze"
    out = workbook_to_csv(workbook, dest)
    out.write_text("sentinel,do,not,replace\n", encoding="utf-8")
    again = workbook_to_csv(workbook, dest)

    assert again.read_text(encoding="utf-8").startswith("sentinel")
    assert workbook.read_bytes() == before


def test_local_time_uses_the_gmt_offset_including_both_clock_changes(spark, tmp_path: Path):
    path = write_rows(
        tmp_path / "dst.csv",
        [
            # Spring 2024: 01:00 Irish time does not exist. 00:00 is GMT, 02:00 is IST.
            "2024-03-31 00:00:00,0,1000,100,0,10,5,1,1,1,0.2",
            "2024-03-31 02:00:00,1,1000,100,0,10,5,1,1,1,0.2",
            # Autumn 2024: 01:00 happens twice.
            "2024-10-27 01:00:00,1,1100,100,0,10,5,1,1,1,0.2",
            "2024-10-27 01:00:00,0,1200,100,0,10,5,1,1,1,0.2",
        ],
    )
    rows = build_silver(spark, [path]).orderBy("ts_utc").collect()
    stamps = [(row.ts_local.strftime("%Y-%m-%d %H:%M"), row.gmt_offset_h, row.ts_utc.strftime("%Y-%m-%d %H:%M"), row.demand_mw) for row in rows]
    assert stamps == [
        ("2024-03-31 00:00", 0, "2024-03-31 00:00", 1000.0),
        ("2024-03-31 02:00", 1, "2024-03-31 01:00", 1000.0),
        ("2024-10-27 01:00", 1, "2024-10-27 00:00", 1100.0),
        ("2024-10-27 01:00", 0, "2024-10-27 01:00", 1200.0),
    ]


def test_missing_inputs_stay_null_and_negative_solar_is_not_a_filled_zero(spark, tmp_path: Path):
    path = write_rows(
        tmp_path / "mix.csv",
        [
            # Complete slot. Solar meter reads -40. Corrected value is 0. Raw stays -40.
            "2025-06-15 12:00:00,1,1000,400,-40,50,20,30,40,10,0.5",
            # Battery cell is blank. Remainder must stay blank, not treat the battery as 0.
            "2025-06-15 12:15:00,1,1000,400,10,50,,30,40,10,0.5",
            # Solar cell is blank. It must not become 0.
            "2025-06-15 12:30:00,1,1000,400,,50,20,30,40,10,0.5",
            # 2022: EWIC and Greenlink were not in the published cells. Net stays blank.
            "2022-06-15 12:00:00,1,1000,400,0,50,,80,,,0.4",
        ],
    )
    frame = build_silver(spark, [path]).orderBy("ts_utc")
    rows = {row.ts_local.strftime("%Y-%m-%d %H:%M"): row for row in frame.collect()}

    complete = rows["2025-06-15 12:00"]
    assert complete.solar_mw_measured == -40.0
    assert bool(complete.solar_was_negative) is True
    assert complete.solar_mw_corrected == 0.0
    assert complete.interconnector_net_mw == 80.0
    assert complete.conventional_mw == 450.0
    assert abs(complete.share_sum - 1.0) < 1e-6

    missing_battery = rows["2025-06-15 12:15"]
    assert missing_battery.battery_mw is None
    assert missing_battery.battery_missing is True
    assert missing_battery.conventional_mw is None
    assert missing_battery.share_sum is None

    missing_solar = rows["2025-06-15 12:30"]
    assert missing_solar.solar_mw_measured is None
    assert missing_solar.solar_mw_corrected is None
    assert missing_solar.solar_share is None
    assert missing_solar.conventional_mw is None

    early = rows["2022-06-15 12:00"]
    assert early.ewic_mw is None
    assert early.greenlink_mw is None
    assert early.interconnector_net_mw is None
    assert early.conventional_mw is None
    assert early.ewic_not_published is True


def test_hourly_share_ignores_a_blank_instead_of_counting_it_as_zero(spark, tmp_path: Path):
    path = write_rows(
        tmp_path / "hour.csv",
        [
            "2025-07-01 13:00:00,1,1000,100,0,10,5,1,1,1,0.2",
            "2025-07-01 13:15:00,1,1000,,0,10,5,1,1,1,0.2",
        ],
    )
    silver = build_silver(spark, [path])
    hourly = build_gold(silver)["hourly"].collect()[0]
    assert hourly.n_wind == 1
    assert hourly.wind_mwh == 25.0
    assert hourly.demand_mwh_for_wind == 250.0
    assert abs(hourly.wind_share - 0.1) < 1e-9


def test_negative_solar_is_floored_before_the_hourly_mean(spark, tmp_path: Path):
    path = write_rows(
        tmp_path / "solar.csv",
        [
            "2025-07-01 13:00:00,1,1000,100,-40,10,5,1,1,1,0.2",
            "2025-07-01 13:15:00,1,1000,100,20,10,5,1,1,1,0.2",
        ],
    )
    silver = build_silver(spark, [path])
    hourly = build_gold(silver)["hourly"].collect()[0]
    # Mean of the corrected 15-minute values is 10. Flooring after the mean would give 0.
    assert hourly.solar_avg_mw == 10.0
    assert hourly.n_solar_negative == 1


def test_yearly_files_with_different_columns_keep_missing_as_null(spark, tmp_path: Path):
    early_header = (
        "datetime,gmt_offset,ai_demand,ai_wind_generation,ai_solar_generation,"
        "ai_hydro,moyle_i_c,snsp"
    )
    early = write_rows(
        tmp_path / "early.csv",
        ["2022-01-01 00:00:00,0,1000,500,0,40,10,0.3"],
        header=early_header,
    )
    later = write_rows(
        tmp_path / "later.csv",
        ["2025-02-01 00:00:00,0,1000,500,0,40,5,10,20,30,0.3"],
    )
    frame = build_silver(spark, [early, later])
    by_year = {row.ts_local.year: row for row in frame.collect()}
    assert by_year[2022].battery_mw is None
    assert by_year[2022].ewic_mw is None
    assert by_year[2022].greenlink_mw is None
    assert by_year[2022].conventional_mw is None
    assert by_year[2025].battery_mw == 5.0
    assert by_year[2025].interconnector_net_mw == 60.0
    assert by_year[2025].mix_complete is True


def test_derived_table_is_not_written_into_bronze(spark, tmp_path: Path):
    path = write_rows(
        tmp_path / "one.csv",
        ["2025-02-01 00:00:00,0,1000,500,0,40,5,10,20,30,0.3"],
    )
    frame = build_silver(spark, [path])
    try:
        write_silver(frame, tmp_path / "bronze" / "system_15min")
    except ValueError as error:
        assert "bronze" in str(error)
    else:
        raise AssertionError("write_silver should refuse a bronze path")


def test_fossil_share_drops_a_blank_fuel_instead_of_zeroing_it(tmp_path: Path):
    path = tmp_path / "fossil.csv"
    path.write_text(
        "ts_utc,gas_mw,coal_mw,peat_mw,oil_mw\n"
        "2024-01-01 00:00:00,100,0,0,0\n"
        "2024-01-01 00:30:00,100,,0,0\n",
        encoding="utf-8",
    )
    summary = fossil_shares(path)
    assert summary["rows_with_all_fuels"] == 1
    assert summary["rows_dropped_as_incomplete"] == 1
    # The blank coal row is not counted as zero coal. The complete row is 100% gas.
    assert summary["share_of_fossil"]["gas"] == 1.0
    assert summary["energy_mwh"]["gas"] == 50.0
