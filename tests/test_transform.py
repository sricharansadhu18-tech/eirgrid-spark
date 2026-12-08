from datetime import datetime

from pyspark.sql import functions as F

from eirgrid.transform import build_gold, build_silver


def _base(**overrides):
    row = {
        "datetime": "2024-01-03 12:00:00",
        "gmt_offset": 0,
        "source_file": "test.xlsx",
        "source_has_batteries": 0,
        "source_has_greenlink": 0,
        "ai_demand": 1000.0,
        "ai_wind_generation": 400.0,
        "ai_solar_generation": 0.0,
        "ai_hydro": 50.0,
        "ewic_i_c": 30.0,
        "moyle_i_c": -80.0,
        "snsp": 0.4,
        "ai_generation": 900.0,
        "ie_demand": 800.0,
        "ni_demand": 200.0,
        "ie_wind_generation": 300.0,
        "ni_wind_generation": 100.0,
        "ie_solar_generation": 0.0,
        "ni_solar_generation": 0.0,
        "ie_hydro": 50.0,
        "inter_jurisdictional_flow": 10.0,
    }
    row.update(overrides)
    return row


def _frame(spark, rows):
    return spark.createDataFrame(rows)


def test_local_time_uses_the_gmt_offset(spark):
    rows = [
        _base(datetime="2026-07-01 12:00:00", gmt_offset=1),
        _base(datetime="2026-01-15 00:30:00", gmt_offset=0),
        _base(datetime="2026-10-25 01:00:00", gmt_offset=1, ai_demand=1100.0, source_file="autumn.xlsx"),
        _base(datetime="2026-10-25 01:00:00", gmt_offset=0, ai_demand=1200.0, source_file="autumn.xlsx"),
    ]
    got = {row.demand_mw: row.ts_utc for row in build_silver(_frame(spark, rows)).collect()}
    assert got[1000.0] in {datetime(2026, 7, 1, 11, 0), datetime(2026, 1, 15, 0, 30)}
    # The July row and the January row both have demand 1000, so key them by local time.
    by_local = {
        row.ts_local.replace(tzinfo=None): row.ts_utc.replace(tzinfo=None)
        for row in build_silver(_frame(spark, rows)).collect()
    }
    assert by_local[datetime(2026, 7, 1, 12, 0)] == datetime(2026, 7, 1, 11, 0)
    assert by_local[datetime(2026, 1, 15, 0, 30)] == datetime(2026, 1, 15, 0, 30)
    autumn = [
        row
        for row in build_silver(_frame(spark, rows)).collect()
        if row.ts_local.replace(tzinfo=None) == datetime(2026, 10, 25, 1, 0)
    ]
    assert len(autumn) == 2
    utc_hours = sorted(row.ts_utc.replace(tzinfo=None) for row in autumn)
    assert utc_hours == [datetime(2026, 10, 25, 0, 0), datetime(2026, 10, 25, 1, 0)]


def test_duplicate_utc_keeps_the_later_file_name(spark):
    rows = [
        _base(source_file="a.xlsx", ai_wind_generation=111.0),
        _base(source_file="z.xlsx", ai_wind_generation=222.0),
    ]
    out = build_silver(_frame(spark, rows)).collect()
    assert len(out) == 1
    assert out[0].wind_mw == 222.0
    assert out[0].source_file == "z.xlsx"


def test_shares_sum_to_one_and_negative_solar_is_floored(spark):
    rows = [_base(ai_solar_generation=-38.0)]
    row = build_silver(_frame(spark, rows)).collect()[0]
    assert row.solar_mw_raw == -38.0
    assert row.solar_mw == 0.0
    assert row.solar_was_negative == 1
    # 1000 - 400 - 0 - 50 - 0 - (30 - 80) = 600
    assert row.ic_net_mw == -50.0
    assert row.conventional_mw == 600.0
    assert abs(row.wind_share - 0.4) < 1e-9
    assert row.solar_share == 0.0
    assert abs(row.hydro_share - 0.05) < 1e-9
    assert row.battery_share == 0.0
    assert abs(row.ic_net_share + 0.05) < 1e-9
    assert abs(row.conventional_share - 0.6) < 1e-9
    assert abs(row.share_sum - 1.0) < 1e-9
    assert row.battery_mw is None
    assert row.battery_missing == 0
    assert row.snsp_pct == 40.0
    assert row.co2_g_per_kwh is None
    assert row.co2_tonnes is None
    assert row.co2_missing == 1


def test_missing_hydro_is_not_filled_with_zero(spark):
    # A second row with a real hydro value lets Spark type the column as double.
    rows = [
        _base(ai_hydro=None, datetime="2024-01-03 12:00:00"),
        _base(ai_hydro=1.0, datetime="2024-01-03 12:15:00"),
    ]
    got = build_silver(_frame(spark, rows)).collect()
    row = [item for item in got if item.ts_local.minute == 0][0]
    assert row.hydro_mw is None
    assert row.hydro_missing == 1
    assert row.conventional_mw is None
    assert row.mix_complete == 0
    assert row.hydro_share is None
    assert row.share_sum is None
    assert abs(row.wind_share - 0.4) < 1e-9


