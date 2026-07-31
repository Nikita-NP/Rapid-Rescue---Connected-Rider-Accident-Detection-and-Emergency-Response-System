"""SQLite runtime state with linked riders, WAL mode and short-lived connections."""
from __future__ import annotations

import hashlib
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

from src.common import DB_PATH, utc_now

SCHEMA = r"""
CREATE TABLE IF NOT EXISTS system_settings(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS worker_status(
    worker_name TEXT PRIMARY KEY,
    pid INTEGER,
    status TEXT NOT NULL,
    last_heartbeat TEXT NOT NULL,
    last_error TEXT,
    started_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users(
    user_id TEXT PRIMARY KEY,
    rider_name TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    linked_user_id TEXT NOT NULL,
    contact_number TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS active_rides(
    ride_id TEXT PRIMARY KEY,
    rider_id TEXT NOT NULL,
    rider_name TEXT NOT NULL,
    linked_user_id TEXT NOT NULL,
    start_time TEXT NOT NULL,
    stop_time TEXT,
    start_latitude REAL NOT NULL,
    start_longitude REAL NOT NULL,
    latest_latitude REAL NOT NULL,
    latest_longitude REAL NOT NULL,
    latest_speed REAL NOT NULL DEFAULT 0,
    gps_accuracy REAL,
    latest_sequence_number INTEGER NOT NULL DEFAULT 0,
    ride_status TEXT NOT NULL,
    impact_generated INTEGER NOT NULL DEFAULT 0,
    active_alert_id TEXT,
    cooldown_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_active_rides_rider ON active_rides(rider_id, created_at);
CREATE INDEX IF NOT EXISTS idx_active_rides_status ON active_rides(ride_status);
CREATE TABLE IF NOT EXISTS generator_commands(
    command_id TEXT PRIMARY KEY,
    ride_id TEXT,
    command_type TEXT NOT NULL,
    command_payload TEXT NOT NULL,
    created_at TEXT NOT NULL,
    processed_at TEXT,
    acknowledged INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
);
CREATE INDEX IF NOT EXISTS idx_commands_pending ON generator_commands(acknowledged, created_at);
CREATE TABLE IF NOT EXISTS generator_status(
    worker_name TEXT PRIMARY KEY,
    ride_id TEXT,
    mode TEXT NOT NULL,
    paused INTEGER NOT NULL,
    last_sequence INTEGER NOT NULL,
    latest_latitude REAL,
    latest_longitude REAL,
    latest_speed REAL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS predictions(
    prediction_id TEXT PRIMARY KEY,
    prediction_key TEXT UNIQUE NOT NULL,
    ride_id TEXT NOT NULL,
    rider_id TEXT NOT NULL,
    sequence_number INTEGER NOT NULL,
    event_timestamp TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    accident_probability REAL NOT NULL,
    predicted_label INTEGER NOT NULL,
    crash_status TEXT NOT NULL,
    batch_id INTEGER NOT NULL,
    processing_timestamp TEXT NOT NULL,
    model_version TEXT NOT NULL,
    workflow_processed INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_predictions_pending ON predictions(workflow_processed, processing_timestamp);
CREATE TABLE IF NOT EXISTS active_alerts(
    alert_id TEXT PRIMARY KEY,
    ride_id TEXT NOT NULL,
    prediction_id TEXT,
    sequence_number INTEGER NOT NULL,
    event_timestamp TEXT NOT NULL,
    accident_latitude REAL NOT NULL,
    accident_longitude REAL NOT NULL,
    confirmation_deadline_utc TEXT NOT NULL,
    alert_status TEXT NOT NULL,
    trigger TEXT NOT NULL,
    user_response TEXT,
    hospital_lookup_attempts INTEGER NOT NULL DEFAULT 0,
    next_hospital_lookup_at TEXT,
    hospital_lookup_error TEXT,
    created_at TEXT NOT NULL,
    resolved_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_open_alert_per_ride
ON active_alerts(ride_id)
WHERE alert_status IN ('WAITING_FOR_CONFIRMATION','EMERGENCY_CONFIRMED','HOSPITAL_SELECTED','TRANSPORTING_TO_HOSPITAL');
CREATE TABLE IF NOT EXISTS processed_predictions(
    prediction_key TEXT PRIMARY KEY,
    ride_id TEXT NOT NULL,
    sequence_number INTEGER NOT NULL,
    batch_id INTEGER NOT NULL,
    processed_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workflow_events(
    event_id TEXT PRIMARY KEY,
    ride_id TEXT,
    previous_state TEXT,
    new_state TEXT NOT NULL,
    trigger TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    worker_name TEXT NOT NULL,
    details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hospital_assignments(
    assignment_id TEXT PRIMARY KEY,
    alert_id TEXT UNIQUE NOT NULL,
    ride_id TEXT NOT NULL,
    hospital_id TEXT NOT NULL,
    hospital_name TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    address TEXT,
    phone TEXT,
    distance_km REAL NOT NULL,
    straight_line_distance_km REAL,
    route_distance_km REAL,
    route_duration_minutes REAL,
    ranking_method TEXT,
    route_provider TEXT,
    source TEXT NOT NULL,
    source_url TEXT,
    verified_at TEXT NOT NULL,
    assigned_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_notifications(
    notification_id TEXT PRIMARY KEY,
    alert_id TEXT NOT NULL,
    sender_user_id TEXT NOT NULL,
    recipient_user_id TEXT NOT NULL,
    notification_type TEXT NOT NULL,
    status_code TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    metadata_json TEXT NOT NULL,
    is_read INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    read_at TEXT,
    UNIQUE(alert_id, recipient_user_id, notification_type, status_code)
);
CREATE INDEX IF NOT EXISTS idx_user_notifications_recipient
ON user_notifications(recipient_user_id, is_read, created_at);
CREATE TABLE IF NOT EXISTS coordination_events(
    coordination_id TEXT PRIMARY KEY,
    alert_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    status TEXT NOT NULL,
    details TEXT NOT NULL,
    created_at TEXT NOT NULL,
    completed_at TEXT,
    UNIQUE(alert_id, event_type)
);
CREATE TABLE IF NOT EXISTS active_tracking(
    tracking_id TEXT PRIMARY KEY,
    alert_id TEXT UNIQUE NOT NULL,
    ride_id TEXT NOT NULL,
    current_sequence INTEGER NOT NULL,
    current_latitude REAL NOT NULL,
    current_longitude REAL NOT NULL,
    start_latitude REAL NOT NULL,
    start_longitude REAL NOT NULL,
    destination_latitude REAL NOT NULL,
    destination_longitude REAL NOT NULL,
    remaining_distance_km REAL NOT NULL,
    travelled_distance_km REAL NOT NULL,
    progress_percent REAL NOT NULL,
    tracking_status TEXT NOT NULL,
    route_source TEXT NOT NULL,
    started_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE TABLE IF NOT EXISTS transport_points(
    tracking_id TEXT NOT NULL,
    sequence_number INTEGER NOT NULL,
    timestamp TEXT NOT NULL,
    latitude REAL NOT NULL,
    longitude REAL NOT NULL,
    remaining_distance_km REAL NOT NULL,
    progress_percent REAL NOT NULL,
    tracking_status TEXT NOT NULL,
    PRIMARY KEY(tracking_id, sequence_number)
);
CREATE INDEX IF NOT EXISTS idx_transport_points_tracking ON transport_points(tracking_id, sequence_number);
CREATE TABLE IF NOT EXISTS system_errors(
    error_id TEXT PRIMARY KEY,
    component TEXT NOT NULL,
    error_message TEXT NOT NULL,
    traceback TEXT,
    created_at TEXT NOT NULL
);
"""

