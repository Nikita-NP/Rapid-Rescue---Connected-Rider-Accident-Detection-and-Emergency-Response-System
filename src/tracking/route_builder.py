"""Road-route and geospatial fallback transport interpolation."""
from __future__ import annotations

import math
from typing import Any

import requests

from src.common import load_config
from src.hospitals.haversine import haversine_km

OSRM_ROUTE_ENDPOINTS = (
    "https://router.project-osrm.org/route/v1/driving/",
    "https://routing.openstreetmap.de/routed-car/route/v1/driving/",
)


def _linear_polyline(start_lat: float, start_lon: float, end_lat: float, end_lon: float) -> list[tuple[float, float]]:
    return [(start_lat, start_lon), (end_lat, end_lon)]


def _osrm_polyline(start_lat: float, start_lon: float, end_lat: float, end_lon: float) -> list[tuple[float, float]]:
    timeout = float(load_config().get("osrm_timeout_seconds", 6))
    configured = str(load_config().get("osrm_route_url", "")).strip()
    endpoints = ([configured] if configured else []) + [
        endpoint for endpoint in OSRM_ROUTE_ENDPOINTS if endpoint != configured
    ]
    errors: list[str] = []
    for base_url in endpoints:
        url = base_url.rstrip("/") + "/" + f"{start_lon},{start_lat};{end_lon},{end_lat}"
        try:
            response = requests.get(
                url,
                params={
                    "overview": "full",
                    "geometries": "geojson",
                    "steps": "false",
                    "alternatives": "true",
                },
                headers={"User-Agent": "Rapid-Rescue-Academic-Project/5.0"},
                timeout=(3.0, timeout),
            )
            response.raise_for_status()
            payload = response.json()
            routes = payload.get("routes") or []
            if not routes:
                raise RuntimeError("No route returned")
            # Choose the shortest available driving route for transport.
            selected = min(routes, key=lambda route: float(route.get("distance") or math.inf))
            coordinates = selected["geometry"]["coordinates"]
            points = [(float(lat), float(lon)) for lon, lat in coordinates]
            if len(points) < 2:
                raise RuntimeError("OSRM returned an empty route")
            return points
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError, RuntimeError) as exc:
            errors.append(f"{base_url}: {exc}")
    raise RuntimeError("; ".join(errors[-2:]))


def _resample(polyline: list[tuple[float, float]], metres_per_step: float) -> list[tuple[float, float]]:
    result = [polyline[0]]
    carry = 0.0
    current = polyline[0]
    for target in polyline[1:]:
        segment_m = haversine_km(current[0], current[1], target[0], target[1]) * 1000.0
        if segment_m <= 1e-6:
            current = target
            continue
        consumed = 0.0
        while carry + (segment_m - consumed) >= metres_per_step:
            needed = metres_per_step - carry
            fraction = (consumed + needed) / segment_m
            lat = current[0] + (target[0] - current[0]) * fraction
            lon = current[1] + (target[1] - current[1]) * fraction
            result.append((lat, lon))
            consumed += needed
            carry = 0.0
        carry += segment_m - consumed
        current = target
    if result[-1] != polyline[-1]:
        result.append(polyline[-1])
    return result


def _stage_points(
    start_lat: float,
    start_lon: float,
    total_km: float,
    route_source: str,
    stage_durations: dict[str, int],
) -> list[dict[str, float | str]]:
    route: list[dict[str, float | str]] = []
    ordered = (
        "AMBULANCE_NOTIFIED",
        "AMBULANCE_EN_ROUTE",
        "AMBULANCE_ARRIVED",
        "PATIENT_ABOARD",
    )
    for status in ordered:
        duration = max(1, int(stage_durations.get(status, 1)))
        for _ in range(duration):
            route.append({
                "latitude": start_lat,
                "longitude": start_lon,
                "remaining_distance_km": total_km,
                "travelled_distance_km": 0.0,
                "progress_percent": 0.0,
                "tracking_status": status,
                "route_source": route_source,
            })
    return route


def realistic_transport_route(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    speed_kmh: float = 40.0,
    stationary_seconds: int | None = None,
    use_osrm: bool = True,
    stage_durations: dict[str, int] | None = None,
) -> list[dict[str, float | str]]:
    """Create one point per second along the shortest available road route.

    Status stages use separate durations so notifications, ambulance arrival,
    boarding and hospital transport never receive the same unrealistic time.
    """
    route_source = "GEOSPATIAL_LINEAR_FALLBACK"
    polyline = _linear_polyline(start_lat, start_lon, end_lat, end_lon)
    if use_osrm:
        try:
            polyline = _osrm_polyline(start_lat, start_lon, end_lat, end_lon)
            route_source = "OPENSTREETMAP_OSRM"
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError, RuntimeError):
            pass

    metres_per_second = max(1.0, speed_kmh / 3.6)
    moving_points = _resample(polyline, metres_per_second)
    total_km = sum(
        haversine_km(a[0], a[1], b[0], b[1])
        for a, b in zip(moving_points, moving_points[1:])
    )

    if stage_durations is None:
        if stationary_seconds is not None:
            # Backward-compatible use in older tests/callers.
            stage_durations = {
                "AMBULANCE_NOTIFIED": max(1, stationary_seconds // 4),
                "AMBULANCE_EN_ROUTE": max(1, stationary_seconds // 4),
                "AMBULANCE_ARRIVED": max(1, stationary_seconds // 4),
                "PATIENT_ABOARD": max(1, stationary_seconds - 3 * max(1, stationary_seconds // 4)),
            }
        else:
            config = load_config()
            stage_durations = {
                "AMBULANCE_NOTIFIED": int(config.get("ambulance_notified_seconds", 5)),
                "AMBULANCE_EN_ROUTE": int(config.get("ambulance_en_route_seconds", 25)),
                "AMBULANCE_ARRIVED": int(config.get("ambulance_arrived_seconds", 8)),
                "PATIENT_ABOARD": int(config.get("patient_boarding_seconds", 12)),
            }

    route = _stage_points(
        start_lat,
        start_lon,
        total_km,
        route_source,
        stage_durations,
    )

    travelled = 0.0
    for index, point in enumerate(moving_points[1:], start=1):
        previous = moving_points[index - 1]
        travelled += haversine_km(previous[0], previous[1], point[0], point[1])
        remaining = max(0.0, total_km - travelled)
        final = index == len(moving_points) - 1
        route.append({
            "latitude": point[0],
            "longitude": point[1],
            "remaining_distance_km": 0.0 if final else remaining,
            "travelled_distance_km": total_km if final else travelled,
            "progress_percent": 100.0 if final else min(99.9, travelled / max(total_km, 1e-9) * 100.0),
            "tracking_status": "REACHED_HOSPITAL" if final else "TRANSPORTING_TO_HOSPITAL",
            "route_source": route_source,
        })

    if not moving_points[1:]:
        route.append({
            "latitude": end_lat,
            "longitude": end_lon,
            "remaining_distance_km": 0.0,
            "travelled_distance_km": total_km,
            "progress_percent": 100.0,
            "tracking_status": "REACHED_HOSPITAL",
            "route_source": route_source,
        })
    return route
