"""Impact alert creation and rider response handling."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from src.common import load_config, parse_utc, utc_now
from src.runtime.database import query_one, transaction
from src.runtime.repositories import issue_command, new_id, record_event


def _deadline(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat(timespec="seconds").replace("+00:00", "Z")


def create_alert_from_prediction(prediction: dict[str, Any]) -> str | None:
    config = load_config()
    ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (prediction["ride_id"],))
    if not ride or ride["ride_status"] != "RIDING":
        return None
    cooldown = parse_utc(ride.get("cooldown_until"))
    if cooldown and cooldown > datetime.now(timezone.utc):
        return None
    alert_id = new_id("ALT")
    with transaction() as connection:
        existing = connection.execute(
            """SELECT alert_id FROM active_alerts WHERE ride_id=? AND alert_status IN
               ('WAITING_FOR_CONFIRMATION','EMERGENCY_CONFIRMED','HOSPITAL_SELECTED','TRANSPORTING_TO_HOSPITAL')""",
            (ride["ride_id"],),
        ).fetchone()
        if existing:
            return None
        connection.execute(
            """INSERT INTO active_alerts(alert_id,ride_id,prediction_id,sequence_number,event_timestamp,
               accident_latitude,accident_longitude,confirmation_deadline_utc,alert_status,trigger,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                alert_id, ride["ride_id"], prediction["prediction_id"], prediction["sequence_number"],
                prediction["event_timestamp"], prediction["latitude"], prediction["longitude"],
                _deadline(int(config.get("confirmation_seconds", 15))), "WAITING_FOR_CONFIRMATION", "ML_IMPACT", utc_now(),
            ),
        )
        connection.execute(
            "UPDATE active_rides SET ride_status='WAITING_FOR_CONFIRMATION',impact_generated=1,active_alert_id=?,updated_at=? WHERE ride_id=?",
            (alert_id, utc_now(), ride["ride_id"]),
        )
    issue_command("PAUSE_RIDE", ride["ride_id"])
    record_event(ride["ride_id"], "RIDING", "WAITING_FOR_CONFIRMATION", "ML_IMPACT", "workflow_worker", {"alert_id": alert_id, "sequence_number": prediction["sequence_number"]})
    return alert_id


def respond_i_am_safe(alert_id: str) -> bool:
    config = load_config()
    cooldown_until = (datetime.now(timezone.utc) + timedelta(seconds=int(config.get("alert_cooldown_seconds", 60)))).isoformat(timespec="seconds").replace("+00:00", "Z")
    with transaction() as connection:
        alert = connection.execute("SELECT * FROM active_alerts WHERE alert_id=?", (alert_id,)).fetchone()
        if not alert or alert["alert_status"] != "WAITING_FOR_CONFIRMATION":
            return False
        deadline = parse_utc(alert["confirmation_deadline_utc"])
        if deadline and deadline < datetime.now(timezone.utc):
            return False
        connection.execute(
            "UPDATE active_alerts SET alert_status='ALERT_CANCELLED',user_response='I_AM_SAFE',resolved_at=? WHERE alert_id=?",
            (utc_now(), alert_id),
        )
        connection.execute(
            "UPDATE active_rides SET ride_status='RIDING',active_alert_id=NULL,cooldown_until=?,updated_at=? WHERE ride_id=?",
            (cooldown_until, utc_now(), alert["ride_id"]),
        )
    issue_command("RESUME_RIDE", alert["ride_id"])
    record_event(alert["ride_id"], "WAITING_FOR_CONFIRMATION", "ALERT_CANCELLED", "I_AM_SAFE", "streamlit", {"alert_id": alert_id})
    record_event(alert["ride_id"], "ALERT_CANCELLED", "RIDING", "RESUME_RIDE", "streamlit", {"alert_id": alert_id})
    return True


def create_manual_emergency(ride_id: str) -> str:
    ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (ride_id,))
    if not ride or ride["ride_status"] != "RIDING":
        raise ValueError("Manual help requires an active ride")
    alert_id = new_id("ALT")
    now = utc_now()
    with transaction() as connection:
        existing = connection.execute(
            "SELECT alert_id FROM active_alerts WHERE ride_id=? AND alert_status NOT IN ('ALERT_CANCELLED','EMERGENCY_RESOLVED')",
            (ride_id,),
        ).fetchone()
        if existing:
            return existing["alert_id"]
        connection.execute(
            """INSERT INTO active_alerts(alert_id,ride_id,prediction_id,sequence_number,event_timestamp,
               accident_latitude,accident_longitude,confirmation_deadline_utc,alert_status,trigger,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                alert_id, ride_id, None, ride["latest_sequence_number"], now, ride["latest_latitude"],
                ride["latest_longitude"], now, "EMERGENCY_CONFIRMED", "MANUAL_HELP", now,
            ),
        )
        connection.execute(
            "UPDATE active_rides SET ride_status='EMERGENCY_CONFIRMED',impact_generated=1,active_alert_id=?,updated_at=? WHERE ride_id=?",
            (alert_id, now, ride_id),
        )
    issue_command("PAUSE_RIDE", ride_id)
    record_event(ride_id, "RIDING", "EMERGENCY_CONFIRMED", "MANUAL_HELP", "streamlit", {"alert_id": alert_id})
    return alert_id