PRESENTATION_ACCOUNTS = (
    ("SOFIYA01", "Sofiya", "RideGuard@123", "NIKITA01", "+91 90000 00001", "sofiya-rideguard-salt"),
    ("NIKITA01", "Nikita", "RideGuard@456", "SOFIYA01", "+91 90000 00002", "nikita-rideguard-salt"),
)


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 150_000).hex()


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode=WAL;")
    connection.execute("PRAGMA foreign_keys=ON;")
    connection.execute("PRAGMA busy_timeout=5000;")
    return connection


def _ensure_column(connection: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    existing = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in existing:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db(path: Path | str = DB_PATH) -> None:
    with connect(path) as connection:
        connection.executescript(SCHEMA)
        _ensure_column(connection, "users", "contact_number", "TEXT")
        for column, definition in {
            "straight_line_distance_km": "REAL",
            "route_distance_km": "REAL",
            "route_duration_minutes": "REAL",
            "ranking_method": "TEXT",
            "route_provider": "TEXT",
        }.items():
            _ensure_column(connection, "hospital_assignments", column, definition)
        now = utc_now()
        for user_id, rider_name, password, linked_user_id, contact_number, salt in PRESENTATION_ACCOUNTS:
            connection.execute(
                """INSERT INTO users(user_id,rider_name,password_salt,password_hash,linked_user_id,contact_number,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?)
                   ON CONFLICT(user_id) DO UPDATE SET rider_name=excluded.rider_name,
                   password_salt=excluded.password_salt,password_hash=excluded.password_hash,
                   linked_user_id=excluded.linked_user_id,contact_number=excluded.contact_number,
                   updated_at=excluded.updated_at""",
                (user_id, rider_name, salt, _hash_password(password, salt), linked_user_id, contact_number, now, now),
            )
        connection.execute(
            """INSERT OR IGNORE INTO generator_status(worker_name,mode,paused,last_sequence,latest_speed,updated_at)
               VALUES('generator','IDLE',0,0,0,?)""",
            (now,),
        )


@contextmanager
def transaction(path: Path | str = DB_PATH) -> Iterator[sqlite3.Connection]:
    connection = connect(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        yield connection
        connection.execute("COMMIT")
    except Exception:
        connection.execute("ROLLBACK")
        raise
    finally:
        connection.close()


def query_one(sql: str, params: Sequence[Any] = (), path: Path | str = DB_PATH) -> dict[str, Any] | None:
    with connect(path) as connection:
        row = connection.execute(sql, tuple(params)).fetchone()
    return dict(row) if row else None


def query_all(sql: str, params: Sequence[Any] = (), path: Path | str = DB_PATH) -> list[dict[str, Any]]:
    with connect(path) as connection:
        rows = connection.execute(sql, tuple(params)).fetchall()
    return [dict(row) for row in rows]


def execute(sql: str, params: Sequence[Any] = (), path: Path | str = DB_PATH) -> int:
    with transaction(path) as connection:
        cursor = connection.execute(sql, tuple(params))
        return cursor.rowcount


def reset_active_state(path: Path | str = DB_PATH, preserve_history: bool = True) -> None:
    init_db(path)
    with transaction(path) as connection:
        for table in [
            "generator_commands", "predictions", "processed_predictions", "active_alerts",
            "hospital_assignments", "user_notifications", "coordination_events", "transport_points", "active_tracking", "active_rides",
        ]:
            connection.execute(f"DELETE FROM {table}")
        connection.execute(
            """UPDATE generator_status SET ride_id=NULL,mode='IDLE',paused=0,last_sequence=0,
               latest_latitude=NULL,latest_longitude=NULL,latest_speed=0,updated_at=?
               WHERE worker_name='generator'""",
            (utc_now(),),
        )
        if not preserve_history:
            connection.execute("DELETE FROM workflow_events")
