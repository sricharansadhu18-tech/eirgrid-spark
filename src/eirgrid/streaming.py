"""Structured Streaming over the poller's landing folder.

I read new jsonl files, keep a watermark, and aggregate each field in
one-hour windows. Actuals stay measured. EirGrid forecast fields stay
forecasts. The query uses availableNow so one pass finishes and stops.
"""

from __future__ import annotations

from pathlib import Path

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import DoubleType, StringType, StructField, StructType

from eirgrid.paths import CHECKPOINT, LANDING

SCHEMA = StructType(
    [
        StructField("EffectiveTime", StringType()),
        StructField("FieldName", StringType()),
        StructField("Region", StringType()),
        StructField("Value", DoubleType()),
    ]
)

KIND = {
    "WIND_ACTUAL": "measured",
    "SOLAR_ACTUAL": "measured",
    "WIND_FCAST": "forecast",
    "SOLAR_FCAST": "forecast",
    "CO2_INTENSITY": "measured",
    "CO2_EMISSIONS": "measured",
    "SYSTEM_DEMAND": "measured",
}


def hourly_query(spark: SparkSession, landing: Path = LANDING):
    kind_map = F.create_map(*[item for pair in KIND.items() for item in (F.lit(pair[0]), F.lit(pair[1]))])
    stream = (
        spark.readStream.schema(SCHEMA)
        .option("pathGlobFilter", "chart_rows_*.jsonl")
        .json(str(landing))
    )
    parsed = (
        stream.withColumn("ts_local", F.to_timestamp("EffectiveTime", "dd-MMM-yyyy HH:mm:ss"))
        .filter(F.col("ts_local").isNotNull() & F.col("Value").isNotNull())
        .withColumn("value_kind", F.coalesce(kind_map[F.col("FieldName")], F.lit("measured")))
        .withWatermark("ts_local", "2 hours")
    )
    # The chart API does not send GMT Offset, so this window is on Irish local time.
    return parsed.groupBy(F.window("ts_local", "1 hour"), "FieldName", "value_kind").agg(
        F.avg("Value").alias("avg_mw"),
        F.count(F.lit(1)).alias("n_readings"),
    )


def run_available_now(
    spark: SparkSession,
    landing: Path = LANDING,
    output: Path | None = None,
    checkpoint: Path | None = None,
) -> None:
    output = output or (landing.parent / "stream_hourly")
    checkpoint = checkpoint or (CHECKPOINT / "stream_hourly")
    output.mkdir(parents=True, exist_ok=True)
    checkpoint.mkdir(parents=True, exist_ok=True)

    def write_batch(batch, _epoch):
        if batch.rdd.isEmpty():
            return
        (
            batch.select(
                F.col("window.start").alias("window_start_local"),
                F.col("window.end").alias("window_end_local"),
                "FieldName",
                "value_kind",
                F.round("avg_mw", 3).alias("avg_mw"),
                "n_readings",
            )
            .write.mode("append")
            .parquet(str(output))
        )

    query = (
        hourly_query(spark, landing)
        .writeStream.outputMode("update")
        .foreachBatch(write_batch)
        .option("checkpointLocation", str(checkpoint))
        .trigger(availableNow=True)
        .start()
    )
    query.awaitTermination()
