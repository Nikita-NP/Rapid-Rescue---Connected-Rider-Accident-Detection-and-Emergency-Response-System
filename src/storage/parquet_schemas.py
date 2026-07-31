"""Explicit history schemas and safe null/datetime normalisation."""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

DATASET_COLUMNS: dict[str, list[str]] = {
    "stream_predictions": ["Prediction_ID","Ride_ID","Rider_ID","Sequence_Number","Event_Timestamp","Latitude","Longitude","Accident_Probability","Predicted_Label","Crash_Status","Batch_ID","Processing_Timestamp","Model_Version","Feature_Contract_Version"],
    "ride_history": ["Ride_ID","Rider_ID","Rider_Name","Linked_Rider_ID","Start_Time","Stop_Time","Final_Status","Start_Latitude","Start_Longitude","Final_Latitude","Final_Longitude","Alert_ID","Hospital_Name","Hospital_Source","Hospital_Distance_KM","Hospital_Straight_Line_Distance_KM","Hospital_Road_Distance_KM","Hospital_Route_Duration_Minutes","Hospital_Ranking_Method","Partner_Notification_Count","Tracking_Result","Completed_At"],
    "alert_history": ["Alert_ID","Ride_ID","Prediction_ID","Sequence_Number","Event_Timestamp","Accident_Latitude","Accident_Longitude","Alert_Status","Trigger","User_Response","Created_At","Resolved_At"],
    "hospital_assignments": ["Assignment_ID","Alert_ID","Ride_ID","Hospital_ID","Hospital_Name","Latitude","Longitude","Address","Phone","Distance_KM","Straight_Line_Distance_KM","Road_Distance_KM","Route_Duration_Minutes","Ranking_Method","Route_Provider","Source","Source_URL","Verified_At","Assigned_At"],
    "notification_history": ["Notification_ID","Alert_ID","Sender_User_ID","Recipient_User_ID","Notification_Type","Status_Code","Title","Message","Created_At","Read_At"],
    "transport_tracking": ["Tracking_ID","Alert_ID","Ride_ID","Timestamp","Sequence_Number","Latitude","Longitude","Remaining_Distance_KM","Travelled_Distance_KM","Progress_Percent","Tracking_Status","Route_Source"],
    "workflow_events": ["Event_ID","Ride_ID","Previous_State","New_State","Trigger","Timestamp","Worker_Name","Details"],
}


def safe_value(value: Any) -> Any:
    if value is None:
        return None
    text = str(value)
    if text in {"NaT", "nan", "NaN", "<NA>", ""}:
        return None
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    return value


def normalize_record(dataset: str, record: dict[str, Any]) -> dict[str, Any]:
    return {column: safe_value(record.get(column)) for column in DATASET_COLUMNS[dataset]}


def arrow_schema(dataset: str):
    import pyarrow as pa
    definitions = {
        "stream_predictions": [("Prediction_ID",pa.string()),("Ride_ID",pa.string()),("Rider_ID",pa.string()),("Sequence_Number",pa.int64()),("Event_Timestamp",pa.string()),("Latitude",pa.float64()),("Longitude",pa.float64()),("Accident_Probability",pa.float64()),("Predicted_Label",pa.int64()),("Crash_Status",pa.string()),("Batch_ID",pa.int64()),("Processing_Timestamp",pa.string()),("Model_Version",pa.string()),("Feature_Contract_Version",pa.string())],
        "ride_history": [("Ride_ID",pa.string()),("Rider_ID",pa.string()),("Rider_Name",pa.string()),("Linked_Rider_ID",pa.string()),("Start_Time",pa.string()),("Stop_Time",pa.string()),("Final_Status",pa.string()),("Start_Latitude",pa.float64()),("Start_Longitude",pa.float64()),("Final_Latitude",pa.float64()),("Final_Longitude",pa.float64()),("Alert_ID",pa.string()),("Hospital_Name",pa.string()),("Hospital_Source",pa.string()),("Hospital_Distance_KM",pa.float64()),("Hospital_Straight_Line_Distance_KM",pa.float64()),("Hospital_Road_Distance_KM",pa.float64()),("Hospital_Route_Duration_Minutes",pa.float64()),("Hospital_Ranking_Method",pa.string()),("Partner_Notification_Count",pa.int64()),("Tracking_Result",pa.string()),("Completed_At",pa.string())],
        "alert_history": [("Alert_ID",pa.string()),("Ride_ID",pa.string()),("Prediction_ID",pa.string()),("Sequence_Number",pa.int64()),("Event_Timestamp",pa.string()),("Accident_Latitude",pa.float64()),("Accident_Longitude",pa.float64()),("Alert_Status",pa.string()),("Trigger",pa.string()),("User_Response",pa.string()),("Created_At",pa.string()),("Resolved_At",pa.string())],
        "hospital_assignments": [("Assignment_ID",pa.string()),("Alert_ID",pa.string()),("Ride_ID",pa.string()),("Hospital_ID",pa.string()),("Hospital_Name",pa.string()),("Latitude",pa.float64()),("Longitude",pa.float64()),("Address",pa.string()),("Phone",pa.string()),("Distance_KM",pa.float64()),("Straight_Line_Distance_KM",pa.float64()),("Road_Distance_KM",pa.float64()),("Route_Duration_Minutes",pa.float64()),("Ranking_Method",pa.string()),("Route_Provider",pa.string()),("Source",pa.string()),("Source_URL",pa.string()),("Verified_At",pa.string()),("Assigned_At",pa.string())],
        "notification_history": [("Notification_ID",pa.string()),("Alert_ID",pa.string()),("Sender_User_ID",pa.string()),("Recipient_User_ID",pa.string()),("Notification_Type",pa.string()),("Status_Code",pa.string()),("Title",pa.string()),("Message",pa.string()),("Created_At",pa.string()),("Read_At",pa.string())],
        "transport_tracking": [("Tracking_ID",pa.string()),("Alert_ID",pa.string()),("Ride_ID",pa.string()),("Timestamp",pa.string()),("Sequence_Number",pa.int64()),("Latitude",pa.float64()),("Longitude",pa.float64()),("Remaining_Distance_KM",pa.float64()),("Travelled_Distance_KM",pa.float64()),("Progress_Percent",pa.float64()),("Tracking_Status",pa.string()),("Route_Source",pa.string())],
        "workflow_events": [("Event_ID",pa.string()),("Ride_ID",pa.string()),("Previous_State",pa.string()),("New_State",pa.string()),("Trigger",pa.string()),("Timestamp",pa.string()),("Worker_Name",pa.string()),("Details",pa.string())],
    }
    return pa.schema(definitions[dataset])
