"""Build a road-aligned route for the rider before live generation starts."""
from __future__ import annotations

import math
import random
import time
from typing import Any

import requests

from src.common import load_config
from src.hospitals.haversine import haversine_km

OSRM_ROUTE_ENDPOINTS = (
    "https://router.project-osrm.org/route/v1/driving/",
    "https://routing.openstreetmap.de/routed-car/route/v1/driving/",
)


def _destination(latitude: float, longitude: float, distance_km: float, bearing_degrees: float) -> tuple[float, float]:
    earth_radius_km = 6371.0
    angular = distance_km / earth_radius_km
    bearing = math.radians(bearing_degrees)
    lat1 = math.radians(latitude)
    lon1 = math.radians(longitude)
    lat2 = math.asin(
        math.sin(lat1) * math.cos(angular)
        + math.cos(lat1) * math.sin(angular) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(angular) * math.cos(lat1),
        math.cos(angular) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), math.degrees(lon2)


def _route_request(
    start_lat: float,
    start_lon: float,
    end_lat: float,
    end_lon: float,
    timeout: float,
) -> tuple[list[tuple[float, float]], float]:
    errors: list[str] = []
    for base_url in OSRM_ROUTE_ENDPOINTS:
        url = base_url.rstrip("/") + "/" + f"{start_lon},{start_lat};{end_lon},{end_lat}"
        try:
            response = requests.get(
                url,
                params={
                    "overview": "full",
                    "geometries": "geojson",
                    "steps": "false",
                    "alternatives": "true",
                    "continue_straight": "true",
                },
                headers={"User-Agent": "Rapid-Rescue-Academic-Project/5.0"},
                timeout=(3.0, timeout),
            )
            response.raise_for_status()
            payload: dict[str, Any] = response.json()
            routes = payload.get("routes") or []
            if not routes:
                raise RuntimeError("No road route returned")
            # Select the shortest available drivable route. This keeps the
            # simulated rider on mapped roads and avoids crossing campuses.
            selected = min(routes, key=lambda route: float(route.get("distance") or math.inf))
            coordinates = selected["geometry"]["coordinates"]
            points = [(float(lat), float(lon)) for lon, lat in coordinates]
            if len(points) < 2:
                raise RuntimeError("Road route geometry is empty")
            return points, float(selected.get("distance") or 0.0) / 1000.0
        except (requests.RequestException, KeyError, IndexError, TypeError, ValueError, RuntimeError) as exc:
            errors.append(f"{base_url}: {exc}")
    raise RuntimeError("; ".join(errors[-2:]))


def build_rider_road_route(
    start_latitude: float,
    start_longitude: float,
    seed: int,
) -> tuple[list[tuple[float, float]], str]:
    """Return a mapped road route starting near the rider's GPS position.

    OSRM automatically snaps both coordinates to drivable roads. Several
    candidate destinations are tried so the generated route is long enough
    for a realistic 40 km/h ride. A network failure returns an empty route;
    the existing geodesic fallback then keeps the application operational.
    """
    config = load_config()
    timeout = float(config.get("rider_route_timeout_seconds", 4.0))
    total_budget = float(config.get("rider_route_total_budget_seconds", 12.0))
    target_km = float(config.get("rider_route_target_km", 5.0))
    minimum_km = float(config.get("rider_route_minimum_km", 2.5))
    started = time.monotonic()

    rng = random.Random(seed)
    bearings = [0.0, 45.0, 90.0, 135.0, 180.0, 225.0, 270.0, 315.0]
    rng.shuffle(bearings)
    distances = [target_km, target_km * 0.8, target_km * 1.2]

    best_points: list[tuple[float, float]] = []
    best_distance = math.inf
    for distance_km in distances:
        for bearing in bearings[:4]:
            if time.monotonic() - started >= total_budget:
                break
            end_lat, end_lon = _destination(start_latitude, start_longitude, distance_km, bearing)
            try:
                points, road_distance = _route_request(
                    start_latitude,
                    start_longitude,
                    end_lat,
                    end_lon,
                    timeout,
                )
            except RuntimeError:
                continue
            if road_distance >= minimum_km:
                score = abs(road_distance - target_km)
                if score < best_distance:
                    best_points = points
                    best_distance = score
                if score <= target_km * 0.20:
                    return best_points, "OPENSTREETMAP_ROAD_ROUTE"

    if best_points:
        return best_points, "OPENSTREETMAP_ROAD_ROUTE"
    return [], "GEODESIC_FALLBACK"


def route_length_km(points: list[tuple[float, float]]) -> float:
    return sum(
        haversine_km(a[0], a[1], b[0], b[1])
        for a, b in zip(points, points[1:])
    )
