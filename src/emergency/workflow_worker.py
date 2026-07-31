"""Backend timeout, authentic hospital lookup, linked alerts and transport."""
from __future__ import annotations

import json
import signal
import time
import traceback
from datetime import datetime, timedelta, timezone
from typing import Any

from src.common import load_config, parse_utc, utc_now
from src.emergency.alert_service import create_alert_from_prediction
from src.hospitals.haversine import haversine_km
from src.hospitals.hospital_service import find_nearest_hospital
from src.notifications.notification_service import create_emergency_partner_alert, create_partner_status_update
from src.runtime.database import init_db, query_all, query_one, transaction
from src.runtime.repositories import heartbeat, issue_command, new_id, record_event

RUNNING = True


def _stop(*_: Any) -> None:
    global RUNNING
    RUNNING = False


def confirm_emergency(alert_id: str, trigger: str) -> bool:
    alert = query_one("SELECT * FROM active_alerts WHERE alert_id=?", (alert_id,))
    if not alert:
        return False
    changed = False
    with transaction() as connection:
        current = connection.execute("SELECT * FROM active_alerts WHERE alert_id=?", (alert_id,)).fetchone()
        if not current or current["alert_status"] not in {"WAITING_FOR_CONFIRMATION", "EMERGENCY_CONFIRMED"}:
            return False
        if current["alert_status"] == "WAITING_FOR_CONFIRMATION":
            connection.execute(
                "UPDATE active_alerts SET alert_status='EMERGENCY_CONFIRMED',user_response=? WHERE alert_id=?",
                (trigger, alert_id),
            )
            connection.execute(
                "UPDATE active_rides SET ride_status='EMERGENCY_CONFIRMED',updated_at=? WHERE ride_id=?",
                (utc_now(), current["ride_id"]),
            )
            changed = True
    issue_command("PAUSE_RIDE", alert["ride_id"])
    if changed:
        record_event(
            alert["ride_id"], "WAITING_FOR_CONFIRMATION", "EMERGENCY_CONFIRMED",
            trigger, "workflow_worker", {"alert_id": alert_id},
        )
    return True


def _coordination(alert_id: str, event_type: str, status: str, details: dict[str, Any]) -> None:
    with transaction() as connection:
        connection.execute(
            """INSERT OR IGNORE INTO coordination_events(coordination_id,alert_id,event_type,status,details,created_at)
               VALUES(?,?,?,?,?,?)""",
            (new_id("CRD"), alert_id, event_type, status, json.dumps(details, ensure_ascii=False), utc_now()),
        )


def _lookup_is_due(alert: dict[str, Any]) -> bool:
    next_time = parse_utc(alert.get("next_hospital_lookup_at"))
    return next_time is None or next_time <= datetime.now(timezone.utc)


