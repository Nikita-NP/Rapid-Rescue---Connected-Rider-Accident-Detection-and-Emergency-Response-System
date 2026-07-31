from __future__ import annotations

from typing import Any

import requests

from src.hospitals import route_ranking


def _candidate(hospital_id: str, name: str, latitude: float, longitude: float, distance_km: float) -> dict[str, Any]:
    return {
        "hospital_id": hospital_id,
        "hospital_name": name,
        "latitude": latitude,
        "longitude": longitude,
        "distance_km": distance_km,
        "source": "OPENSTREETMAP_LIVE",
        "source_url": f"https://www.openstreetmap.org/node/{hospital_id.split('-')[-1]}",
        "verified_at": "2026-07-29T12:00:00Z",
    }


def test_table_request_excludes_origin_from_destinations(monkeypatch):
    captured: dict[str, Any] = {}

    class Response:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, Any]:
            return {"code": "Ok", "distances": [[2400.0, 5100.0]], "durations": [[300.0, 600.0]]}

    def fake_get(url, params, headers, timeout):
        captured.update({"url": url, "params": params, "timeout": timeout})
        return Response()

    monkeypatch.setattr(route_ranking.requests, "get", fake_get)
    distances, durations = route_ranking._table_request(
        28.6, 77.2, [(28.61, 77.21), (28.62, 77.22)], 4.0,
        "https://router.project-osrm.org/table/v1/driving/",
    )
    assert captured["params"]["sources"] == "0"
    assert captured["params"]["destinations"] == "1;2"
    assert distances == [2400.0, 5100.0]
    assert durations == [300.0, 600.0]


def test_route_distance_can_select_second_straight_line_hospital(monkeypatch):
    candidates = [
        _candidate("OSM-node-1", "Across River Hospital", 28.609, 77.200, 1.0),
        _candidate("OSM-node-2", "Direct Road Hospital", 28.610, 77.210, 2.0),
        _candidate("OSM-node-3", "Far Hospital", 28.680, 77.280, 12.0),
    ]

    def fake_request(*args, **kwargs):
        # First hospital is close in a straight line but requires a long road detour.
        return [8500.0, 3100.0, 15000.0], [900.0, 360.0, 1500.0]

    monkeypatch.setattr(route_ranking, "_request_with_retry", fake_request)
    ranked = route_ranking.rank_hospitals_by_route(28.600, 77.200, candidates)
    assert ranked[0]["hospital_name"] == "Direct Road Hospital"
    assert ranked[0]["route_distance_km"] == 3.1
    assert ranked[0]["ranked_by"] == "OSRM_ROAD_ROUTE"
    assert ranked[0]["route_ranking_complete"] is True


def test_haversine_fallback_is_explicit_on_osrm_failure(monkeypatch):
    candidates = [
        _candidate("OSM-node-1", "Hospital A", 28.609, 77.200, 1.0),
        _candidate("OSM-node-2", "Hospital B", 28.620, 77.220, 2.0),
    ]

    def fail(*args, **kwargs):
        raise RuntimeError("network unavailable")

    monkeypatch.setattr(route_ranking, "_request_with_retry", fail)
    ranked = route_ranking.rank_hospitals_by_route(28.600, 77.200, candidates)
    assert ranked[0]["hospital_name"] == "Hospital A"
    assert ranked[0]["ranked_by"] == "HAVERSINE_FALLBACK"
    assert ranked[0]["route_distance_km"] is None
    assert "network unavailable" in ranked[0]["route_fallback_reason"]
