"""Command-driven sensor and transport generator worker."""
from __future__ import annotations

import json
import signal
import time
import traceback
from typing import Any

from src.common import PROJECT_ROOT, load_config, utc_now
from src.generator.atomic_writer import write_json_atomic
from src.generator.ride_generator import RideGeneratorState, next_sensor_record
from src.generator.transport_generator import tracking_record
from src.notifications.notification_service import create_partner_status_update
from src.runtime.database import init_db, query_one, transaction
from src.runtime.repositories import acknowledge_command, heartbeat, pending_commands, record_event
from src.storage.history_service import finalize_ride
from src.storage.parquet_writer import append_records
from src.tracking.ride_route import build_rider_road_route
from src.tracking.route_builder import realistic_transport_route

RUNNING = True


def _stop(*_: Any) -> None:
    global RUNNING
    RUNNING = False


def _set_status(ride_id: str | None, mode: str, paused: bool, sequence: int, lat: float | None, lon: float | None, speed: float) -> None:
    with transaction() as connection:
        connection.execute(
            """UPDATE generator_status SET ride_id=?,mode=?,paused=?,last_sequence=?,latest_latitude=?,
               latest_longitude=?,latest_speed=?,updated_at=? WHERE worker_name='generator'""",
            (ride_id, mode, int(paused), sequence, lat, lon, speed, utc_now()),
        )


def _build_ride_state(ride: dict[str, Any], config: dict[str, Any]) -> RideGeneratorState:
    seed = sum(ord(char) for char in str(ride["ride_id"]))
    road_route, route_source = build_rider_road_route(
        float(ride["latest_latitude"]),
        float(ride["latest_longitude"]),
        seed=seed,
    )
    return RideGeneratorState(
        ride_id=ride["ride_id"],
        rider_id=ride["rider_id"],
        latitude=float(ride["latest_latitude"]),
        longitude=float(ride["latest_longitude"]),
        sequence=int(ride["latest_sequence_number"]),
        speed=float(ride["latest_speed"]),
        impact_generated=bool(ride["impact_generated"]),
        seed=seed,
        road_route=road_route,
        route_source=route_source,
    )


