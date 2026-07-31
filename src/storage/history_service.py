"""Persist completed ride, hospital, alert and linked-notification history."""
from __future__ import annotations

from typing import Any

from src.runtime.database import query_all, query_one
from src.storage.parquet_writer import append_records


def finalize_ride(ride_id: str) -> None:
    ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (ride_id,))
    if not ride:
        return
    alert = query_one("SELECT * FROM active_alerts WHERE ride_id=? ORDER BY created_at DESC LIMIT 1", (ride_id,))
    hospital = query_one("SELECT * FROM hospital_assignments WHERE ride_id=? ORDER BY assigned_at DESC LIMIT 1", (ride_id,))
    notes = query_all("SELECT * FROM user_notifications WHERE alert_id=?", ((alert or {}).get("alert_id"),)) if alert else []
    tracking = query_one("SELECT * FROM active_tracking WHERE ride_id=?", (ride_id,))
    append_records("ride_history", [{
        "Ride_ID": ride["ride_id"], "Rider_ID": ride["rider_id"], "Rider_Name": ride["rider_name"],
        "Linked_Rider_ID": ride["linked_user_id"], "Start_Time": ride["start_time"], "Stop_Time": ride.get("stop_time"),
        "Final_Status": ride["ride_status"], "Start_Latitude": ride["start_latitude"],
        "Start_Longitude": ride["start_longitude"], "Final_Latitude": ride["latest_latitude"],
        "Final_Longitude": ride["latest_longitude"], "Alert_ID": (alert or {}).get("alert_id"),
        "Hospital_Name": (hospital or {}).get("hospital_name"), "Hospital_Source": (hospital or {}).get("source"),
        "Hospital_Distance_KM": (hospital or {}).get("distance_km"),
        "Hospital_Straight_Line_Distance_KM": (hospital or {}).get("straight_line_distance_km"),
        "Hospital_Road_Distance_KM": (hospital or {}).get("route_distance_km"),
        "Hospital_Route_Duration_Minutes": (hospital or {}).get("route_duration_minutes"),
        "Hospital_Ranking_Method": (hospital or {}).get("ranking_method"),
        "Partner_Notification_Count": len(notes),
        "Tracking_Result": (tracking or {}).get("tracking_status"), "Completed_At": ride.get("stop_time") or ride.get("updated_at"),
    }])
    if alert:
        append_records("alert_history", [{
            "Alert_ID": alert["alert_id"], "Ride_ID": alert["ride_id"], "Prediction_ID": alert.get("prediction_id"),
            "Sequence_Number": alert["sequence_number"], "Event_Timestamp": alert["event_timestamp"],
            "Accident_Latitude": alert["accident_latitude"], "Accident_Longitude": alert["accident_longitude"],
            "Alert_Status": alert["alert_status"], "Trigger": alert["trigger"], "User_Response": alert.get("user_response"),
            "Created_At": alert["created_at"], "Resolved_At": alert.get("resolved_at"),
        }])
    if hospital:
        append_records("hospital_assignments", [{
            "Assignment_ID": hospital["assignment_id"], "Alert_ID": hospital["alert_id"], "Ride_ID": hospital["ride_id"],
            "Hospital_ID": hospital["hospital_id"], "Hospital_Name": hospital["hospital_name"],
            "Latitude": hospital["latitude"], "Longitude": hospital["longitude"], "Address": hospital.get("address"),
            "Phone": hospital.get("phone"), "Distance_KM": hospital["distance_km"],
            "Straight_Line_Distance_KM": hospital.get("straight_line_distance_km"),
            "Road_Distance_KM": hospital.get("route_distance_km"),
            "Route_Duration_Minutes": hospital.get("route_duration_minutes"),
            "Ranking_Method": hospital.get("ranking_method"), "Route_Provider": hospital.get("route_provider"),
            "Source": hospital["source"],
            "Source_URL": hospital.get("source_url"), "Verified_At": hospital["verified_at"], "Assigned_At": hospital["assigned_at"],
        }])
    if notes:
        append_records("notification_history", [{
            "Notification_ID": n["notification_id"], "Alert_ID": n["alert_id"],
            "Sender_User_ID": n["sender_user_id"], "Recipient_User_ID": n["recipient_user_id"],
            "Notification_Type": n["notification_type"], "Status_Code": n["status_code"],
            "Title": n["title"], "Message": n["message"], "Created_At": n["created_at"], "Read_At": n.get("read_at"),
        } for n in notes])


