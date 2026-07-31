"""Local-mode PySpark Structured Streaming inference worker."""
from __future__ import annotations

import json
import os
import signal
import time
import traceback
import uuid
from pathlib import Path
from typing import Any

from src.common import PROJECT_ROOT, load_config, utc_now
from src.runtime.database import init_db, transaction
from src.runtime.repositories import heartbeat
from src.storage.parquet_writer import append_records
from src.streaming.feature_engineering import engineer, validity_mask
from src.streaming.model_inference import predict_probabilities
from src.streaming.schemas import sensor_struct_type

RUNNING = True
QUERY = None


def _stop(*_: Any) -> None:
    global RUNNING, QUERY
    RUNNING = False
    if QUERY is not None:
        try:
            QUERY.stop()
        except Exception as exc:
            heartbeat("spark", "DEGRADED", f"Stop request error: {exc}")


def _quarantine(row: dict[str, Any], reason: str) -> None:
    target = PROJECT_ROOT / "streaming_data" / "quarantine"
    target.mkdir(parents=True, exist_ok=True)
    path = target / f"invalid-{uuid.uuid4().hex}.json"
    payload = {"reason": reason, "record": row, "quarantined_at": utc_now()}
    path.write_text(json.dumps(payload, ensure_ascii=False, default=str), encoding="utf-8")


def process_batch(batch_df, batch_id: int) -> None:
    if batch_df.rdd.isEmpty():
        return
    frame = batch_df.toPandas()
    frame = engineer(frame, gravity=float(load_config().get("gravity_constant_m_s2", 9.80665)))
    mask = validity_mask(frame)
    for row in frame.loc[~mask].to_dict(orient="records"):
        _quarantine(row, "schema_or_range_validation_failed")
    valid = frame.loc[mask].copy()
    if valid.empty:
        return
    probabilities, threshold, contract = predict_probabilities(valid)
    records: list[dict[str, Any]] = []
    now = utc_now()
    for row, probability in zip(valid.to_dict(orient="records"), probabilities):
        prediction_id = f"PRD_{uuid.uuid4().hex[:16].upper()}"
        label = int(float(probability) >= threshold)
        event_timestamp = str(row.get("Timestamp") or now)
        prediction_key = f"{row['Ride_ID']}:{int(row['Sequence_Number'])}:{contract['model_version']}"
        record = {
            "Prediction_ID": prediction_id,
            "Ride_ID": row["Ride_ID"], "Rider_ID": row["Rider_ID"], "Sequence_Number": int(row["Sequence_Number"]),
            "Event_Timestamp": event_timestamp, "Latitude": float(row["Latitude"]), "Longitude": float(row["Longitude"]),
            "Accident_Probability": float(probability), "Predicted_Label": label,
            "Crash_Status": "IMPACT_LIKE" if label else "NORMAL", "Batch_ID": int(batch_id),
            "Processing_Timestamp": now, "Model_Version": contract["model_version"],
            "Feature_Contract_Version": contract["feature_contract_version"],
        }
        records.append(record)
        with transaction() as connection:
            connection.execute(
                """INSERT OR IGNORE INTO predictions(prediction_id,prediction_key,ride_id,rider_id,sequence_number,event_timestamp,latitude,longitude,
                   accident_probability,predicted_label,crash_status,batch_id,processing_timestamp,model_version)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (prediction_id,prediction_key,row["Ride_ID"],row["Rider_ID"],int(row["Sequence_Number"]),event_timestamp,float(row["Latitude"]),float(row["Longitude"]),float(probability),label,record["Crash_Status"],int(batch_id),now,contract["model_version"]),
            )
    append_records("stream_predictions", records)


def main() -> None:
    global QUERY
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    init_db()
    config = load_config()
    heartbeat("spark", "STARTING")
    try:
        from pyspark.sql import SparkSession, functions as F
        spark = (
            SparkSession.builder.master(str(config.get("spark", {}).get("master", "local[2]")))
            .appName("RideGuardImpactStreaming")
            .config("spark.sql.shuffle.partitions", str(config.get("spark", {}).get("shuffle_partitions", 2)))
            .config("spark.ui.enabled", "false")
            .getOrCreate()
        )
        spark.sparkContext.setLogLevel("WARN")
        input_dir = PROJECT_ROOT / "streaming_data" / "input_json"
        input_dir.mkdir(parents=True, exist_ok=True)
        run_id = os.getenv("RIDEGUARD_RUN_ID", time.strftime("%Y%m%dT%H%M%S"))
        checkpoint = PROJECT_ROOT / "checkpoints" / "stream_predictions" / run_id
        stream = (
            spark.readStream.schema(sensor_struct_type())
            .option("maxFilesPerTrigger", 10)
            .json(str(input_dir))
            .withColumn("Event_Time", F.to_timestamp("Timestamp"))
            .withWatermark("Event_Time", f"{int(config.get('watermark_seconds',10))} seconds")
            .dropDuplicates(["Ride_ID", "Sequence_Number"])
        )
        QUERY = (
            stream.writeStream.foreachBatch(process_batch)
            .outputMode("append")
            .option("checkpointLocation", str(checkpoint))
            .trigger(processingTime=f"{int(config.get('stream_trigger_seconds',2))} seconds")
            .start()
        )
        heartbeat("spark", "RUNNING")
        while RUNNING and QUERY.isActive:
            heartbeat("spark", "RUNNING")
            time.sleep(1)
        if QUERY.isActive:
            QUERY.stop()
        spark.stop()
    except Exception as exc:
        heartbeat("spark", "FAILED", f"{exc}\n{traceback.format_exc()}")
        raise
    finally:
        heartbeat("spark", "STOPPED")


if __name__ == "__main__":
    main()
