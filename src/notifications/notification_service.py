"""Reciprocal in-application notifications for Sofiya and Nikita."""
from __future__ import annotations

import json
from typing import Any

from src.common import osm_link, utc_now
from src.runtime.database import query_one, transaction
from src.runtime.repositories import new_id


def _insert_notification(
    alert_id: str,
    sender_user_id: str,
    recipient_user_id: str,
    notification_type: str,
    status_code: str,
    title: str,
    message: str,
    metadata: dict[str, Any],
) -> str:
    notification_id = new_id("NTF")
    with transaction() as connection:
        connection.execute(
            """INSERT OR IGNORE INTO user_notifications(notification_id,alert_id,sender_user_id,
               recipient_user_id,notification_type,status_code,title,message,metadata_json,created_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                notification_id, alert_id, sender_user_id, recipient_user_id,
                notification_type, status_code, title, message,
                json.dumps(metadata, ensure_ascii=False, sort_keys=True), utc_now(),
            ),
        )
    return notification_id


def create_emergency_partner_alert(alert_id: str) -> str:
    alert = query_one("SELECT * FROM active_alerts WHERE alert_id=?", (alert_id,))
    if not alert:
        raise ValueError("Alert not found")
    ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (alert["ride_id"],))
    hospital = query_one("SELECT * FROM hospital_assignments WHERE alert_id=?", (alert_id,))
    if not ride:
        raise ValueError("Ride missing")
    accident_url = osm_link(alert["accident_latitude"], alert["accident_longitude"])
    title = f"Emergency alert: {ride['rider_name']} needs assistance"
    hospital_text = (
        f" Nearest verified hospital by road route: {hospital['hospital_name']} "
        f"({hospital['distance_km']:.2f} km"
        f"{', approximately '+format(hospital['route_duration_minutes'], '.0f')+' minutes' if hospital.get('route_duration_minutes') is not None else ''})."
        if hospital else " RideGuard is identifying the nearest named OpenStreetMap hospital."
    )
    message = (
        f"{ride['rider_name']} did not confirm safety after an impact-like event. "
        f"Impact location: {accident_url}.{hospital_text}"
    )
    metadata = {
        "rider_name": ride["rider_name"],
        "accident_latitude": alert["accident_latitude"],
        "accident_longitude": alert["accident_longitude"],
        "hospital_name": (hospital or {}).get("hospital_name"),
        "hospital_latitude": (hospital or {}).get("latitude"),
        "hospital_longitude": (hospital or {}).get("longitude"),
        "hospital_distance_km": (hospital or {}).get("distance_km"),
        "hospital_straight_line_distance_km": (hospital or {}).get("straight_line_distance_km"),
        "hospital_route_distance_km": (hospital or {}).get("route_distance_km"),
        "hospital_route_duration_minutes": (hospital or {}).get("route_duration_minutes"),
        "hospital_ranking_method": (hospital or {}).get("ranking_method"),
        "hospital_source": (hospital or {}).get("source"),
    }
    return _insert_notification(
        alert_id, ride["rider_id"], ride["linked_user_id"], "EMERGENCY_ALERT",
        "EMERGENCY_CONFIRMED", title, message, metadata,
    )


def create_partner_status_update(alert_id: str, status_code: str) -> str | None:
    alert = query_one("SELECT * FROM active_alerts WHERE alert_id=?", (alert_id,))
    if not alert:
        return None
    ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (alert["ride_id"],))
    hospital = query_one("SELECT * FROM hospital_assignments WHERE alert_id=?", (alert_id,))
    if not ride:
        return None
    labels = {
        "HOSPITAL_LOOKUP_RETRYING": (
            "Hospital lookup is retrying",
            "Live OpenStreetMap did not return a verified hospital yet. RideGuard will retry without inventing a facility.",
        ),
        "HOSPITAL_IDENTIFIED": (
            "Nearest hospital identified",
            f"{(hospital or {}).get('hospital_name', 'A named OpenStreetMap hospital')} was selected as the nearest verified hospital.",
        ),
        "AMBULANCE_NOTIFIED": ("Emergency coordination started", "Emergency response coordination has started."),
        "AMBULANCE_EN_ROUTE": ("Ambulance is on the way", "The response simulation is moving toward the impact location."),
        "AMBULANCE_ARRIVED": ("Ambulance arrived", f"Assistance has reached {ride['rider_name']}."),
        "PATIENT_ABOARD": ("Patient aboard", f"{ride['rider_name']} is now being transported."),
        "TRANSPORTING_TO_HOSPITAL": (
            "Transporting to hospital",
            f"{ride['rider_name']} is moving toward {(hospital or {}).get('hospital_name', 'the selected hospital')}.",
        ),
        "REACHED_HOSPITAL": (
            f"{ride['rider_name']} reached hospital",
            f"{ride['rider_name']} has reached {(hospital or {}).get('hospital_name', 'the selected hospital')}. The emergency workflow is resolved.",
        ),
    }
    title, message = labels.get(status_code, ("RideGuard status update", status_code.replace("_", " ").title()))
    return _insert_notification(
        alert_id, ride["rider_id"], ride["linked_user_id"], "STATUS_UPDATE", status_code,
        title, message,
        {
            "rider_name": ride["rider_name"],
            "status": status_code,
            "hospital_name": (hospital or {}).get("hospital_name"),
            "hospital_latitude": (hospital or {}).get("latitude"),
            "hospital_longitude": (hospital or {}).get("longitude"),
            "hospital_distance_km": (hospital or {}).get("distance_km"),
            "hospital_source": (hospital or {}).get("source"),
            "hospital_source_url": (hospital or {}).get("source_url"),
        },
    )
