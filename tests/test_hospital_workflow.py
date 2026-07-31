from __future__ import annotations

from src.emergency import workflow_worker
from src.emergency.alert_service import create_alert_from_prediction
from src.runtime.database import init_db, query_one, reset_active_state
from src.runtime.repositories import create_ride


def test_route_fields_are_persisted_and_used_for_tracking(monkeypatch):
    init_db()
    reset_active_state(preserve_history=False)
    ride_id = create_ride({
        "rider_id": "SOFIYA01",
        "latitude": 28.6139,
        "longitude": 77.2090,
        "gps_accuracy": 5.0,
    })
    alert_id = create_alert_from_prediction({
        "prediction_id": "PRD_ROUTE_WORKFLOW",
        "ride_id": ride_id,
        "sequence_number": 16,
        "event_timestamp": "2026-07-29T12:00:00Z",
        "latitude": 28.6140,
        "longitude": 77.2091,
    })
    assert alert_id
    assert workflow_worker.confirm_emergency(alert_id, "TEST_ROUTE")

    monkeypatch.setattr(
        workflow_worker,
        "find_nearest_hospital",
        lambda latitude, longitude: {
            "hospital_id": "OSM-node-999",
            "hospital_name": "Verified Route Hospital",
            "latitude": 28.6300,
            "longitude": 77.2400,
            "address": "Mapped address",
            "phone": None,
            "distance_km": 4.2,
            "straight_line_distance_km": 3.0,
            "route_distance_km": 4.2,
            "route_duration_minutes": 8.5,
            "ranked_by": "OSRM_ROAD_ROUTE",
            "route_provider": "OSRM",
            "source": "OPENSTREETMAP_LIVE",
            "source_url": "https://www.openstreetmap.org/node/999",
            "verified_at": "2026-07-29T12:00:01Z",
        },
    )

    alert = query_one("SELECT * FROM active_alerts WHERE alert_id=?", (alert_id,))
    workflow_worker._progress_emergency(alert)

    assignment = query_one("SELECT * FROM hospital_assignments WHERE alert_id=?", (alert_id,))
    assert assignment is not None
    assert assignment["route_distance_km"] == 4.2
    assert assignment["straight_line_distance_km"] == 3.0
    assert assignment["route_duration_minutes"] == 8.5
    assert assignment["ranking_method"] == "OSRM_ROAD_ROUTE"
    assert assignment["route_provider"] == "OSRM"

    tracking = query_one("SELECT * FROM active_tracking WHERE alert_id=?", (alert_id,))
    assert tracking is not None
    assert tracking["remaining_distance_km"] == 4.2
    reset_active_state(preserve_history=False)