def main() -> None:
    global RUNNING
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    init_db()
    config = load_config()
    interval = float(config.get("sensor_interval_seconds", 1.0))
    input_dir = PROJECT_ROOT / "streaming_data" / "input_json"
    transport_dir = PROJECT_ROOT / "streaming_data" / "transport_tracking"
    ride_state: RideGeneratorState | None = None
    paused = False
    mode = "IDLE"
    transport_route: list[dict[str, Any]] = []
    transport_index = 0
    last_transport_status: str | None = None
    last_emit = 0.0
    heartbeat("generator", "IDLE")

    # Recover active state after a worker or supervisor restart. SQLite is the
    # source of truth, so a Streamlit rerun or process restart does not create a
    # new Ride ID or reset the last emitted sequence.
    active = query_one(
        """SELECT * FROM active_rides WHERE ride_status NOT IN
           ('RIDE_COMPLETED','EMERGENCY_RESOLVED') ORDER BY created_at DESC LIMIT 1"""
    )
    if active:
        if active["ride_status"] == "TRANSPORTING_TO_HOSPITAL":
            tracking = query_one("SELECT * FROM active_tracking WHERE ride_id=?", (active["ride_id"],))
            if tracking:
                transport_route = realistic_transport_route(
                    tracking["start_latitude"], tracking["start_longitude"],
                    tracking["destination_latitude"], tracking["destination_longitude"],
                    speed_kmh=float(config.get("transport_speed_kmh", 40.0)),
                    stage_durations={
                        "AMBULANCE_NOTIFIED": int(config.get("ambulance_notified_seconds", 5)),
                        "AMBULANCE_EN_ROUTE": int(config.get("ambulance_en_route_seconds", 25)),
                        "AMBULANCE_ARRIVED": int(config.get("ambulance_arrived_seconds", 8)),
                        "PATIENT_ABOARD": int(config.get("patient_boarding_seconds", 12)),
                    },
                )
                existing_points = query_one(
                    "SELECT COUNT(*) AS count FROM transport_points WHERE tracking_id=?",
                    (tracking["tracking_id"],),
                )
                transport_index = int(tracking["current_sequence"]) + (1 if (existing_points or {}).get("count", 0) else 0)
                transport_index = min(transport_index, max(0, len(transport_route) - 1))
                last_transport_status = tracking["tracking_status"]
                mode = "TRANSPORT"
                paused = True
        else:
            ride_state = _build_ride_state(active, config)
            mode = "RIDE"
            paused = active["ride_status"] != "RIDING"

    try:
        while RUNNING:
            heartbeat("generator", "RUNNING" if mode != "IDLE" else "IDLE")
            for command in pending_commands():
                error: str | None = None
                try:
                    command_type = command["command_type"]
                    ride_id = command.get("ride_id")
                    if command_type == "START_RIDE":
                        ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (ride_id,))
                        if not ride:
                            raise ValueError("Ride not found for START_RIDE")
                        ride_state = _build_ride_state(ride, config)
                        paused = False
                        mode = "RIDE"
                    elif command_type == "PAUSE_RIDE":
                        if ride_state and ride_state.ride_id == ride_id:
                            paused = True
                    elif command_type == "RESUME_RIDE":
                        if ride_state and ride_state.ride_id == ride_id:
                            paused = False
                            mode = "RIDE"
                    elif command_type == "STOP_RIDE":
                        if ride_id:
                            with transaction() as connection:
                                connection.execute(
                                    "UPDATE active_rides SET ride_status='RIDE_COMPLETED',stop_time=?,updated_at=? WHERE ride_id=? AND ride_status='RIDING'",
                                    (utc_now(), utc_now(), ride_id),
                                )
                            finalize_ride(ride_id)
                        ride_state = None
                        paused = False
                        mode = "IDLE"
                    elif command_type == "START_TRANSPORT":
                        tracking = query_one("SELECT * FROM active_tracking WHERE ride_id=?", (ride_id,))
                        if not tracking:
                            raise ValueError("Tracking state not found")
                        transport_route = realistic_transport_route(
                            tracking["start_latitude"], tracking["start_longitude"],
                            tracking["destination_latitude"], tracking["destination_longitude"],
                            speed_kmh=float(config.get("transport_speed_kmh", 40.0)),
                            stage_durations={
                                "AMBULANCE_NOTIFIED": int(config.get("ambulance_notified_seconds", 5)),
                                "AMBULANCE_EN_ROUTE": int(config.get("ambulance_en_route_seconds", 25)),
                                "AMBULANCE_ARRIVED": int(config.get("ambulance_arrived_seconds", 8)),
                                "PATIENT_ABOARD": int(config.get("patient_boarding_seconds", 12)),
                            },
                        )
                        existing_points = query_one(
                            "SELECT COUNT(*) AS count FROM transport_points WHERE tracking_id=?",
                            (tracking["tracking_id"],),
                        )
                        transport_index = int(tracking.get("current_sequence", 0)) + (1 if (existing_points or {}).get("count", 0) else 0)
                        transport_index = min(transport_index, max(0, len(transport_route) - 1))
                        route_source = str(transport_route[0].get("route_source") or "GEOSPATIAL_LINEAR_FALLBACK")
                        with transaction() as connection:
                            connection.execute(
                                "UPDATE active_tracking SET route_source=?,updated_at=? WHERE tracking_id=?",
                                (route_source, utc_now(), tracking["tracking_id"]),
                            )
                        last_transport_status = None
                        mode = "TRANSPORT"
                        paused = True
                    elif command_type == "STOP_TRANSPORT":
                        mode = "IDLE"
                        transport_route = []
                    elif command_type == "SHUTDOWN":
                        RUNNING = False
                    else:
                        raise ValueError(f"Unsupported command: {command_type}")
                except Exception as exc:
                    error = str(exc)
                finally:
                    acknowledge_command(command["command_id"], error)

            now = time.monotonic()
            if mode == "RIDE" and ride_state and not paused and now - last_emit >= interval:
                record = next_sensor_record(
                    ride_state,
                    normal_speed_kmh=float(config.get("normal_speed_kmh", 40.0)),
                    speed_variation_kmh=float(config.get("speed_variation_kmh", 2.5)),
                    impact_sequence=int(config.get("scheduled_impact_sequence", 16)),
                )
                filename = f"ride_{ride_state.ride_id}_seq_{ride_state.sequence:06d}.json"
                write_json_atomic(input_dir, filename, record)
                with transaction() as connection:
                    connection.execute(
                        """UPDATE active_rides SET latest_latitude=?,latest_longitude=?,latest_speed=?,
                           latest_sequence_number=?,impact_generated=?,updated_at=? WHERE ride_id=?""",
                        (
                            record["Latitude"], record["Longitude"], record["Speed"], record["Sequence_Number"],
                            int(ride_state.impact_generated), utc_now(), ride_state.ride_id,
                        ),
                    )
                _set_status(ride_state.ride_id, mode, paused, ride_state.sequence, ride_state.latitude, ride_state.longitude, ride_state.speed)
                last_emit = now

            elif mode == "TRANSPORT" and transport_route and now - last_emit >= interval:
                tracking = query_one("SELECT * FROM active_tracking ORDER BY started_at DESC LIMIT 1")
                if not tracking:
                    mode = "IDLE"
                    continue
                index = min(transport_index, len(transport_route) - 1)
                final = index == len(transport_route) - 1
                point_record = tracking_record(tracking, transport_route[index], index, final)
                write_json_atomic(transport_dir, f"tracking_{tracking['tracking_id']}_{index:05d}.json", point_record)
                append_records("transport_tracking", [point_record])
                status = point_record["Tracking_Status"]
                with transaction() as connection:
                    connection.execute(
                        """UPDATE active_tracking SET current_sequence=?,current_latitude=?,current_longitude=?,
                           remaining_distance_km=?,travelled_distance_km=?,progress_percent=?,tracking_status=?,
                           updated_at=?,completed_at=? WHERE tracking_id=?""",
                        (
                            index, point_record["Latitude"], point_record["Longitude"], point_record["Remaining_Distance_KM"],
                            point_record["Travelled_Distance_KM"], point_record["Progress_Percent"], status,
                            utc_now(), utc_now() if final else None, tracking["tracking_id"],
                        ),
                    )
                    connection.execute(
                        """INSERT OR REPLACE INTO transport_points(
                           tracking_id,sequence_number,timestamp,latitude,longitude,remaining_distance_km,
                           progress_percent,tracking_status) VALUES(?,?,?,?,?,?,?,?)""",
                        (
                            tracking["tracking_id"], index, point_record["Timestamp"],
                            point_record["Latitude"], point_record["Longitude"],
                            point_record["Remaining_Distance_KM"], point_record["Progress_Percent"], status,
                        ),
                    )
                    connection.execute(
                        "UPDATE active_rides SET latest_latitude=?,latest_longitude=?,latest_speed=?,updated_at=? WHERE ride_id=?",
                        (
                            point_record["Latitude"], point_record["Longitude"],
                            float(config.get("transport_speed_kmh", 40.0)) if status == "TRANSPORTING_TO_HOSPITAL" else 0.0,
                            utc_now(), tracking["ride_id"],
                        ),
                    )
                    if final:
                        connection.execute(
                            "UPDATE coordination_events SET completed_at=? WHERE alert_id=?",
                            (utc_now(), tracking["alert_id"]),
                        )
                        connection.execute(
                            "UPDATE active_alerts SET alert_status='EMERGENCY_RESOLVED',resolved_at=? WHERE alert_id=?",
                            (utc_now(), tracking["alert_id"]),
                        )
                        connection.execute(
                            "UPDATE active_rides SET ride_status='EMERGENCY_RESOLVED',stop_time=?,updated_at=? WHERE ride_id=?",
                            (utc_now(), utc_now(), tracking["ride_id"]),
                        )
                if status != last_transport_status:
                    create_partner_status_update(tracking["alert_id"], status)
                    record_event(tracking["ride_id"], last_transport_status, status, "TRANSPORT_STATUS", "generator")
                    last_transport_status = status
                transport_index += 1
                last_emit = now
                if final:
                    finalize_ride(tracking["ride_id"])
                    mode = "IDLE"
                    ride_state = None
                    transport_route = []
                    paused = False
                _set_status(tracking["ride_id"] if not final else None, mode, paused, index, point_record["Latitude"], point_record["Longitude"], 0.0)

            time.sleep(0.10)
    except Exception as exc:
        heartbeat("generator", "FAILED", f"{exc}\n{traceback.format_exc()}")
        raise
    finally:
        heartbeat("generator", "STOPPED")
        _set_status(None, "IDLE", False, 0, None, None, 0.0)


if __name__ == "__main__":
    main()
