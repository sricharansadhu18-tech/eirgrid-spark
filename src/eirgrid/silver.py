"""Merge the yearly workbooks into one 15-minute table.

Bronze stays as published. Here I align the columns, turn Irish local time
into UTC with the GMT Offset column, drop duplicate instants, and floor
negative solar before any later average. Missing numbers stay missing.
"""

from __future__ import annotations

from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from eirgrid.columns import (
    BATTERY_FROM,
    EWIC_FROM,
    GREENLINK_FROM,
    OPTIONAL,
    REQUIRED,
    clean_name,
)
from eirgrid.paths import SILVER


def _read_csv(spark: SparkSession, path: Path) -> DataFrame:
    frame = spark.read.option("header", True).option("inferSchema", False).csv(str(path))
    renamed = [clean_name(column) for column in frame.columns]
    frame = frame.toDF(*renamed)
    if "source_file" not in frame.columns:
        frame = frame.withColumn("source_file", F.lit(path.name))
    return frame


def read_bronze(spark: SparkSession, csv_paths: list[Path]) -> DataFrame:
    if not csv_paths:
        raise ValueError("No bronze CSV files to read.")
    frames = [_read_csv(spark, path) for path in csv_paths]
    merged = frames[0]
    for other in frames[1:]:
        merged = merged.unionByName(other, allowMissingColumns=True)
    return merged


def _as_double(frame: DataFrame, column: str) -> DataFrame:
    if column not in frame.columns:
        return frame.withColumn(column, F.lit(None).cast("double"))
    # A blank cell must stay null. Casting the string "null" or "" to double is null.
    return frame.withColumn(column, F.col(column).cast("double"))


def with_timestamps(frame: DataFrame) -> DataFrame:
    """Irish clock time in ts_local, UTC instant in ts_utc.

    The session timezone is UTC, so the timestamp I parse is the clock
    reading itself. Subtracting GMT Offset hours gives the UTC instant.
    On the autumn change the same local hour appears twice, with offset 1
    and then offset 0, and the two instants stay distinct.
    """
    local = F.to_timestamp("datetime", "yyyy-MM-dd HH:mm:ss")
    offset = F.col("gmt_offset").cast("int")
    return (
        frame.withColumn("ts_local", local)
        .withColumn("gmt_offset_h", offset)
        .withColumn(
            "ts_utc",
            F.timestamp_seconds(F.unix_timestamp(local) - offset * F.lit(3600)),
        )
        .drop("datetime", "gmt_offset")
    )


def _published(start: str):
    return F.col("ts_local") >= F.to_timestamp(F.lit(start))