def test_battery_blank_before_the_series_starts_does_not_block_the_mix(spark):
    rows = [
        _base(source_has_batteries=1, ai_batteries=None, datetime="2024-01-03 12:00:00"),
        _base(source_has_batteries=1, ai_batteries=5.0, datetime="2024-06-24 15:00:00"),
    ]
    got = {row.ts_local.month: row for row in build_silver(_frame(spark, rows)).collect()}
    early = got[1]
    assert early.battery_mw is None
    assert early.battery_missing == 0
    assert early.battery_balance_mw == 0.0
    assert early.mix_complete == 1
    assert early.share_sum is not None and abs(early.share_sum - 1) < 1e-9


def test_battery_blank_after_the_series_starts_blocks_the_mix(spark):
    rows = [
        _base(source_has_batteries=1, ai_batteries=5.0, datetime="2024-06-24 15:00:00"),
        _base(source_has_batteries=1, ai_batteries=None, datetime="2024-06-24 15:15:00"),
    ]
    got = build_silver(_frame(spark, rows)).collect()
    hole = [item for item in got if item.ts_local.minute == 15][0]
    assert hole.battery_missing == 1
    assert hole.mix_complete == 0
    assert hole.conventional_mw is None


def test_blank_ewic_is_not_treated_as_zero(spark):
    rows = [
        _base(ewic_i_c=None, datetime="2022-06-01 12:00:00"),
        _base(ewic_i_c=10.0, datetime="2023-01-01 00:00:00"),
    ]
    got = {row.ts_local.year: row for row in build_silver(_frame(spark, rows)).collect()}
    assert got[2022].ic_missing == 1
    assert got[2022].ic_net_mw is None
    assert got[2022].conventional_mw is None
    assert got[2022].mix_complete == 0
    assert got[2023].mix_complete == 1
    assert got[2023].ic_net_mw == 10.0 - 80.0


def test_greenlink_is_in_the_net_when_the_file_has_it(spark):
    rows = [_base(source_has_greenlink=1, greenlink_i_c=25.0, ewic_i_c=0.0, moyle_i_c=0.0)]
    row = build_silver(_frame(spark, rows)).collect()[0]
    assert row.greenlink_mw == 25.0
    assert row.ic_net_mw == 25.0
    assert abs(row.share_sum - 1.0) < 1e-9


def test_hourly_average_floors_solar_first(spark):
    stamps = [
        "2024-06-01 00:00:00",
        "2024-06-01 00:15:00",
        "2024-06-01 00:30:00",
        "2024-06-01 00:45:00",
    ]
    solar = [-38.0, -10.0, 20.0, 40.0]
    rows = [
        _base(datetime=stamp, gmt_offset=1, ai_solar_generation=value, ewic_i_c=0.0, moyle_i_c=0.0)
        for stamp, value in zip(stamps, solar)
    ]
    silver = build_silver(_frame(spark, rows))
    floored = sorted(row.solar_mw for row in silver.collect())
    assert floored == [0.0, 0.0, 20.0, 40.0]
    hour = build_gold(silver)["hourly"].collect()[0]
    # Mean of the floored quarters is 15. Mean of the raw quarters is 3.
    assert hour.solar_avg_mw == 15.0
    assert hour.solar_mwh == 15.0
    assert abs(hour.share_sum - 1.0) < 1e-9


def test_co2_joins_on_local_time_and_skips_the_ambiguous_hour(spark):
    rows = [
        _base(datetime="2024-01-03 12:00:00"),
        _base(datetime="2026-10-25 01:00:00", gmt_offset=1, ai_demand=1100.0),
        _base(datetime="2026-10-25 01:00:00", gmt_offset=0, ai_demand=1200.0),
    ]
    co2 = spark.createDataFrame(
        [
            (datetime(2024, 1, 3, 12, 0), 200.0, "solas33_dashboard_mirror"),
            (datetime(2026, 10, 25, 1, 0), 180.0, "solas33_dashboard_mirror"),
        ],
        ["ts_local", "co2_g_per_kwh", "co2_source"],
    )
    out = build_silver(_frame(spark, rows), co2)
    daytime = out.where(F.col("demand_mw") == 1000).collect()[0]
    assert daytime.co2_g_per_kwh == 200.0
    # 200 g/kWh * 1000 MW * 0.25 h / 1000 = 50 tonnes
    assert daytime.co2_tonnes == 50.0
    ambiguous = out.where(F.col("demand_mw") != 1000).collect()
    assert len(ambiguous) == 2
    assert all(row.co2_g_per_kwh is None for row in ambiguous)


def test_snsp_percent_values_are_left_alone(spark):
    row = build_silver(_frame(spark, [_base(snsp=75.0)])).collect()[0]
    assert row.snsp_pct == 75.0


def test_week_starts_on_monday_and_weekend_flag(spark):
    rows = [
        _base(datetime="2024-01-03 12:00:00"),  # Wednesday
        _base(datetime="2024-01-06 12:00:00"),  # Saturday
        _base(datetime="2024-01-07 12:00:00"),  # Sunday
        _base(datetime="2024-01-08 00:15:00"),  # Monday
    ]
    silver = build_silver(_frame(spark, rows))
    weekend = {
        row.ts_local.replace(tzinfo=None).day: row.is_weekend for row in silver.collect()
    }
    assert weekend[3] == 0
    assert weekend[6] == 1
    assert weekend[7] == 1
    weeks = {row.week_start.isoformat(): row.days for row in build_gold(silver)["weekly"].collect()}
    assert weeks["2024-01-01"] == 3
    assert weeks["2024-01-08"] == 1
