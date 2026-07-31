"""Explicit Spark input schema and output field contract."""
from __future__ import annotations

PREDICTION_FIELDS = [
    "Prediction_ID","Ride_ID","Rider_ID","Sequence_Number","Event_Timestamp","Latitude","Longitude",
    "Accident_Probability","Predicted_Label","Crash_Status","Batch_ID","Processing_Timestamp","Model_Version","Feature_Contract_Version",
]


def sensor_struct_type():
    from pyspark.sql.types import DoubleType, IntegerType, StringType, StructField, StructType
    return StructType([
        StructField("Record_ID", StringType(), False),
        StructField("Ride_ID", StringType(), False),
        StructField("Rider_ID", StringType(), False),
        StructField("Timestamp", StringType(), False),
        StructField("Sequence_Number", IntegerType(), False),
        StructField("Acc_X", DoubleType(), False),
        StructField("Acc_Y", DoubleType(), False),
        StructField("Acc_Z", DoubleType(), False),
        StructField("Gyro_X", DoubleType(), False),
        StructField("Gyro_Y", DoubleType(), False),
        StructField("Gyro_Z", DoubleType(), False),
        StructField("Speed", DoubleType(), False),
        StructField("Latitude", DoubleType(), False),
        StructField("Longitude", DoubleType(), False),
        StructField("Motion_Intensity", DoubleType(), True),
        StructField("Scenario", StringType(), False),
        StructField("Scenario_Phase", StringType(), False),
        StructField("Event_ID", StringType(), True),
        StructField("Generator_Version", StringType(), False),
    ])
