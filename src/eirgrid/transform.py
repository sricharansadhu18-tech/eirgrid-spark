"""15-minute silver table and the hourly, daily and weekly gold tables.

System demand here is all-island demand from the workbook. That is the
electricity production required to meet national consumption, including
losses. It is not household consumption.

Conventional generation is the remainder of that demand after wind, solar,
hydro, batteries and the interconnector net flow. The workbook does not
split the remainder into gas, coal, peat or oil. The annual fuel-mix sheet
does, and I keep that as a separate yearly table.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pandas as pd
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.window import Window

from eirgrid.columns import META_INTS, META_STRINGS

INTERVAL_H = 0.25

# Positive battery MW is power onto the system (discharging). Positive
# interconnector MW is a net import. I checked both against the demand balance:
# the remainder stays positive across 2022-2026 with that reading of the signs.


def start_spark() -> SparkSession:
    os.environ["PYSPARK_PYTHON"] = sys.executable
    os.environ["PYSPARK_DRIVER_PYTHON"] = sys.executable
    spark = (
        SparkSession.builder.appName("eirgrid-15min")
        .master("local[2]")
        .config("spark.driver.memory", "2g")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.execution.arrow.pyspark.enabled", "true")
        .config("spark.sql.warehouse.dir", "/tmp/eirgrid-spark-warehouse")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def _present(frame: DataFrame, name: str) -> F.Column:
    if name in frame.columns:
        return F.col(name).cast("double")
    return F.lit(None).cast("double")


def read_bronze(spark: SparkSession, csv_dir: Path) -> DataFrame:
    files = sorted(str(path) for path in csv_dir.glob("*.csv"))
    if not files:
        raise RuntimeError(f"No bronze CSVs in {csv_dir}")
    frames = []
    for path in files:
        frames.append(spark.read.option("header", True).option("inferSchema", False).csv(path))
    frame = frames[0]
    for other in frames[1:]:
        frame = frame.unionByName(other, allowMissingColumns=True)

    for column in frame.columns:
        if column in META_STRINGS:
            continue
        if column in META_INTS:
            frame = frame.withColumn(column, F.col(column).cast("int"))
        else:
            frame = frame.withColumn(column, F.col(column).cast("double"))
    return frame


def _co2_frame(spark: SparkSession, co2_csv: Path | None) -> DataFrame | None:
    if co2_csv is None or not Path(co2_csv).exists():
        return None
    return (
        spark.read.option("header", True)
        .csv(str(co2_csv))
        .withColumn("ts_local", F.to_timestamp("ts_local", "yyyy-MM-dd HH:mm:ss"))
        .withColumn("co2_g_per_kwh", F.col("co2_g_per_kwh").cast("double"))
        .dropDuplicates(["ts_local"])
    )


def build_silver(bronze: DataFrame, co2: DataFrame | None = None) -> DataFrame:
    """One row per 15-minute interval, in UTC and in Irish local time."""
    frame = bronze.withColumn("ts_local", F.to_timestamp("datetime", "yyyy-MM-dd HH:mm:ss"))
    frame = frame.withColumn("gmt_offset_h", F.col("gmt_offset").cast("int"))
    # The DateTime column is Irish local time. I subtract the workbook's own
    # GMT offset, which separates the two 01:00 hours on the autumn change.
    frame = frame.withColumn("ts_utc", F.expr("timestampadd(HOUR, -gmt_offset_h, ts_local)"))
    frame = frame.where(F.col("ts_utc").isNotNull() & F.col("ts_local").isNotNull())

    # If the same UTC instant shows up in more than one file, I keep the
    # later file name so a reissued workbook wins.
    ranked = frame.withColumn(
        "_rank",
        F.row_number().over(Window.partitionBy("ts_utc").orderBy(F.col("source_file").desc())),
    )
    frame = ranked.where(F.col("_rank") == 1).drop("_rank")

    frame = frame.withColumn("demand_mw", _present(frame, "ai_demand"))
    frame = frame.withColumn("wind_mw", _present(frame, "ai_wind_generation"))
    frame = frame.withColumn("solar_mw_raw", _present(frame, "ai_solar_generation"))
    frame = frame.withColumn("hydro_mw", _present(frame, "ai_hydro"))
    frame = frame.withColumn("battery_mw_raw", _present(frame, "ai_batteries"))
    frame = frame.withColumn("ewic_mw", _present(frame, "ewic_i_c"))
    frame = frame.withColumn("moyle_mw", _present(frame, "moyle_i_c"))
    frame = frame.withColumn("greenlink_mw_raw", _present(frame, "greenlink_i_c"))
    frame = frame.withColumn("ie_ni_flow_mw", _present(frame, "inter_jurisdictional_flow"))
    frame = frame.withColumn("ireland_demand_mw", _present(frame, "ie_demand"))
    frame = frame.withColumn("ni_demand_mw", _present(frame, "ni_demand"))
    frame = frame.withColumn("ireland_wind_mw", _present(frame, "ie_wind_generation"))
    frame = frame.withColumn("ni_wind_mw", _present(frame, "ni_wind_generation"))
    frame = frame.withColumn("ireland_solar_mw_raw", _present(frame, "ie_solar_generation"))
    frame = frame.withColumn("ni_solar_mw_raw", _present(frame, "ni_solar_generation"))
    frame = frame.withColumn("ireland_hydro_mw", _present(frame, "ie_hydro"))
    frame = frame.withColumn("all_island_generation_mw", _present(frame, "ai_generation"))
    frame = frame.withColumn("snsp_fraction", _present(frame, "snsp"))
    frame = frame.withColumn(
        "battery_reported",
        F.coalesce(F.col("source_has_batteries"), F.lit(0)).cast("int"),
    )
    frame = frame.withColumn(
        "greenlink_reported",
        F.coalesce(F.col("source_has_greenlink"), F.lit(0)).cast("int"),
    )

    # Floor at the 15-minute reading. Doing it after an hourly average lets
    # a negative night value pull the whole hour down.
    def floor_solar(raw: str, dest: str) -> DataFrame:
        return frame.withColumn(
            dest,
            F.when(F.col(raw).isNull(), F.lit(None).cast("double")).otherwise(
                F.greatest(F.col(raw), F.lit(0.0))
            ),
        )

    frame = floor_solar("solar_mw_raw", "solar_mw")
    frame = floor_solar("ireland_solar_mw_raw", "ireland_solar_mw")
    frame = floor_solar("ni_solar_mw_raw", "ni_solar_mw")
    frame = frame.withColumn(
        "solar_was_negative",
        F.when(F.col("solar_mw_raw").isNull(), F.lit(None).cast("int")).otherwise(
            F.when(F.col("solar_mw_raw") < 0, F.lit(1)).otherwise(F.lit(0))
        ),
    )

    # Earlier files have no battery or Greenlink column. That is not a missing
    # reading, so the balance uses zero. A blank cell in a file that does
    # publish the column stays null and blocks the remainder.
    # Batteries and Greenlink are new series. Blank cells before the first real
    # value are the series not having started, so the balance uses zero and I
    # do not call that a missing reading. A blank after the first value is missing.
    # EWIC is different: it is blank for all of 2022 and I do not treat that as zero.
    started = frame.agg(
        F.min(F.when(F.col("battery_mw_raw").isNotNull(), F.col("ts_utc"))).alias("battery_start"),
        F.min(F.when(F.col("greenlink_mw_raw").isNotNull(), F.col("ts_utc"))).alias("greenlink_start"),
    ).first()

    def _in_series(reported: str, start) -> F.Column:
        if start is None:
            return F.lit(False)
        return (F.col(reported) == 1) & (F.col("ts_utc") >= F.lit(start))

    battery_in_series = _in_series("battery_reported", started["battery_start"])
    greenlink_in_series = _in_series("greenlink_reported", started["greenlink_start"])
    frame = frame.withColumn(
        "battery_balance_mw",
        F.when(~battery_in_series, F.lit(0.0)).otherwise(F.col("battery_mw_raw")),
    )
    frame = frame.withColumn(
        "greenlink_balance_mw",
        F.when(~greenlink_in_series, F.lit(0.0)).otherwise(F.col("greenlink_mw_raw")),
    )
    frame = frame.withColumn(
        "battery_mw",
        F.when(~battery_in_series, F.lit(None).cast("double")).otherwise(F.col("battery_mw_raw")),
    )
    frame = frame.withColumn(
        "greenlink_mw",
        F.when(~greenlink_in_series, F.lit(None).cast("double")).otherwise(F.col("greenlink_mw_raw")),
    )
    frame = frame.withColumn("_battery_in_series", battery_in_series.cast("int"))
    frame = frame.withColumn("_greenlink_in_series", greenlink_in_series.cast("int"))

    frame = frame.withColumn(
        "ic_net_mw",
        F.when(
            F.col("ewic_mw").isNull()
            | F.col("moyle_mw").isNull()
            | F.col("greenlink_balance_mw").isNull(),
            F.lit(None).cast("double"),
        ).otherwise(F.col("ewic_mw") + F.col("moyle_mw") + F.col("greenlink_balance_mw")),
    )
    frame = frame.withColumn("ic_import_mw", F.greatest(F.col("ic_net_mw"), F.lit(0.0)))
    frame = frame.withColumn("ic_export_mw", F.greatest(-F.col("ic_net_mw"), F.lit(0.0)))

    inputs = [
        "demand_mw",
        "wind_mw",
        "solar_mw",
        "hydro_mw",
        "battery_balance_mw",
        "ic_net_mw",
    ]
    ready = F.lit(True)
    for name in inputs:
        ready = ready & F.col(name).isNotNull()
    frame = frame.withColumn(
        "conventional_mw",
        F.when(
            ~ready,
            F.lit(None).cast("double"),
        ).otherwise(
            F.col("demand_mw")
            - F.col("wind_mw")
            - F.col("solar_mw")
            - F.col("hydro_mw")
            - F.col("battery_balance_mw")
            - F.col("ic_net_mw")
        ),
    )
    frame = frame.withColumn(
        "renewable_mw",
        F.when(
            F.col("wind_mw").isNull() | F.col("solar_mw").isNull() | F.col("hydro_mw").isNull(),
            F.lit(None).cast("double"),
        ).otherwise(F.col("wind_mw") + F.col("solar_mw") + F.col("hydro_mw")),
    )
    frame = frame.withColumn(
        "mix_complete",
        (
            F.col("conventional_mw").isNotNull()
            & F.col("demand_mw").isNotNull()
            & (F.col("demand_mw") != 0)
        ).cast("int"),
    )

    demand_ok = F.col("demand_mw").isNotNull() & (F.col("demand_mw") != 0)

    def share(name: str, ready: F.Column) -> F.Column:
        return F.when(~ready, F.lit(None).cast("double")).otherwise(F.col(name) / F.col("demand_mw"))

    # Wind, solar and hydro do not need the interconnector to be present.
    frame = (
        frame.withColumn("wind_share", share("wind_mw", demand_ok & F.col("wind_mw").isNotNull()))
        .withColumn("solar_share", share("solar_mw", demand_ok & F.col("solar_mw").isNotNull()))
        .withColumn("hydro_share", share("hydro_mw", demand_ok & F.col("hydro_mw").isNotNull()))
        .withColumn("renewable_share", share("renewable_mw", demand_ok & F.col("renewable_mw").isNotNull()))
        .withColumn("battery_share", share("battery_balance_mw", F.col("mix_complete") == 1))
        .withColumn("ic_net_share", share("ic_net_mw", F.col("mix_complete") == 1))
        .withColumn("conventional_share", share("conventional_mw", F.col("mix_complete") == 1))
    )
    frame = frame.withColumn(
        "share_sum",
        F.when(
            F.col("mix_complete") == 0,
            F.lit(None).cast("double"),
        ).otherwise(
            F.col("wind_share")
            + F.col("solar_share")
            + F.col("hydro_share")
            + F.col("battery_share")
            + F.col("ic_net_share")
            + F.col("conventional_share")
        ),
    )

    # SNSP in these workbooks is a fraction (about 0.1 to 0.8). A number
    # above 1.5 would already be a percent, so I leave that alone.
    frame = frame.withColumn(
        "snsp_pct",
        F.when(F.col("snsp_fraction").isNull(), F.lit(None).cast("double")).otherwise(
            F.when(F.col("snsp_fraction") > 1.5, F.col("snsp_fraction")).otherwise(
                F.col("snsp_fraction") * F.lit(100.0)
            )
        ),
    )

    frame = frame.withColumn("demand_missing", F.col("demand_mw").isNull().cast("int"))
    frame = frame.withColumn("wind_missing", F.col("wind_mw").isNull().cast("int"))
    frame = frame.withColumn("solar_missing", F.col("solar_mw_raw").isNull().cast("int"))
    frame = frame.withColumn("hydro_missing", F.col("hydro_mw").isNull().cast("int"))
    frame = frame.withColumn(
        "battery_missing",
        ((F.col("_battery_in_series") == 1) & F.col("battery_mw_raw").isNull()).cast("int"),
    )
    frame = frame.withColumn(
        "ic_missing",
        (
            F.col("ewic_mw").isNull()
            | F.col("moyle_mw").isNull()
            | ((F.col("_greenlink_in_series") == 1) & F.col("greenlink_mw_raw").isNull())
        ).cast("int"),
    )
    frame = frame.drop("_battery_in_series", "_greenlink_in_series")

    if co2 is None:
        frame = frame.withColumn("co2_g_per_kwh", F.lit(None).cast("double"))
        frame = frame.withColumn("co2_source", F.lit(None).cast("string"))
    else:
        local_counts = frame.groupBy("ts_local").agg(F.count("*").alias("_local_n"))
        frame = frame.join(local_counts, "ts_local", "left")
        joined = frame.join(co2.select("ts_local", "co2_g_per_kwh", "co2_source"), "ts_local", "left")
        # Two physical intervals can share one local clock time on the autumn
        # change. A single CO2 stamp cannot tell them apart, so I leave both blank.
        frame = joined.withColumn(
            "co2_g_per_kwh",
            F.when(F.col("_local_n") == 1, F.col("co2_g_per_kwh")).otherwise(F.lit(None).cast("double")),
        ).withColumn(
            "co2_source",
            F.when(F.col("_local_n") == 1, F.col("co2_source")).otherwise(F.lit(None).cast("string")),
        ).drop("_local_n")

    frame = frame.withColumn(
        "co2_tonnes",
        F.when(
            F.col("co2_g_per_kwh").isNull() | F.col("demand_mw").isNull(),
            F.lit(None).cast("double"),
        ).otherwise(F.col("co2_g_per_kwh") * F.col("demand_mw") * F.lit(INTERVAL_H) / F.lit(1000.0)),
    )
    frame = frame.withColumn("co2_missing", F.col("co2_g_per_kwh").isNull().cast("int"))

    frame = frame.withColumn("local_date", F.to_date("ts_local"))
    frame = frame.withColumn("local_hour", F.hour("ts_local"))
    # Spark numbers Sunday as 1 and Saturday as 7.
    frame = frame.withColumn(
        "is_weekend",
        F.when(F.dayofweek("ts_local").isin(1, 7), F.lit(1)).otherwise(F.lit(0)),
    )
    frame = frame.withColumn("year", F.year("ts_utc"))
    frame = frame.withColumn("month", F.month("ts_utc"))

    ordered = [
        "ts_utc",
        "ts_local",
        "gmt_offset_h",
        "year",
        "month",
        "local_date",
        "local_hour",
        "is_weekend",
        "demand_mw",
        "wind_mw",
        "solar_mw",
        "solar_mw_raw",
        "hydro_mw",
        "battery_mw",
        "battery_balance_mw",
        "ewic_mw",
        "moyle_mw",
        "greenlink_mw",
        "ic_net_mw",
        "ic_import_mw",
        "ic_export_mw",
        "conventional_mw",
        "renewable_mw",
        "ie_ni_flow_mw",
        "ireland_demand_mw",
        "ni_demand_mw",
        "ireland_wind_mw",
        "ni_wind_mw",
        "ireland_solar_mw",
        "ni_solar_mw",
        "ireland_hydro_mw",
        "all_island_generation_mw",
        "wind_share",
        "solar_share",
        "hydro_share",
        "battery_share",
        "ic_net_share",
        "conventional_share",
        "renewable_share",
        "share_sum",
        "snsp_fraction",
        "snsp_pct",
        "co2_g_per_kwh",
        "co2_tonnes",
        "co2_source",
        "solar_was_negative",
        "demand_missing",
        "wind_missing",
        "solar_missing",
        "hydro_missing",
        "battery_missing",
        "ic_missing",
        "co2_missing",
        "battery_reported",
        "greenlink_reported",
        "mix_complete",
        "source_file",
    ]
    return frame.select(*ordered)


def _period_agg() -> list:
    def mwh(column: str, alias: str) -> F.Column:
        return F.sum(F.col(column) * F.lit(INTERVAL_H)).alias(alias)

    return [
        F.count("*").alias("intervals"),
        F.sum("mix_complete").alias("complete_intervals"),
        F.avg("demand_mw").alias("demand_avg_mw"),
        F.max("demand_mw").alias("demand_peak_mw"),
        F.min("demand_mw").alias("demand_min_mw"),
        mwh("demand_mw", "demand_mwh"),
        F.avg("wind_mw").alias("wind_avg_mw"),
        F.max("wind_mw").alias("wind_peak_mw"),
        mwh("wind_mw", "wind_mwh"),
        F.avg("solar_mw").alias("solar_avg_mw"),
        mwh("solar_mw", "solar_mwh"),
        F.avg("hydro_mw").alias("hydro_avg_mw"),
        mwh("hydro_mw", "hydro_mwh"),
        F.avg("battery_mw").alias("battery_avg_mw"),
        mwh("battery_balance_mw", "battery_mwh"),
        F.avg("ic_net_mw").alias("ic_net_avg_mw"),
        mwh("ic_net_mw", "ic_net_mwh"),
        mwh("ic_import_mw", "ic_import_mwh"),
        mwh("ic_export_mw", "ic_export_mwh"),
        F.avg("conventional_mw").alias("conventional_avg_mw"),
        mwh("conventional_mw", "conventional_mwh"),
        mwh("renewable_mw", "renewable_mwh"),
        F.avg("snsp_pct").alias("snsp_avg_pct"),
        F.max("snsp_pct").alias("snsp_max_pct"),
        F.avg("co2_g_per_kwh").alias("co2_avg_g_per_kwh"),
        F.max("co2_g_per_kwh").alias("co2_max_g_per_kwh"),
        F.sum("co2_tonnes").alias("co2_tonnes"),
        F.sum(F.when(F.col("co2_g_per_kwh").isNotNull(), F.lit(1)).otherwise(F.lit(0))).alias(
            "co2_intervals"
        ),
    ]


def _add_shares(frame: DataFrame) -> DataFrame:
    # Wind, solar, hydro and the renewable total are known even when EWIC is blank.
    # The other shares need a complete mix, or they would not add back to demand.
    always = [
        ("wind_share", "wind_mwh"),
        ("solar_share", "solar_mwh"),
        ("hydro_share", "hydro_mwh"),
        ("renewable_share", "renewable_mwh"),
    ]
    only_complete = [
        ("battery_share", "battery_mwh"),
        ("ic_net_share", "ic_net_mwh"),
        ("conventional_share", "conventional_mwh"),
    ]
    full = F.col("complete_intervals") == F.col("intervals")
    usable = F.col("demand_mwh").isNotNull() & (F.col("demand_mwh") != 0)

    def _ratio(column: str, extra: F.Column | None = None) -> F.Column:
        gate = usable if extra is None else usable & extra
        return F.when(~gate, F.lit(None).cast("double")).otherwise(F.col(column) / F.col("demand_mwh"))

    for alias, column in always:
        frame = frame.withColumn(alias, _ratio(column))
    for alias, column in only_complete:
        frame = frame.withColumn(alias, _ratio(column, full))
    frame = frame.withColumn(
        "share_sum",
        F.when(
            ~full,
            F.lit(None).cast("double"),
        ).otherwise(
            F.col("wind_share")
            + F.col("solar_share")
            + F.col("hydro_share")
            + F.col("battery_share")
            + F.col("ic_net_share")
            + F.col("conventional_share")
        ),
    )
    return frame


def build_gold(silver: DataFrame) -> dict[str, DataFrame]:
    """Hourly, daily and weekly summaries.

    Demand, wind, solar and hydro use every row that has a value. Conventional
    generation and the interconnector net are null when the mix is incomplete,
    which is the whole of 2022 because EWIC is blank in the workbook.
    """
    base = silver.withColumn("hour_utc", F.date_trunc("hour", "ts_utc"))
    base = base.withColumn("hour_local", F.date_trunc("hour", "ts_local"))
    base = base.withColumn("week_start", F.to_date(F.date_trunc("week", "ts_local")))

    hourly = base.groupBy(
        "hour_utc", "hour_local", "local_date", "local_hour", "is_weekend", "year", "month"
    ).agg(*_period_agg())
    hourly = _add_shares(hourly)

    # Group by the Irish local date only. The UTC month would split the first
    # hour of a summer day into the previous month.
    daily = base.groupBy("local_date").agg(*_period_agg())
    daily = daily.withColumn("year", F.year("local_date")).withColumn("month", F.month("local_date"))
    daily = daily.withColumn(
        "is_weekend",
        F.when(F.dayofweek("local_date").isin(1, 7), F.lit(1)).otherwise(F.lit(0)),
    )
    daily = _add_shares(daily)

    weekly = base.groupBy("week_start").agg(
        *_period_agg(),
        F.countDistinct("local_date").alias("days"),
    )
    weekly = weekly.withColumn("year", F.year("week_start"))
    weekly = _add_shares(weekly)
    return {"hourly": hourly, "daily": daily, "weekly": weekly}


def write_silver(silver: DataFrame, dest: Path) -> None:
    if dest.exists():
        # A fresh run replaces the table. A partial year filter does too.
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    (
        silver.repartition("year", "month")
        .write.mode("overwrite")
        .partitionBy("year", "month")
        .parquet(str(dest))
    )


def write_gold_csv(frame: DataFrame, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    pandas_frame = frame.toPandas()
    for column in ("local_date", "week_start"):
        if column in pandas_frame.columns:
            pandas_frame[column] = pd.to_datetime(pandas_frame[column]).dt.strftime("%Y-%m-%d")
    for column in pandas_frame.columns:
        if str(pandas_frame[column].dtype).startswith("datetime64"):
            pandas_frame[column] = pandas_frame[column].dt.strftime("%Y-%m-%d %H:%M:%S")
    float_cols = list(pandas_frame.select_dtypes(include="float").columns)
    if float_cols:
        pandas_frame[float_cols] = pandas_frame[float_cols].round(4)
    pandas_frame = pandas_frame.sort_values(pandas_frame.columns[0])
    pandas_frame.to_csv(dest, index=False)
    print(f"Wrote {dest} ({len(pandas_frame)} rows)")


def _as_text(value) -> str | None:
    if value is None:
        return None
    return str(value)[:19]


def silver_facts(silver: DataFrame) -> dict:
    """A few totals I need for the notes. This does not fill any missing values."""
    complete = silver.where(F.col("mix_complete") == 1)
    totals = silver.agg(
        F.count("*").alias("rows"),
        F.sum("mix_complete").alias("complete_rows"),
        F.sum("solar_was_negative").alias("solar_negative_rows"),
        F.sum(F.when(F.col("co2_g_per_kwh").isNotNull(), F.lit(1)).otherwise(F.lit(0))).alias("co2_rows"),
        F.min("ts_local").alias("start_local"),
        F.max("ts_local").alias("end_local"),
        F.min(F.when(F.col("co2_g_per_kwh").isNotNull(), F.col("ts_local"))).alias("co2_start_local"),
        F.max(F.when(F.col("co2_g_per_kwh").isNotNull(), F.col("ts_local"))).alias("co2_end_local"),
    ).first()
    gap = complete.agg(
        F.avg(F.col("all_island_generation_mw") + F.col("ic_net_mw") - F.col("demand_mw")).alias("balance_gap_mw"),
        F.min("conventional_mw").alias("conventional_min_mw"),
    ).first()
    levels = silver.agg(
        F.avg("snsp_pct").alias("snsp_avg_pct"),
        F.avg("battery_mw").alias("battery_avg_when_reported_mw"),
        F.avg("greenlink_mw").alias("greenlink_avg_when_reported_mw"),
    ).first()
    peak = (
        silver.where(F.col("demand_mw").isNotNull())
        .orderBy(F.desc("demand_mw"), F.col("ts_utc"))
        .first()
    )
    return {
        "rows": int(totals["rows"] or 0),
        "complete_rows": int(totals["complete_rows"] or 0),
        "solar_negative_rows": int(totals["solar_negative_rows"] or 0),
        "co2_rows": int(totals["co2_rows"] or 0),
        "start_local": _as_text(totals["start_local"]),
        "end_local": _as_text(totals["end_local"]),
        "co2_start_local": _as_text(totals["co2_start_local"]),
        "co2_end_local": _as_text(totals["co2_end_local"]),
        "balance_gap_mw": None if gap["balance_gap_mw"] is None else float(gap["balance_gap_mw"]),
        "conventional_min_mw": None
        if gap["conventional_min_mw"] is None
        else float(gap["conventional_min_mw"]),
        "snsp_avg_pct": None if levels["snsp_avg_pct"] is None else float(levels["snsp_avg_pct"]),
        "battery_avg_when_reported_mw": None
        if levels["battery_avg_when_reported_mw"] is None
        else float(levels["battery_avg_when_reported_mw"]),
        "greenlink_avg_when_reported_mw": None
        if levels["greenlink_avg_when_reported_mw"] is None
        else float(levels["greenlink_avg_when_reported_mw"]),
        "peak_demand_mw": None if peak is None else float(peak["demand_mw"]),
        "peak_demand_local": None if peak is None else _as_text(peak["ts_local"]),
        "peak_wind_mw": None if peak is None else float(peak["wind_mw"]),
        "peak_renewable_share": None if peak is None else float(peak["renewable_share"]),
    }