def _progress_emergency(alert: dict[str, Any]) -> None:
    # The connected rider receives the emergency immediately; hospital details
    # are added in a later status update after a verified OSM result is found.
    if not query_one(
        "SELECT notification_id FROM user_notifications WHERE alert_id=? AND notification_type='EMERGENCY_ALERT'",
        (alert["alert_id"],),
    ):
        create_emergency_partner_alert(alert["alert_id"])
        record_event(
            alert["ride_id"], "EMERGENCY_CONFIRMED", "PARTNER_ALERTED",
            "IN_APP_NOTIFICATION", "workflow_worker",
        )

    assignment = query_one("SELECT * FROM hospital_assignments WHERE alert_id=?", (alert["alert_id"],))
    if not assignment:
        if not _lookup_is_due(alert):
            return
        record_event(
            alert["ride_id"], "EMERGENCY_CONFIRMED", "HOSPITAL_SEARCHING",
            "OPENSTREETMAP_LOOKUP", "workflow_worker",
        )
        try:
            hospital = find_nearest_hospital(alert["accident_latitude"], alert["accident_longitude"])
        except Exception as exc:
            retry_seconds = int(load_config().get("hospital_retry_seconds", 10))
            next_attempt = (datetime.now(timezone.utc) + timedelta(seconds=retry_seconds)).isoformat(timespec="seconds").replace("+00:00", "Z")
            with transaction() as connection:
                connection.execute(
                    """UPDATE active_alerts SET hospital_lookup_attempts=hospital_lookup_attempts+1,
                       next_hospital_lookup_at=?,hospital_lookup_error=? WHERE alert_id=?""",
                    (next_attempt, str(exc)[:1200], alert["alert_id"]),
                )
            create_partner_status_update(alert["alert_id"], "HOSPITAL_LOOKUP_RETRYING")
            record_event(
                alert["ride_id"], "HOSPITAL_SEARCHING", "HOSPITAL_SEARCHING",
                "LOOKUP_RETRY_SCHEDULED", "workflow_worker", {"error": str(exc), "retry_at": next_attempt},
            )
            return

        assignment_id = new_id("HSP")
        with transaction() as connection:
            connection.execute(
                """INSERT INTO hospital_assignments(assignment_id,alert_id,ride_id,hospital_id,hospital_name,
                   latitude,longitude,address,phone,distance_km,straight_line_distance_km,route_distance_km,
                   route_duration_minutes,ranking_method,route_provider,source,source_url,verified_at,assigned_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    assignment_id, alert["alert_id"], alert["ride_id"], hospital["hospital_id"],
                    hospital["hospital_name"], hospital["latitude"], hospital["longitude"],
                    hospital.get("address"), hospital.get("phone"), hospital["distance_km"],
                    hospital.get("straight_line_distance_km"), hospital.get("route_distance_km"),
                    hospital.get("route_duration_minutes"), hospital.get("ranked_by"),
                    hospital.get("route_provider"), hospital["source"], hospital.get("source_url"),
                    hospital["verified_at"], utc_now(),
                ),
            )
            connection.execute(
                """UPDATE active_alerts SET alert_status='HOSPITAL_SELECTED',next_hospital_lookup_at=NULL,
                   hospital_lookup_error=NULL WHERE alert_id=?""",
                (alert["alert_id"],),
            )
            connection.execute(
                "UPDATE active_rides SET ride_status='HOSPITAL_SELECTED',updated_at=? WHERE ride_id=?",
                (utc_now(), alert["ride_id"]),
            )
        create_partner_status_update(alert["alert_id"], "HOSPITAL_IDENTIFIED")
        _coordination(alert["alert_id"], "HOSPITAL_ALERT", "GENERATED", {"hospital": hospital["hospital_name"]})
        _coordination(alert["alert_id"], "AMBULANCE_ALERT", "GENERATED", {"status": "AMBULANCE_NOTIFIED"})
        create_partner_status_update(alert["alert_id"], "AMBULANCE_NOTIFIED")
        record_event(
            alert["ride_id"], "HOSPITAL_SEARCHING", "HOSPITAL_SELECTED",
            "VERIFIED_OSM_HOSPITAL_FOUND", "workflow_worker",
            {
                "assignment_id": assignment_id, "source": hospital["source"],
                "osm_id": hospital["hospital_id"], "ranking_method": hospital.get("ranked_by"),
                "route_distance_km": hospital.get("route_distance_km"),
                "route_duration_minutes": hospital.get("route_duration_minutes"),
            },
        )
        assignment = query_one("SELECT * FROM hospital_assignments WHERE alert_id=?", (alert["alert_id"],))

    tracking = query_one("SELECT * FROM active_tracking WHERE alert_id=?", (alert["alert_id"],))
    if not tracking and assignment:
        tracking_id = new_id("TRK")
        distance = float(
            assignment.get("route_distance_km")
            or assignment.get("distance_km")
            or haversine_km(
                alert["accident_latitude"], alert["accident_longitude"],
                assignment["latitude"], assignment["longitude"],
            )
        )
        with transaction() as connection:
            connection.execute(
                """INSERT INTO active_tracking(tracking_id,alert_id,ride_id,current_sequence,current_latitude,current_longitude,
                   start_latitude,start_longitude,destination_latitude,destination_longitude,remaining_distance_km,
                   travelled_distance_km,progress_percent,tracking_status,route_source,started_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    tracking_id, alert["alert_id"], alert["ride_id"], 0,
                    alert["accident_latitude"], alert["accident_longitude"],
                    alert["accident_latitude"], alert["accident_longitude"],
                    assignment["latitude"], assignment["longitude"], distance, 0.0, 0.0,
                    "AMBULANCE_NOTIFIED", "ROUTE_PENDING", utc_now(), utc_now(),
                ),
            )
            connection.execute(
                "UPDATE active_alerts SET alert_status='TRANSPORTING_TO_HOSPITAL' WHERE alert_id=?",
                (alert["alert_id"],),
            )
            connection.execute(
                "UPDATE active_rides SET ride_status='TRANSPORTING_TO_HOSPITAL',updated_at=? WHERE ride_id=?",
                (utc_now(), alert["ride_id"]),
            )
        record_event(
            alert["ride_id"], "HOSPITAL_SELECTED", "TRANSPORTING_TO_HOSPITAL",
            "START_TRANSPORT", "workflow_worker", {"tracking_id": tracking_id},
        )
        issue_command("START_TRANSPORT", alert["ride_id"], {"tracking_id": tracking_id})


def main() -> None:
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    init_db()
    heartbeat("workflow", "RUNNING")
    try:
        while RUNNING:
            heartbeat("workflow", "RUNNING")
            for prediction in query_all(
                "SELECT * FROM predictions WHERE workflow_processed=0 ORDER BY processing_timestamp"
            ):
                with transaction() as connection:
                    connection.execute(
                        "UPDATE predictions SET workflow_processed=1 WHERE prediction_id=?",
                        (prediction["prediction_id"],),
                    )
                    connection.execute(
                        """INSERT OR IGNORE INTO processed_predictions(
                           prediction_key,ride_id,sequence_number,batch_id,processed_at)
                           VALUES(?,?,?,?,?)""",
                        (
                            prediction["prediction_key"], prediction["ride_id"],
                            prediction["sequence_number"], prediction["batch_id"], utc_now(),
                        ),
                    )
                if int(prediction["predicted_label"]) == 1:
                    create_alert_from_prediction(prediction)

            for alert in query_all(
                "SELECT * FROM active_alerts WHERE alert_status='WAITING_FOR_CONFIRMATION'"
            ):
                deadline = parse_utc(alert["confirmation_deadline_utc"])
                if deadline and deadline <= datetime.now(timezone.utc):
                    confirm_emergency(alert["alert_id"], "NO_RESPONSE_TIMEOUT")

            for alert in query_all(
                """SELECT * FROM active_alerts WHERE alert_status IN
                   ('EMERGENCY_CONFIRMED','HOSPITAL_SELECTED')"""
            ):
                _progress_emergency(alert)
            time.sleep(0.30)
    except Exception as exc:
        heartbeat("workflow", "FAILED", f"{exc}\n{traceback.format_exc()}")
        raise
    finally:
        heartbeat("workflow", "STOPPED")


if __name__ == "__main__":
    main()