def _runtime_completed_rows() -> list[dict[str, Any]]:
    """Return completed rides directly from SQLite for immediate UI visibility."""
    rows: list[dict[str, Any]] = []
    for ride in query_all(
        """SELECT * FROM active_rides
           WHERE ride_status IN ('RIDE_COMPLETED','EMERGENCY_RESOLVED')
           ORDER BY COALESCE(stop_time,updated_at) DESC"""
    ):
        alert = query_one(
            "SELECT * FROM active_alerts WHERE ride_id=? ORDER BY created_at DESC LIMIT 1",
            (ride["ride_id"],),
        )
        hospital = query_one(
            "SELECT * FROM hospital_assignments WHERE ride_id=? ORDER BY assigned_at DESC LIMIT 1",
            (ride["ride_id"],),
        )
        tracking = query_one(
            "SELECT * FROM active_tracking WHERE ride_id=?",
            (ride["ride_id"],),
        )
        notes = query_all(
            "SELECT notification_id FROM user_notifications WHERE alert_id=?",
            ((alert or {}).get("alert_id"),),
        ) if alert else []
        rows.append({
            "Ride_ID": ride["ride_id"],
            "Rider_ID": ride["rider_id"],
            "Rider_Name": ride["rider_name"],
            "Linked_Rider_ID": ride["linked_user_id"],
            "Start_Time": ride["start_time"],
            "Stop_Time": ride.get("stop_time"),
            "Final_Status": ride["ride_status"],
            "Start_Latitude": ride["start_latitude"],
            "Start_Longitude": ride["start_longitude"],
            "Final_Latitude": ride["latest_latitude"],
            "Final_Longitude": ride["latest_longitude"],
            "Alert_ID": (alert or {}).get("alert_id"),
            "Hospital_Name": (hospital or {}).get("hospital_name"),
            "Hospital_Source": (hospital or {}).get("source"),
            "Hospital_Distance_KM": (hospital or {}).get("distance_km"),
            "Hospital_Straight_Line_Distance_KM": (hospital or {}).get("straight_line_distance_km"),
            "Hospital_Road_Distance_KM": (hospital or {}).get("route_distance_km"),
            "Hospital_Route_Duration_Minutes": (hospital or {}).get("route_duration_minutes"),
            "Hospital_Ranking_Method": (hospital or {}).get("ranking_method"),
            "Partner_Notification_Count": len(notes),
            "Tracking_Result": (tracking or {}).get("tracking_status"),
            "Completed_At": ride.get("stop_time") or ride.get("updated_at"),
        })
    return rows


def read_ride_history() -> list[dict[str, Any]]:
    """Read durable history and merge immediate SQLite completion records."""
    import json
    from src.common import PROJECT_ROOT

    dataset_root = PROJECT_ROOT / "storage" / "parquet" / "ride_history"
    persisted: list[dict[str, Any]] = []
    if dataset_root.exists():
        try:
            import pyarrow.parquet as pq
            for path in dataset_root.glob("*.parquet"):
                persisted.extend(pq.read_table(path).to_pylist())
        except ImportError:
            pass
        for path in dataset_root.glob("*.jsonl"):
            with path.open(encoding="utf-8") as handle:
                persisted.extend(json.loads(line) for line in handle if line.strip())

    # Runtime rows are merged so hospital arrival appears immediately even if
    # the Parquet writer is still finishing. One row per Ride_ID is returned.
    merged: dict[str, dict[str, Any]] = {}
    for row in persisted:
        ride_id = str(row.get("Ride_ID") or "")
        if ride_id:
            merged[ride_id] = row
    for row in _runtime_completed_rows():
        ride_id = str(row.get("Ride_ID") or "")
        if ride_id:
            merged[ride_id] = row

    rows = list(merged.values())
    rows.sort(key=lambda item: str(item.get("Completed_At") or ""), reverse=True)
    return rows
