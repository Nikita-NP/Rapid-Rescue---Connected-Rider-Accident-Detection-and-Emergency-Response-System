"""High-level runtime state operations."""
from __future__ import annotations

import os
import uuid
from typing import Any

from src.auth.auth_service import get_linked_user, get_user
from src.common import json_dumps, utc_now
from src.runtime.database import execute, query_all, query_one, transaction


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16].upper()}"


def heartbeat(worker_name: str, status: str = "RUNNING", error: str | None = None) -> None:
    now = utc_now()
    with transaction() as connection:
        connection.execute(
            """INSERT INTO worker_status(worker_name,pid,status,last_heartbeat,last_error,started_at)
               VALUES(?,?,?,?,?,?)
               ON CONFLICT(worker_name) DO UPDATE SET pid=excluded.pid,status=excluded.status,
               last_heartbeat=excluded.last_heartbeat,last_error=excluded.last_error""",
            (worker_name, os.getpid(), status, now, error, now),
        )


def record_event(ride_id: str | None, previous: str | None, new: str, trigger: str, worker: str, details: dict[str, Any] | None = None) -> str:
    event_id = new_id("EVT")
    execute(
        "INSERT INTO workflow_events(event_id,ride_id,previous_state,new_state,trigger,timestamp,worker_name,details) VALUES(?,?,?,?,?,?,?,?)",
        (event_id, ride_id, previous, new, trigger, utc_now(), worker, json_dumps(details or {})),
    )
    return event_id


def issue_command(command_type: str, ride_id: str | None = None, payload: dict[str, Any] | None = None) -> str:
    command_id = new_id("CMD")
    execute(
        "INSERT INTO generator_commands(command_id,ride_id,command_type,command_payload,created_at) VALUES(?,?,?,?,?)",
        (command_id, ride_id, command_type, json_dumps(payload or {}), utc_now()),
    )
    return command_id


def pending_commands() -> list[dict[str, Any]]:
    return query_all("SELECT * FROM generator_commands WHERE acknowledged=0 ORDER BY created_at")


def acknowledge_command(command_id: str, error: str | None = None) -> None:
    execute(
        "UPDATE generator_commands SET acknowledged=1,processed_at=?,error_message=? WHERE command_id=?",
        (utc_now(), error, command_id),
    )


def create_ride(payload: dict[str, Any]) -> str:
    rider = get_user(payload["rider_id"])
    linked = get_linked_user(payload["rider_id"])
    if not rider or not linked:
        raise ValueError("The rider account or its linked emergency partner is unavailable.")
    ride_id = str(payload.get("ride_id") or new_id("RIDE"))
    now = utc_now()
    with transaction() as connection:
        active = connection.execute(
            "SELECT ride_id,rider_name FROM active_rides WHERE ride_status NOT IN ('RIDE_COMPLETED','EMERGENCY_RESOLVED') LIMIT 1"
        ).fetchone()
        if active:
            raise ValueError(f"{active['rider_name']} already has an active ride.")
        connection.execute(
            """INSERT INTO active_rides(ride_id,rider_id,rider_name,linked_user_id,start_time,
               start_latitude,start_longitude,latest_latitude,latest_longitude,latest_speed,gps_accuracy,
               ride_status,impact_generated,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                ride_id, rider["user_id"], rider["rider_name"], linked["user_id"], now,
                float(payload["latitude"]), float(payload["longitude"]), float(payload["latitude"]),
                float(payload["longitude"]), 0.0, payload.get("gps_accuracy"), "RIDING", 0, now, now,
            ),
        )
    record_event(ride_id, "IDLE", "RIDING", "START_RIDE", "streamlit", {"rider": rider["rider_name"]})
    issue_command("START_RIDE", ride_id)
    return ride_id


def get_latest_ride() -> dict[str, Any] | None:
    return query_one("SELECT * FROM active_rides ORDER BY created_at DESC LIMIT 1")


def get_active_global_ride() -> dict[str, Any] | None:
    return query_one(
        "SELECT * FROM active_rides WHERE ride_status NOT IN ('RIDE_COMPLETED','EMERGENCY_RESOLVED') ORDER BY created_at DESC LIMIT 1"
    )


def get_current_ride_for_user(user_id: str) -> dict[str, Any] | None:
    return query_one("SELECT * FROM active_rides WHERE rider_id=? ORDER BY created_at DESC LIMIT 1", (user_id,))


def get_active_alert_for_ride(ride_id: str | None) -> dict[str, Any] | None:
    if not ride_id:
        return None
    return query_one(
        """SELECT * FROM active_alerts WHERE ride_id=? AND alert_status IN
           ('WAITING_FOR_CONFIRMATION','EMERGENCY_CONFIRMED','HOSPITAL_SELECTED','TRANSPORTING_TO_HOSPITAL')
           ORDER BY created_at DESC LIMIT 1""",
        (ride_id,),
    )


def get_active_alert_for_user(user_id: str) -> dict[str, Any] | None:
    ride = get_current_ride_for_user(user_id)
    return get_active_alert_for_ride((ride or {}).get("ride_id"))


def unread_notifications(user_id: str) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM user_notifications WHERE recipient_user_id=? AND is_read=0 ORDER BY created_at DESC",
        (user_id,),
    )


def all_notifications(user_id: str) -> list[dict[str, Any]]:
    return query_all(
        "SELECT * FROM user_notifications WHERE recipient_user_id=? ORDER BY created_at DESC",
        (user_id,),
    )


def mark_notification_read(notification_id: str, user_id: str) -> bool:
    return bool(execute(
        "UPDATE user_notifications SET is_read=1,read_at=? WHERE notification_id=? AND recipient_user_id=?",
        (utc_now(), notification_id, user_id),
    ))