def build_silver(spark: SparkSession, csv_paths: list[Path], co2_csv: Path | None = None) -> DataFrame:
    raw = read_bronze(spark, csv_paths)
    missing = [column for column in REQUIRED if column not in raw.columns]
    if missing:
        raise ValueError(f"Bronze is missing columns: {missing}")

    frame = with_timestamps(raw)
    for column in (
        "ai_demand",
        "ai_wind_generation",
        "ai_solar_generation",
        "ai_hydro",
        "moyle_i_c",
        "snsp",
        *OPTIONAL,
    ):
        frame = _as_double(frame, column)

    frame = frame.filter(F.col("ts_local").isNotNull() & F.col("ts_utc").isNotNull())
    frame = frame.dropDuplicates(["ts_utc"])

    # solar_mw_measured keeps the published number, including negatives and blanks.
    # solar_mw_corrected is derived. A negative becomes 0 so it cannot pull an
    # hourly mean below zero. A blank stays blank. I do not treat that 0 as a
    # confirmed night-time reading.
    frame = (
        frame.withColumnRenamed("ai_demand", "demand_mw")
        .withColumnRenamed("ai_wind_generation", "wind_mw")
        .withColumnRenamed("ai_solar_generation", "solar_mw_measured")
        .withColumnRenamed("ai_hydro", "hydro_mw")
        .withColumnRenamed("ai_batteries", "battery_mw")
        .withColumnRenamed("moyle_i_c", "moyle_mw")
        .withColumnRenamed("ewic_i_c", "ewic_mw")
        .withColumnRenamed("greenlink_i_c", "greenlink_mw")
        .withColumn("solar_was_negative", F.col("solar_mw_measured") < F.lit(0))
        .withColumn(
            "solar_mw_corrected",
            F.when(F.col("solar_mw_measured").isNull(), F.lit(None).cast("double"))
            .when(F.col("solar_mw_measured") < F.lit(0), F.lit(0.0))
            .otherwise(F.col("solar_mw_measured")),
        )
    )

    ewic_published = _published(EWIC_FROM)
    battery_published = _published(BATTERY_FROM)
    greenlink_published = _published(GREENLINK_FROM)

    frame = (
        frame.withColumn("ewic_not_published", ~ewic_published)
        .withColumn("battery_not_published", ~battery_published)
        .withColumn("greenlink_not_published", ~greenlink_published)
        .withColumn("ewic_missing", ewic_published & F.col("ewic_mw").isNull())
        .withColumn("battery_missing", battery_published & F.col("battery_mw").isNull())
        .withColumn("greenlink_missing", greenlink_published & F.col("greenlink_mw").isNull())
        .withColumn("moyle_missing", F.col("moyle_mw").isNull())
    )

    # The net is the sum of the three measured flows. If any flow is blank I
    # leave the net blank. I do not add zero for EWIC in 2022 or Greenlink
    # before it appears in the file.
    net_ok = (
        F.col("moyle_mw").isNotNull()
        & F.col("ewic_mw").isNotNull()
        & F.col("greenlink_mw").isNotNull()
    )
    frame = frame.withColumn(
        "interconnector_net_mw",
        F.when(
            net_ok,
            F.col("moyle_mw") + F.col("ewic_mw") + F.col("greenlink_mw"),
        ).otherwise(F.lit(None).cast("double")),
    )

    # Conventional is derived. Every input has to be a real number.
    # A missing battery or a missing link makes the remainder null.
    base_ok = (
        F.col("demand_mw").isNotNull()
        & F.col("wind_mw").isNotNull()
        & F.col("solar_mw_corrected").isNotNull()
        & F.col("hydro_mw").isNotNull()
        & F.col("battery_mw").isNotNull()
        & F.col("interconnector_net_mw").isNotNull()
    )
    conventional = (
        F.col("demand_mw")
        - F.col("wind_mw")
        - F.col("solar_mw_corrected")
        - F.col("hydro_mw")
        - F.col("battery_mw")
        - F.col("interconnector_net_mw")
    )
    frame = frame.withColumn("mix_complete", base_ok).withColumn(
        "conventional_mw",
        F.when(base_ok, conventional).otherwise(F.lit(None).cast("double")),
    )

    demand = F.col("demand_mw")

    def share(column: str, active):
        return F.when(active & demand.isNotNull() & (demand != 0), F.col(column) / demand)

    frame = (
        frame        .withColumn("wind_share", share("wind_mw", F.col("wind_mw").isNotNull()))
        .withColumn("solar_share", share("solar_mw_corrected", F.col("solar_mw_corrected").isNotNull()))
        .withColumn("hydro_share", share("hydro_mw", F.col("hydro_mw").isNotNull()))
        .withColumn("battery_share", share("battery_mw", F.col("battery_mw").isNotNull()))
        .withColumn(
            "interconnector_share",
            share("interconnector_net_mw", F.col("interconnector_net_mw").isNotNull()),
        )
        .withColumn("conventional_share", share("conventional_mw", F.col("mix_complete")))
        .withColumn(
            "renewable_share",
            F.when(
                demand.isNotNull()
                & (demand != 0)
                & F.col("wind_mw").isNotNull()
                & F.col("solar_mw_corrected").isNotNull()
                & F.col("hydro_mw").isNotNull(),
                (F.col("wind_mw") + F.col("solar_mw_corrected") + F.col("hydro_mw")) / demand,
            ),
        )
    )
    # On a complete slot the measured and derived pieces add back to demand.
    frame = frame.withColumn(
        "share_sum",
        F.when(
            F.col("mix_complete") & (demand != 0),
            F.col("wind_share")
            + F.col("solar_share")
            + F.col("hydro_share")
            + F.col("battery_share")
            + F.col("interconnector_share")
            + F.col("conventional_share"),
        ),
    )

    frame = _join_co2(spark, frame, co2_csv)
    frame = frame.withColumn(
        "co2_tonnes",
        F.when(
            F.col("co2_g_per_kwh").isNotNull() & F.col("demand_mw").isNotNull(),
            F.col("co2_g_per_kwh") * F.col("demand_mw") * F.lit(0.25) / F.lit(1000.0),
        ),
    )
    frame = frame.withColumn("snsp", F.col("snsp").cast("double"))

    keep = [
        "ts_utc",
        "ts_local",
        "gmt_offset_h",
        "source_file",
        "demand_mw",
        "wind_mw",
        "solar_mw_measured",
        "solar_mw_corrected",
        "solar_was_negative",
        "hydro_mw",
        "battery_mw",
        "battery_not_published",
        "battery_missing",
        "moyle_mw",
        "moyle_missing",
        "ewic_mw",
        "ewic_not_published",
        "ewic_missing",
        "greenlink_mw",
        "greenlink_not_published",
        "greenlink_missing",
        "interconnector_net_mw",
        "conventional_mw",
        "mix_complete",
        "wind_share",
        "solar_share",
        "hydro_share",
        "battery_share",
        "interconnector_share",
        "conventional_share",
        "renewable_share",
        "share_sum",
        "snsp",
        "co2_g_per_kwh",
        "co2_source",
        "co2_tonnes",
    ]
    return frame.select(*keep)


def _join_co2(spark: SparkSession, frame: DataFrame, co2_csv: Path | None) -> DataFrame:
    paths = _co2_paths(co2_csv)
    if not paths:
        return frame.withColumn("co2_g_per_kwh", F.lit(None).cast("double")).withColumn(
            "co2_source", F.lit(None).cast("string")
        )
    co2 = (
        spark.read.option("header", True)
        .csv([str(path) for path in paths])
        .withColumn("co2_g_per_kwh", F.col("co2_g_per_kwh").cast("double"))
        .withColumn("ts_utc", F.to_timestamp("ts_utc"))
        .select("ts_utc", "co2_g_per_kwh", F.col("source").alias("co2_source"))
        .dropDuplicates(["ts_utc"])
    )
    return frame.join(co2, "ts_utc", "left")


def _co2_paths(co2_csv: Path | None) -> list[Path]:
    if co2_csv is None:
        return []
    target = Path(co2_csv)
    if target.is_dir():
        return sorted(path for path in target.glob("co2_*.csv") if path.stat().st_size > 0)
    if target.exists() and target.stat().st_size > 0:
        return [target]
    return []


def write_silver(frame: DataFrame, dest: Path = SILVER) -> None:
    """Rebuild the derived silver table. This does not write into bronze."""
    if "bronze" in Path(dest).parts:
        raise ValueError(f"Refusing to write a derived table into bronze: {dest}")
    (
        frame.withColumn("year", F.year("ts_utc"))
        .withColumn("month", F.month("ts_utc"))
        .write.mode("overwrite")
        .partitionBy("year", "month")
        .parquet(str(dest))
    )
