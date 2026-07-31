from __future__ import annotations

from src.hospitals.overpass_client import _normalise_overpass_results


def test_normalise_authentic_osm_hospital():
    payload = {
        "elements": [
            {
                "type": "node",
                "id": 123,
                "lat": 28.62,
                "lon": 77.36,
                "tags": {
                    "amenity": "hospital",
                    "name": "Verified Hospital",
                    "emergency": "yes",
                },
            }
        ]
    }
    rows = _normalise_overpass_results(payload, 28.619, 77.363)
    assert len(rows) == 1
    assert rows[0]["hospital_id"] == "OSM-node-123"
    assert rows[0]["hospital_name"] == "Verified Hospital"
    assert rows[0]["source"] == "OPENSTREETMAP_LIVE"
