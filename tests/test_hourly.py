from pathlib import Path

from eirgrid.transform import hourly_grid, start_spark


def test_hourly_average_joins_weather(tmp_path: Path):
    grid = tmp_path / "grid.csv"
    grid.write_text(
        "\n".join(
            [
                "ts_utc,series,region,value,unit,fetch_id",
                "2026-11-01T00:00:00Z,wind,ROI,100,MW,1",
                "2026-11-01T00:15:00Z,wind,ROI,300,MW,1",
                "2026-11-01T00:00:00Z,solar,ROI,-1,MW,1",
                "2026-11-01T00:15:00Z,solar,ROI,-1,MW,1",
                "2026-11-01T00:00:00Z,demand,ROI,1000,MW,1",
                "2026-11-01T00:15:00Z,demand,ROI,1100,MW,1",
                "2026-11-01T00:00:00Z,co2,ALL,200,gCO2/kWh,1",
                "2026-11-01T00:15:00Z,co2,ALL,220,gCO2/kWh,1",
                "2026-11-01T00:00:00Z,wind,NI,999,MW,1",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    weather = tmp_path / "weather.csv"
    weather.write_text(
        "hour,temperature_c,wind_speed_kmh,shortwave_wm2,cloud_cover\n"
        "2026-11-01 00:00:00,8.0,20.0,0.0,90.0\n",
        encoding="utf-8",
    )
    spark = start_spark()
    try:
        row = hourly_grid(spark, grid, weather).collect()[0]
    finally:
        spark.stop()

    assert row.wind_mw == 200.0
    assert row.solar_mw == 0.0
    assert row.demand_mw == 1050.0
    assert row.co2_g_per_kwh == 210.0
    assert row.wind_speed_kmh == 20.0
    assert row.renewable_mw == 200.0
    assert row.other_mw == 850.0
    # 210 g/kWh * 1050 MW / 1000 = 220.5 tonnes
    assert row.co2_tonnes_est == 220.5
