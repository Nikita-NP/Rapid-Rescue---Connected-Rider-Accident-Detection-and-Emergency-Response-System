from __future__ import annotations

from pathlib import Path

from src.auth.auth_service import get_linked_user
from src.generator.ride_generator import RideGeneratorState, next_sensor_record
from src.runtime.database import init_db
from src.tracking.route_builder import realistic_transport_route

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_rider_follows_supplied_road_geometry():
    route = [
        (28.6000000, 77.2000000),
        (28.6000000, 77.2010000),
        (28.6010000, 77.2010000),
    ]
    state = RideGeneratorState(
        "RIDE_ROAD",
        "SOFIYA01",
        28.5995,
        77.1995,
        road_route=route,
        route_source="OPENSTREETMAP_ROAD_ROUTE",
    )
    rows = [next_sensor_record(state, 40.0, 0.0, 16) for _ in range(16)]
    assert all(abs(row["Latitude"] - 28.6000000) < 1e-5 for row in rows[:8])
    assert rows[10]["Longitude"] >= rows[7]["Longitude"]
    assert rows[15]["Scenario_Phase"] == "IMPACT"
    assert rows[15]["Route_Source"] == "OPENSTREETMAP_ROAD_ROUTE"


def test_transport_statuses_have_separate_realistic_intervals():
    route = realistic_transport_route(
        28.6000,
        77.2000,
        28.6020,
        77.2040,
        speed_kmh=40.0,
        use_osrm=False,
        stage_durations={
            "AMBULANCE_NOTIFIED": 5,
            "AMBULANCE_EN_ROUTE": 25,
            "AMBULANCE_ARRIVED": 8,
            "PATIENT_ABOARD": 12,
        },
    )
    statuses = [point["tracking_status"] for point in route]
    assert statuses[:5] == ["AMBULANCE_NOTIFIED"] * 5
    assert statuses[5:30] == ["AMBULANCE_EN_ROUTE"] * 25
    assert statuses[30:38] == ["AMBULANCE_ARRIVED"] * 8
    assert statuses[38:50] == ["PATIENT_ABOARD"] * 12
    assert statuses[-1] == "REACHED_HOSPITAL"


def test_family_details_are_seeded_bidirectionally(tmp_path, monkeypatch):
    from src.runtime import database
    from src.auth import auth_service

    db_path = tmp_path / "family.db"
    database.init_db(db_path)
    monkeypatch.setattr(auth_service, "query_one", lambda sql, params=(): database.query_one(sql, params, db_path))

    nikita = auth_service.get_linked_user("SOFIYA01")
    sofiya = auth_service.get_linked_user("NIKITA01")
    assert nikita["rider_name"] == "Nikita"
    assert nikita["contact_number"] == "+91 90000 00002"
    assert sofiya["rider_name"] == "Sofiya"
    assert sofiya["contact_number"] == "+91 90000 00001"


def test_ui_contains_only_requested_visibility_and_popup_updates():
    source = (PROJECT_ROOT / "app" / "streamlit_app.py").read_text(encoding="utf-8")
    assert '"Family Details"' in source
    assert "Alert sent to hospital, ambulance and emergency contacts." in source
    assert "deadline <= datetime.now(timezone.utc)" in source
    assert '[data-testid="stToolbar"]' in source
    assert '[data-testid="stStatusWidget"]' in source
    assert '"radius": 24' in source
    assert '"radius": 30' in source
    assert '"radius": 32' in source
    assert '%I:%M:%S %p' in source


def test_rider_route_uses_shortest_osrm_alternative(monkeypatch):
    from src.tracking import ride_route

    class Response:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {
                "routes": [
                    {"distance": 5200.0, "geometry": {"coordinates": [[77.20, 28.60], [77.25, 28.64]]}},
                    {"distance": 4100.0, "geometry": {"coordinates": [[77.20, 28.60], [77.22, 28.61]]}},
                ]
            }

    monkeypatch.setattr(ride_route.requests, "get", lambda *args, **kwargs: Response())
    points, distance = ride_route._route_request(28.60, 77.20, 28.61, 77.22, 2.0)
    assert distance == 4.1
    assert points[-1] == (28.61, 77.22)
