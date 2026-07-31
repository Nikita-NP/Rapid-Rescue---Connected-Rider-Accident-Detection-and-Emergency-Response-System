"""Transport tracking point helper."""
from __future__ import annotations

from typing import Any

from src.common import utc_now


def tracking_record(tracking: dict[str, Any], point: dict[str, Any], sequence: int, final: bool) -> dict[str, Any]:
    status = "REACHED_HOSPITAL" if final else str(point["tracking_status"])
    return {
        "Tracking_ID": tracking["tracking_id"],
        "Alert_ID": tracking["alert_id"],
        "Ride_ID": tracking["ride_id"],
        "Timestamp": utc_now(),
        "Sequence_Number": sequence,
        "Latitude": round(float(point["latitude"]), 7),
        "Longitude": round(float(point["longitude"]), 7),
        "Remaining_Distance_KM": round(float(point["remaining_distance_km"]), 6),
        "Travelled_Distance_KM": round(float(point["travelled_distance_km"]), 6),
        "Progress_Percent": round(float(point["progress_percent"]), 2),
        "Tracking_Status": status,
        "Route_Source": str(point.get("route_source") or tracking.get("route_source") or "GEOSPATIAL_LINEAR_FALLBACK"),
    }
