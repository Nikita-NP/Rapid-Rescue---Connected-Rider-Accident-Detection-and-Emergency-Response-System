from __future__ import annotations

from pathlib import Path

from src.storage import history_service


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def test_completed_ride_is_available_from_runtime_state(monkeypatch):
    ride = {
        "ride_id": "RIDE_TEST",
        "rider_id": "SOFIYA01",
        "rider_name": "Sofiya",
        "linked_user_id": "NIKITA01",
        "start_time": "2026-07-30T01:00:00Z",
        "stop_time": "2026-07-30T01:05:00Z",
        "ride_status": "EMERGENCY_RESOLVED",
        "start_latitude": 28.61,
        "start_longitude": 77.36,
        "latest_latitude": 28.62,
        "latest_longitude": 77.37,
        "updated_at": "2026-07-30T01:05:00Z",
    }
    alert = {"alert_id": "ALT_TEST"}
    hospital = {
        "hospital_name": "Fortis Hospital",
        "source": "OPENSTREETMAP_LIVE",
        "distance_km": 1.2,
        "straight_line_distance_km": 0.9,
        "route_distance_km": 1.26,
        "route_duration_minutes": 2.0,
        "ranking_method": "OSRM_ROAD_ROUTE",
    }
    tracking = {"tracking_status": "REACHED_HOSPITAL"}

    def fake_query_all(sql, params=()):
        if "FROM active_rides" in sql:
            return [ride]
        if "FROM user_notifications" in sql:
            return [{"notification_id": "NTF1"}]
        return []

    def fake_query_one(sql, params=()):
        if "FROM active_alerts" in sql:
            return alert
        if "FROM hospital_assignments" in sql:
            return hospital
        if "FROM active_tracking" in sql:
            return tracking
        return None

    monkeypatch.setattr(history_service, "query_all", fake_query_all)
    monkeypatch.setattr(history_service, "query_one", fake_query_one)

    rows = history_service._runtime_completed_rows()
    assert len(rows) == 1
    assert rows[0]["Ride_ID"] == "RIDE_TEST"
    assert rows[0]["Hospital_Name"] == "Fortis Hospital"
    assert rows[0]["Tracking_Result"] == "REACHED_HOSPITAL"


def test_ui_contains_session_scoped_state_and_safe_error_handling():
    source = (PROJECT_ROOT / "app" / "streamlit_app.py").read_text(encoding="utf-8")
    assert "def get_session_focus_ride" in source
    assert "def session_events" in source
    assert "def session_notifications" in source
    assert "Start a ride before requesting emergency help." in source
    assert "Manual help requires an active ride" not in source
    assert "UTC\")" not in source


def test_streamlit_hides_raw_tracebacks():
    config = (PROJECT_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert 'showErrorDetails = "none"' in config
