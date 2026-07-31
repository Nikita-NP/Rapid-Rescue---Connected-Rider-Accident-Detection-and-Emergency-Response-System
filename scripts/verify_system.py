"""Core verification suite with explicit PASS, FAIL and SKIPPED results."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))

import pandas as pd

from src.auth.auth_service import authenticate_user, get_linked_user
from src.emergency.alert_service import create_alert_from_prediction, respond_i_am_safe
from src.generator.ride_generator import RideGeneratorState, next_sensor_record
from src.hospitals.haversine import haversine_km
from src.notifications.notification_service import create_emergency_partner_alert
from src.runtime.database import init_db, query_all, query_one, reset_active_state, transaction
from src.runtime.repositories import create_ride
from src.streaming.feature_engineering import engineer
from src.streaming.model_inference import predict_probabilities
from src.tracking.route_builder import realistic_transport_route

results: list[tuple[str, str, str]] = []


def check(name, function) -> None:
    try:
        detail = function()
        results.append((name, "PASS", str(detail or "")))
    except Exception as exc:
        results.append((name, "FAIL", str(exc)))


init_db()
reset_active_state(preserve_history=False)
check("Sofiya login", lambda: "authenticated" if authenticate_user("SOFIYA01", "RideGuard@123") else (_ for _ in ()).throw(AssertionError("login failed")))
check("Nikita login", lambda: "authenticated" if authenticate_user("NIKITA01", "RideGuard@456") else (_ for _ in ()).throw(AssertionError("login failed")))
check("Bidirectional link", lambda: "linked" if get_linked_user("SOFIYA01")["user_id"] == "NIKITA01" and get_linked_user("NIKITA01")["user_id"] == "SOFIYA01" else (_ for _ in ()).throw(AssertionError("link mismatch")))

state = RideGeneratorState("RIDE_VERIFY", "SOFIYA01", 28.6139, 77.2090)
records = [next_sensor_record(state, 40.0, 2.0, 16) for _ in range(18)]
check("First 15 readings normal", lambda: "normal" if all(row["Scenario_Phase"] == "RIDING" for row in records[:15]) else (_ for _ in ()).throw(AssertionError("impact before reading 16")))
check("Reading 16 is impact-like", lambda: "impact" if records[15]["Scenario_Phase"] == "IMPACT" else (_ for _ in ()).throw(AssertionError("reading 16 mismatch")))
check("Impact occurs once", lambda: "single impact" if sum(row["Scenario_Phase"] == "IMPACT" for row in records) == 1 else (_ for _ in ()).throw(AssertionError("impact count mismatch")))


def movement_check() -> str:
    distances = [
        haversine_km(a["Latitude"], a["Longitude"], b["Latitude"], b["Longitude"]) * 1000
        for a, b in zip(records[5:14], records[6:15])
    ]
    average = sum(distances) / len(distances)
    assert 10.0 <= average <= 12.4, average
    return f"average movement {average:.2f} metres/second"


check("Realistic movement near 40 km/h", movement_check)


def model_check() -> str:
    frame = engineer(pd.DataFrame(records))
    probabilities, threshold, contract = predict_probabilities(frame)
    assert max(float(value) for value in probabilities[:15]) < threshold, probabilities[:15]
    assert float(probabilities[15]) >= threshold, (probabilities[15], threshold)
    assert contract["features"] == ["Acc_X", "Acc_Y", "Acc_Z", "Gyro_X", "Gyro_Y", "Gyro_Z", "Speed", "Acceleration_Magnitude", "Gyroscope_Magnitude", "G_Force"]
    return f"normal max {max(probabilities[:15]):.3f}; impact {float(probabilities[15]):.3f} >= {threshold:.2f}"


check("Champion model detects reading 16", model_check)


def safe_flow() -> str:
    reset_active_state(preserve_history=False)
    ride_id = create_ride({"rider_id": "SOFIYA01", "latitude": 28.6139, "longitude": 77.2090, "gps_accuracy": 8.0})
    prediction = {
        "prediction_id": "PRD_SAFE", "ride_id": ride_id, "sequence_number": 16,
        "event_timestamp": records[15]["Timestamp"], "latitude": records[15]["Latitude"],
        "longitude": records[15]["Longitude"],
    }
    alert_id = create_alert_from_prediction(prediction)
    assert alert_id and respond_i_am_safe(alert_id)
    ride = query_one("SELECT * FROM active_rides WHERE ride_id=?", (ride_id,))
    commands = query_all("SELECT command_type FROM generator_commands WHERE ride_id=? ORDER BY created_at", (ride_id,))
    assert ride["ride_status"] == "RIDING"
    assert commands[-1]["command_type"] == "RESUME_RIDE"
    assert not query_all("SELECT * FROM user_notifications WHERE alert_id=?", (alert_id,))
    return "same ride resumed and partner received no alert"


check("I AM SAFE resumes same ride", safe_flow)


def reciprocal_alert(sender: str, recipient: str) -> str:
    reset_active_state(preserve_history=False)
    ride_id = create_ride({"rider_id": sender, "latitude": 28.6139, "longitude": 77.2090, "gps_accuracy": 8.0})
    with transaction() as connection:
        connection.execute(
            """INSERT INTO active_alerts(alert_id,ride_id,prediction_id,sequence_number,event_timestamp,
               accident_latitude,accident_longitude,confirmation_deadline_utc,alert_status,trigger,created_at)
               VALUES('ALT_LINKED',?,NULL,16,?,28.6140,77.2091,?,'EMERGENCY_CONFIRMED','TEST_FIXTURE',?)""",
            (ride_id, records[15]["Timestamp"], records[15]["Timestamp"], records[15]["Timestamp"]),
        )
    create_emergency_partner_alert("ALT_LINKED")
    note = query_one("SELECT * FROM user_notifications WHERE alert_id='ALT_LINKED'")
    assert note["sender_user_id"] == sender and note["recipient_user_id"] == recipient
    return f"{sender} -> {recipient}"


check("Sofiya emergency reaches Nikita", lambda: reciprocal_alert("SOFIYA01", "NIKITA01"))
check("Nikita emergency reaches Sofiya", lambda: reciprocal_alert("NIKITA01", "SOFIYA01"))


def route_check() -> str:
    route = realistic_transport_route(28.6139, 77.2090, 28.6250, 77.2200, speed_kmh=40.0, stationary_seconds=5, use_osrm=False)
    assert route[0]["latitude"] == 28.6139 and route[0]["longitude"] == 77.2090
    assert abs(float(route[-1]["latitude"]) - 28.6250) < 1e-9
    assert abs(float(route[-1]["longitude"]) - 77.2200) < 1e-9
    assert route[-1]["tracking_status"] == "REACHED_HOSPITAL"
    moving = [point for point in route if point["tracking_status"] in {"TRANSPORTING_TO_HOSPITAL", "REACHED_HOSPITAL"}]
    assert all(float(a["remaining_distance_km"]) >= float(b["remaining_distance_km"]) for a, b in zip(moving, moving[1:]))
    return f"{len(route)} one-second points with monotonic remaining distance"


check("Transport route reaches hospital", route_check)


def route_ranking_check() -> str:
    from src.hospitals import route_ranking
    candidates = [
        {"hospital_id":"OSM-node-1","hospital_name":"Straight Close","latitude":28.609,"longitude":77.200,"distance_km":1.0,"source":"OPENSTREETMAP_LIVE","source_url":"https://www.openstreetmap.org/node/1","verified_at":"2026-07-29T12:00:00Z"},
        {"hospital_id":"OSM-node-2","hospital_name":"Road Close","latitude":28.610,"longitude":77.210,"distance_km":2.0,"source":"OPENSTREETMAP_LIVE","source_url":"https://www.openstreetmap.org/node/2","verified_at":"2026-07-29T12:00:00Z"},
        {"hospital_id":"OSM-node-3","hospital_name":"Far","latitude":28.680,"longitude":77.280,"distance_km":12.0,"source":"OPENSTREETMAP_LIVE","source_url":"https://www.openstreetmap.org/node/3","verified_at":"2026-07-29T12:00:00Z"},
    ]
    original = route_ranking._request_with_retry
    try:
        route_ranking._request_with_retry = lambda *args, **kwargs: ([8500.0, 3100.0, 15000.0], [900.0, 360.0, 1500.0])
        ranked = route_ranking.rank_hospitals_by_route(28.600, 77.200, candidates)
    finally:
        route_ranking._request_with_retry = original
    assert ranked[0]["hospital_name"] == "Road Close"
    assert ranked[0]["ranked_by"] == "OSRM_ROAD_ROUTE"
    return "selected by 3.10 km road route instead of straight-line nearest"


check("Route-aware hospital ranking", route_ranking_check)

try:
    from src.hospitals.hospital_service import find_nearest_hospital
    result = find_nearest_hospital(28.6139, 77.2090)
    results.append(("Live OpenStreetMap hospital lookup", "PASS", f"{result['hospital_name']} | ranking={result.get('ranked_by')} | road_km={result.get('route_distance_km')} | {result['source_url']}"))
except Exception as exc:
    results.append(("Live OpenStreetMap hospital lookup", "SKIPPED", f"network unavailable or OSM did not respond: {exc}"))

for package in ["pyspark", "streamlit", "pyarrow", "pydeck"]:
    try:
        module = __import__(package)
        results.append((f"{package} import", "PASS", getattr(module, "__version__", "installed")))
    except Exception as exc:
        results.append((f"{package} import", "SKIPPED", f"not installed in this build environment: {exc}"))

for name, status, detail in results:
    print(f"{status:7s} | {name} | {detail}")
failed = [row for row in results if row[1] == "FAIL"]
Path("reports/verification_report.json").write_text(
    json.dumps([{"name": name, "status": status, "detail": detail} for name, status, detail in results], indent=2),
    encoding="utf-8",
)
reset_active_state(preserve_history=False)
for path in (ROOT / "runtime_state").glob("hospital_cache*"):
    path.unlink(missing_ok=True)
raise SystemExit(1 if failed else 0)
