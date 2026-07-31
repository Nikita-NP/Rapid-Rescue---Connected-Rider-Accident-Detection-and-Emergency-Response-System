from __future__ import annotations

import pandas as pd

from src.auth.auth_service import authenticate_user, get_linked_user
from src.generator.ride_generator import RideGeneratorState, next_sensor_record
from src.hospitals.haversine import haversine_km
from src.runtime.database import init_db
from src.streaming.feature_engineering import engineer
from src.streaming.model_inference import predict_probabilities
from src.tracking.route_builder import realistic_transport_route


def test_accounts_and_bidirectional_link():
    init_db()
    assert authenticate_user("SOFIYA01", "RideGuard@123")
    assert authenticate_user("NIKITA01", "RideGuard@456")
    assert get_linked_user("SOFIYA01")["user_id"] == "NIKITA01"
    assert get_linked_user("NIKITA01")["user_id"] == "SOFIYA01"


def test_reading_sixteen_is_the_only_impact_and_movement_is_realistic():
    state = RideGeneratorState("RIDE_TEST", "SOFIYA01", 28.6139, 77.2090)
    rows = [next_sensor_record(state, 40.0, 2.0, 16) for _ in range(18)]
    assert all(row["Scenario_Phase"] == "RIDING" for row in rows[:15])
    assert rows[15]["Scenario_Phase"] == "IMPACT"
    assert sum(row["Scenario_Phase"] == "IMPACT" for row in rows) == 1
    distance_m = haversine_km(rows[10]["Latitude"], rows[10]["Longitude"], rows[11]["Latitude"], rows[11]["Longitude"]) * 1000
    assert 10.0 <= distance_m <= 12.4


def test_model_flags_impact_reading():
    state = RideGeneratorState("RIDE_MODEL", "NIKITA01", 28.6139, 77.2090)
    rows = [next_sensor_record(state, 40.0, 2.0, 16) for _ in range(16)]
    frame = engineer(pd.DataFrame(rows))
    probabilities, threshold, _ = predict_probabilities(frame)
    assert probabilities[15] >= threshold


def test_transport_ends_at_hospital():
    route = realistic_transport_route(28.6139, 77.2090, 28.625, 77.22, use_osrm=False)
    assert route[-1]["tracking_status"] == "REACHED_HOSPITAL"
    assert route[-1]["latitude"] == 28.625
    assert route[-1]["longitude"] == 77.22
