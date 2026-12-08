"""Hourly, daily and weekly summaries, plus the profiles I use in the write-up.

Energy is the 15-minute megawatt reading times a quarter of an hour.
Shares are energy shares. I use a window for the rolling day of demand
and for the windiest and calmest weeks.
"""

from __future__ import annotations

from pathlib import Path

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.window import Window

from eirgrid.paths import GOLD


def _energy(column: str, condition=None):
    value = F.col(column) * F.lit(0.25)
    if condition is not None:
        value = F.when(condition, value)
    return F.sum(value)


def _avg_mw(energy_col: str, intervals_col: str):
    hours = F.col(intervals_col) * F.lit(0.25)
    return F.when(hours > 0, F.col(energy_col) / hours)


def _count(condition):
    return F.sum(F.when(condition, F.lit(1)).otherwise(F.lit(0)))


def summarise(frame: DataFrame, period: F.Column, period_name: str) -> DataFrame:
    """Energy and shares on the slots where each input is actually present.

    A blank wind reading does not add zero megawatt hours, and it is not
    included in the demand used for the wind share. n_* is the count of
    valid slots.
    """
    mix = F.col("mix_complete")
    wind_ok = F.col("wind_mw").isNotNull() & F.col("demand_mw").isNotNull()
    solar_ok = F.col("solar_mw_corrected").isNotNull() & F.col("demand_mw").isNotNull()
    hydro_ok = F.col("hydro_mw").isNotNull() & F.col("demand_mw").isNotNull()
    battery_ok = F.col("battery_mw").isNotNull() & F.col("demand_mw").isNotNull()
    renewable_ok = (
        F.col("wind_mw").isNotNull()
        & F.col("solar_mw_corrected").isNotNull()
        & F.col("hydro_mw").isNotNull()
        & F.col("demand_mw").isNotNull()
    )
    grouped = frame.groupBy(period.alias(period_name)).agg(
        F.avg("demand_mw").alias("demand_avg_mw"),
        F.max("demand_mw").alias("demand_peak_mw"),
        _energy("demand_mw", F.col("demand_mw").isNotNull()).alias("demand_mwh"),
        _count(F.col("demand_mw").isNotNull()).alias("n_demand"),
        _energy("wind_mw", wind_ok).alias("wind_mwh"),
        _energy("demand_mw", wind_ok).alias("demand_mwh_for_wind"),
        _count(wind_ok).alias("n_wind"),
        _energy("solar_mw_corrected", solar_ok).alias("solar_mwh"),
        _energy("demand_mw", solar_ok).alias("demand_mwh_for_solar"),
        _count(solar_ok).alias("n_solar"),
        _energy("hydro_mw", hydro_ok).alias("hydro_mwh"),
        _energy("demand_mw", hydro_ok).alias("demand_mwh_for_hydro"),
        _count(hydro_ok).alias("n_hydro"),
        _energy("battery_mw", battery_ok).alias("battery_mwh"),
        _energy("demand_mw", battery_ok).alias("demand_mwh_for_battery"),
        _count(battery_ok).alias("n_battery"),
        F.sum(
            F.when(
                renewable_ok,
                (F.col("wind_mw") + F.col("solar_mw_corrected") + F.col("hydro_mw")) * F.lit(0.25),
            )
        ).alias("renewable_mwh"),
        _energy("demand_mw", renewable_ok).alias("demand_mwh_for_renewable"),
        _count(renewable_ok).alias("n_renewable"),
        _energy("interconnector_net_mw", mix).alias("interconnector_mwh"),
        _energy("conventional_mw", mix).alias("conventional_mwh"),
        _energy("demand_mw", mix).alias("demand_mwh_when_mix_complete"),
        F.count(F.lit(1)).alias("n_intervals"),
        _count(mix).alias("n_mix_complete"),
        _count(F.col("solar_was_negative")).alias("n_solar_negative"),
        F.avg("co2_g_per_kwh").alias("co2_avg_g_per_kwh"),
        F.max("co2_g_per_kwh").alias("co2_max_g_per_kwh"),
        F.sum("co2_tonnes").alias("co2_tonnes"),
        _count(F.col("co2_g_per_kwh").isNotNull()).alias("co2_readings"),
        F.avg("snsp").alias("snsp_avg"),
        _count(F.col("snsp").isNotNull()).alias("n_snsp"),
        F.min("ts_utc").alias("first_utc"),
        F.max("ts_utc").alias("last_utc"),
    )

    def ratio(numerator: str, denominator: str):
        return F.when(F.col(denominator) > 0, F.col(numerator) / F.col(denominator))

    grouped = (
        grouped.withColumn("wind_share", ratio("wind_mwh", "demand_mwh_for_wind"))
        .withColumn("solar_share", ratio("solar_mwh", "demand_mwh_for_solar"))
        .withColumn("hydro_share", ratio("hydro_mwh", "demand_mwh_for_hydro"))
        .withColumn("battery_share", ratio("battery_mwh", "demand_mwh_for_battery"))
        .withColumn("renewable_share", ratio("renewable_mwh", "demand_mwh_for_renewable"))
        .withColumn("interconnector_share", ratio("interconnector_mwh", "demand_mwh_when_mix_complete"))
        .withColumn("conventional_share", ratio("conventional_mwh", "demand_mwh_when_mix_complete"))
        .withColumn("wind_avg_mw", _avg_mw("wind_mwh", "n_wind"))
        .withColumn("solar_avg_mw", _avg_mw("solar_mwh", "n_solar"))
        .withColumn("hydro_avg_mw", _avg_mw("hydro_mwh", "n_hydro"))
        .withColumn("conventional_avg_mw", _avg_mw("conventional_mwh", "n_mix_complete"))
        .withColumn("interconnector_avg_mw", _avg_mw("interconnector_mwh", "n_mix_complete"))
        .withColumn("battery_avg_mw", _avg_mw("battery_mwh", "n_battery"))
        .withColumn(
            "mix_coverage",
            F.when(F.col("n_intervals") > 0, F.col("n_mix_complete") / F.col("n_intervals")),
        )
    )
    return grouped


