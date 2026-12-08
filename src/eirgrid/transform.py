"""Roll the 15-minute feed up to one row per hour and attach weather."""

from __future__ import annotations

from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

SERIES = ["wind", "solar", "demand", "co2"]


def start_spark() -> SparkSession:
    spark = (
        SparkSession.builder.appName("eirgrid-hourly")
        .master("local[2]")
        .config("spark.driver.memory", "1g")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.ui.showConsoleProgress", "false")
        .config("spark.sql.warehouse.dir", "/tmp/eirgrid-spark-warehouse")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def hourly_grid(spark: SparkSession, grid_csv: Path, weather_csv: Path) -> DataFrame:
    grid = (
        spark.read.option("header", True)
        .csv(str(grid_csv))
        .withColumn("value", F.col("value").cast("double"))
        .withColumn("ts", F.to_timestamp("ts_utc", "yyyy-MM-dd'T'HH:mm:ss'Z'"))
    )
    keep = (
        ((F.col("series") == "wind") & (F.col("region") == "ROI"))
        | ((F.col("series") == "solar") & (F.col("region") == "ROI"))
        | ((F.col("series") == "demand") & (F.col("region") == "ROI"))
        | ((F.col("series") == "co2") & (F.col("region") == "ALL"))
    )
    # Solar meters sit around -1 MW at night. Floor the hourly average at 0.
    wide = (
        grid.where(keep)
        .withColumn("hour", F.date_trunc("hour", "ts"))
        .groupBy("hour", "series")
        .agg(F.round(F.avg("value"), 1).alias("value"))
        .groupBy("hour")
        .pivot("series", SERIES)
        .agg(F.first("value"))
        .withColumn("solar", F.greatest(F.col("solar"), F.lit(0.0)))
        .withColumnRenamed("wind", "wind_mw")
        .withColumnRenamed("solar", "solar_mw")
        .withColumnRenamed("demand", "demand_mw")
        .withColumnRenamed("co2", "co2_g_per_kwh")
    )
    weather = (
        spark.read.option("header", True)
        .csv(str(weather_csv))
        .withColumn("hour", F.to_timestamp("hour", "yyyy-MM-dd HH:mm:ss"))
        .withColumn("temperature_c", F.col("temperature_c").cast("double"))
        .withColumn("wind_speed_kmh", F.col("wind_speed_kmh").cast("double"))
        .withColumn("shortwave_wm2", F.col("shortwave_wm2").cast("double"))
        .withColumn("cloud_cover", F.col("cloud_cover").cast("double"))
    )
    return (
        wide.join(weather, "hour", "left")
        .withColumn("renewable_mw", F.round(F.col("wind_mw") + F.col("solar_mw"), 1))
        .withColumn("other_mw", F.round(F.col("demand_mw") - F.col("wind_mw") - F.col("solar_mw"), 1))
        # g/kWh * MW * 1 hour = tonnes. 1 MW for an hour is 1000 kWh.
        .withColumn(
            "co2_tonnes_est",
            F.when(
                F.col("co2_g_per_kwh").isNotNull() & F.col("demand_mw").isNotNull(),
                F.round(F.col("co2_g_per_kwh") * F.col("demand_mw") / F.lit(1000.0), 1),
            ),
        )
        .orderBy("hour")
    )