def build_gold(frame: DataFrame) -> dict[str, DataFrame]:
    hourly = summarise(frame, F.date_trunc("hour", "ts_utc"), "period")
    rolling = Window.orderBy("period").rowsBetween(-23, 0)
    hourly = hourly.withColumn("demand_avg_24h_mw", F.avg("demand_avg_mw").over(rolling))

    # Irish local day and week, so the autumn extra hour stays on that day.
    daily = summarise(frame, F.to_date("ts_local"), "period")
    weekly = summarise(frame, F.date_trunc("week", "ts_local"), "period")
    weekly = weekly.withColumn("year", F.year("period"))
    windiest = Window.orderBy(F.desc("wind_mwh"))
    calmest = Window.orderBy(F.asc("wind_mwh"))
    windiest_in_year = Window.partitionBy("year").orderBy(F.desc("wind_mwh"))
    weekly = (
        weekly.withColumn("wind_rank", F.rank().over(windiest))
        .withColumn("calm_rank", F.rank().over(calmest))
        .withColumn("wind_rank_in_year", F.rank().over(windiest_in_year))
    )

    local_hour = F.hour("ts_local")
    profile_hour = (
        frame.groupBy(local_hour.alias("hour_local"))
        .agg(
            F.avg("demand_mw").alias("demand_avg_mw"),
            F.max("demand_mw").alias("demand_peak_mw"),
            F.avg("wind_share").alias("wind_share_avg"),
            F.avg("solar_share").alias("solar_share_avg"),
            F.avg("conventional_share").alias("conventional_share_avg"),
            F.count(F.lit(1)).alias("n_intervals"),
            _count(F.col("wind_share").isNotNull()).alias("n_wind_share"),
            _count(F.col("conventional_share").isNotNull()).alias("n_conventional_share"),
        )
        .orderBy("hour_local")
    )

    weekend = F.dayofweek("ts_local").isin(1, 7)
    wind_ok = F.col("wind_mw").isNotNull() & F.col("demand_mw").isNotNull()
    profile_week = frame.groupBy(weekend.alias("is_weekend")).agg(
        F.avg("demand_mw").alias("demand_avg_mw"),
        F.max("demand_mw").alias("demand_peak_mw"),
        _energy("demand_mw", wind_ok).alias("demand_mwh_for_wind"),
        _energy("wind_mw", wind_ok).alias("wind_mwh"),
        _count(wind_ok).alias("n_wind"),
        F.count(F.lit(1)).alias("n_intervals"),
    )
    profile_week = profile_week.withColumn(
        "wind_share",
        F.when(F.col("demand_mwh_for_wind") > 0, F.col("wind_mwh") / F.col("demand_mwh_for_wind")),
    )

    month = F.month("ts_local")
    season = (
        F.when(month.isin(12, 1, 2), F.lit("winter"))
        .when(month.isin(3, 4, 5), F.lit("spring"))
        .when(month.isin(6, 7, 8), F.lit("summer"))
        .otherwise(F.lit("autumn"))
    )
    renewable_ok = (
        F.col("wind_mw").isNotNull()
        & F.col("solar_mw_corrected").isNotNull()
        & F.col("hydro_mw").isNotNull()
        & F.col("demand_mw").isNotNull()
    )
    profile_season = frame.groupBy(season.alias("season")).agg(
        F.avg("demand_mw").alias("demand_avg_mw"),
        F.max("demand_mw").alias("demand_peak_mw"),
        _energy("demand_mw", renewable_ok).alias("demand_mwh_for_renewable"),
        _energy("wind_mw", renewable_ok).alias("wind_mwh"),
        _energy("solar_mw_corrected", renewable_ok).alias("solar_mwh"),
        _energy("hydro_mw", renewable_ok).alias("hydro_mwh"),
        _count(renewable_ok).alias("n_renewable"),
        F.count(F.lit(1)).alias("n_intervals"),
    )
    profile_season = profile_season.withColumn(
        "wind_share",
        F.when(F.col("demand_mwh_for_renewable") > 0, F.col("wind_mwh") / F.col("demand_mwh_for_renewable")),
    ).withColumn(
        "renewable_share",
        F.when(
            F.col("demand_mwh_for_renewable") > 0,
            (F.col("wind_mwh") + F.col("solar_mwh") + F.col("hydro_mwh")) / F.col("demand_mwh_for_renewable"),
        ),
    )

    yearly = summarise(frame, F.year("ts_local"), "year")
    solar_ok = F.col("solar_mw_corrected").isNotNull() & F.col("demand_mw").isNotNull()
    profile_solar = frame.groupBy(
        F.month("ts_local").isin(6, 7, 8).alias("is_summer"),
        F.hour("ts_local").between(10, 16).alias("is_daytime"),
    ).agg(
        _energy("solar_mw_corrected", solar_ok).alias("solar_mwh"),
        _energy("demand_mw", solar_ok).alias("demand_mwh_for_solar"),
        _count(solar_ok).alias("n_solar"),
        F.count(F.lit(1)).alias("n_intervals"),
    )
    profile_solar = profile_solar.withColumn(
        "solar_share",
        F.when(F.col("demand_mwh_for_solar") > 0, F.col("solar_mwh") / F.col("demand_mwh_for_solar")),
    )
    return {
        "hourly": hourly,
        "daily": daily,
        "weekly": weekly,
        "profile_hour": profile_hour,
        "profile_week": profile_week,
        "profile_season": profile_season,
        "yearly": yearly,
        "profile_solar": profile_solar,
    }


def _round_frame(frame: DataFrame) -> DataFrame:
    rounded = frame
    for field in frame.schema.fields:
        if field.dataType.simpleString() == "double":
            rounded = rounded.withColumn(field.name, F.round(F.col(field.name), 4))
    return rounded


def write_gold(tables: dict[str, DataFrame], dest: Path = GOLD) -> dict[str, Path]:
    dest.mkdir(parents=True, exist_ok=True)
    written = {}
    for name, frame in tables.items():
        path = dest / f"{name}.csv"
        pdf = _round_frame(frame).orderBy(frame.columns[0]).toPandas()
        pdf.to_csv(path, index=False)
        written[name] = path
        print(f"Gold {name}: {len(pdf)} rows -> {path}")
    return written
