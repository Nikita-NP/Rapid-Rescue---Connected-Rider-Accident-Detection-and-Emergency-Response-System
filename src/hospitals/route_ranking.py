"""Rank OpenStreetMap hospital candidates by actual drivable road route.

The Overpass API finds authentic hospital map objects. Haversine distance is
used only as an inexpensive lower bound. OSRM's Table service then returns the
road distance and duration from the accident location to candidate hospitals.

The implementation processes candidates in Haversine order and stops only when
the best known road distance cannot be beaten by any unprocessed candidate:
road distance is always greater than or equal to straight-line distance. This
avoids the weak "top eight must be enough" assumption while keeping public API
usage bounded for the academic demonstration.
"""
from __future__ import annotations

import math
import time
from typing import Any

import requests

from src.common import load_config, utc_now
from src.hospitals.haversine import haversine_km

DEFAULT_OSRM_TABLE_URL = "https://router.project-osrm.org/table/v1/driving/"
USER_AGENT = "RideGuard-Academic-Impact-System/4.1 (route-aware hospital selection)"


def _valid_coordinate(latitude: float, longitude: float) -> bool:
    return (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90.0 <= latitude <= 90.0
        and -180.0 <= longitude <= 180.0
    )


def _normalise_candidates(
    origin_lat: float,
    origin_lon: float,
    candidates: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Validate, deduplicate and Haversine-sort hospital candidates."""
    normalised: list[dict[str, Any]] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            latitude = float(candidate["latitude"])
            longitude = float(candidate["longitude"])
            hospital_id = str(candidate["hospital_id"]).strip()
            hospital_name = str(candidate["hospital_name"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if not hospital_id or not hospital_name or not _valid_coordinate(latitude, longitude):
            continue
        if hospital_id in seen:
            continue
        seen.add(hospital_id)
        straight = haversine_km(origin_lat, origin_lon, latitude, longitude)
        enriched = dict(candidate)
        enriched.update({
            "latitude": latitude,
            "longitude": longitude,
            "straight_line_distance_km": straight,
            # Compatibility field. It is replaced by road distance after a
            # successful OSRM result.
            "distance_km": straight,
            "route_distance_km": None,
            "route_duration_minutes": None,
            "ranked_by": "HAVERSINE_PENDING_ROUTE",
            "route_provider": None,
            "route_verified_at": None,
            "route_ranking_complete": False,
        })
        normalised.append(enriched)
    return sorted(normalised, key=lambda item: item["straight_line_distance_km"])


def _table_request(
    origin_lat: float,
    origin_lon: float,
    destinations: list[tuple[float, float]],
    timeout: float,
    table_url: str,
) -> tuple[list[float | None], list[float | None]]:
    """Return road distances (m) and durations (s) for one source.

    The explicit ``destinations=1;2;...`` parameter is essential. Without it,
    OSRM also returns the source coordinate as destination zero, which shifts
    every result and can incorrectly assign a zero-metre route to the first
    hospital.
    """
    if not destinations:
        return [], []
    coordinates = [(origin_lat, origin_lon), *destinations]
    coordinate_text = ";".join(f"{lon:.7f},{lat:.7f}" for lat, lon in coordinates)
    destination_indexes = ";".join(str(index) for index in range(1, len(coordinates)))
    response = requests.get(
        table_url.rstrip("/") + "/" + coordinate_text,
        params={
            "sources": "0",
            "destinations": destination_indexes,
            "annotations": "distance,duration",
        },
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get("code") != "Ok":
        raise RuntimeError(f"OSRM table error: {payload.get('code') or 'unknown'}")
    distances = payload.get("distances")
    durations = payload.get("durations")
    if not isinstance(distances, list) or not distances or not isinstance(distances[0], list):
        raise RuntimeError("OSRM table response is missing distances")
    if not isinstance(durations, list) or not durations or not isinstance(durations[0], list):
        raise RuntimeError("OSRM table response is missing durations")
    distance_row = distances[0]
    duration_row = durations[0]
    if len(distance_row) != len(destinations) or len(duration_row) != len(destinations):
        raise RuntimeError("OSRM table response size does not match destinations")
    return distance_row, duration_row


def _request_with_retry(
    origin_lat: float,
    origin_lon: float,
    destinations: list[tuple[float, float]],
    timeout: float,
    table_url: str,
    retries: int,
    backoff_seconds: float,
) -> tuple[list[float | None], list[float | None]]:
    last_error: Exception | None = None
    for attempt in range(max(1, retries + 1)):
        try:
            return _table_request(origin_lat, origin_lon, destinations, timeout, table_url)
        except (requests.RequestException, RuntimeError, ValueError, TypeError) as exc:
            last_error = exc
            if attempt < retries:
                time.sleep(backoff_seconds * (2 ** attempt))
    raise RuntimeError(f"OSRM route matrix failed: {last_error}")


def _haversine_fallback(candidates: list[dict[str, Any]], reason: str) -> list[dict[str, Any]]:
    fallback: list[dict[str, Any]] = []
    for candidate in candidates:
        item = dict(candidate)
        item.update({
            "distance_km": item["straight_line_distance_km"],
            "route_distance_km": None,
            "route_duration_minutes": None,
            "ranked_by": "HAVERSINE_FALLBACK",
            "route_provider": None,
            "route_verified_at": None,
            "route_ranking_complete": False,
            "route_fallback_reason": reason,
        })
        fallback.append(item)
    return fallback


def rank_hospitals_by_route(
    origin_lat: float,
    origin_lon: float,
    candidates: list[dict[str, Any]],
    timeout: float | None = None,
) -> list[dict[str, Any]]:
    """Return authentic hospitals ordered by drivable road distance.

    When OSRM cannot prove a complete road-distance ranking, this function
    returns a clearly labelled Haversine fallback rather than pretending a
    partial matrix is definitive.
    """
    if not _valid_coordinate(float(origin_lat), float(origin_lon)):
        raise ValueError("Invalid accident coordinates for route ranking")
    prepared = _normalise_candidates(float(origin_lat), float(origin_lon), candidates)
    if not prepared:
        return []

    config = load_config()
    timeout = float(timeout if timeout is not None else config.get("osrm_timeout_seconds", 6))
    table_url = str(config.get("osrm_table_url", DEFAULT_OSRM_TABLE_URL))
    batch_size = max(1, int(config.get("osrm_table_batch_size", 20)))
    maximum = max(batch_size, int(config.get("osrm_max_candidates_for_ranking", 60)))
    retries = max(0, int(config.get("osrm_routing_retries", 1)))
    backoff = max(0.0, float(config.get("osrm_retry_backoff_seconds", 0.4)))

    candidates_to_route = prepared[:maximum]
    routed: list[dict[str, Any]] = []
    processed = 0
    best_route_km = math.inf
    proof_complete = False

    while processed < len(candidates_to_route):
        batch = candidates_to_route[processed : processed + batch_size]
        destinations = [(item["latitude"], item["longitude"]) for item in batch]
        try:
            distances_m, durations_s = _request_with_retry(
                float(origin_lat), float(origin_lon), destinations,
                timeout, table_url, retries, backoff,
            )
        except RuntimeError as exc:
            # A partial route matrix is not enough to claim the true nearest
            # hospital unless the lower-bound stopping proof was already met.
            return _haversine_fallback(prepared, str(exc))

        for candidate, distance_m, duration_s in zip(batch, distances_m, durations_s):
            if distance_m is None or duration_s is None:
                continue
            try:
                route_km = float(distance_m) / 1000.0
                route_minutes = float(duration_s) / 60.0
            except (TypeError, ValueError):
                continue
            if not math.isfinite(route_km) or not math.isfinite(route_minutes) or route_km < 0 or route_minutes < 0:
                continue
            item = dict(candidate)
            item.update({
                "distance_km": route_km,
                "route_distance_km": route_km,
                "route_duration_minutes": route_minutes,
                "ranked_by": "OSRM_ROAD_ROUTE",
                "route_provider": "OSRM",
                "route_verified_at": utc_now(),
                "route_ranking_complete": False,
                "route_fallback_reason": None,
            })
            routed.append(item)
            best_route_km = min(best_route_km, route_km)

        processed += len(batch)
        if routed:
            if processed >= len(prepared):
                proof_complete = True
                break
            next_lower_bound = prepared[processed]["straight_line_distance_km"]
            if next_lower_bound >= best_route_km:
                proof_complete = True
                break

    if not routed:
        return _haversine_fallback(prepared, "OSRM found no drivable route to the candidate hospitals")

    # If the configured cap was reached before the lower-bound proof, avoid a
    # false claim and fall back to straight-line ranking.
    if not proof_complete:
        return _haversine_fallback(
            prepared,
            "Route candidate limit reached before the nearest-road hospital could be proven",
        )

    routed.sort(key=lambda item: (item["route_distance_km"], item["route_duration_minutes"]))
    routed_ids = {item["hospital_id"] for item in routed}
    unrouted = [item for item in prepared if item["hospital_id"] not in routed_ids]
    for item in routed:
        item["route_ranking_complete"] = True
        item["route_candidates_evaluated"] = processed
    # Unreachable/unneeded hospitals remain a labelled fallback tail and can
    # never displace the proven road-route winner at index zero.
    return routed + _haversine_fallback(unrouted, "No OSRM route was required or available for this candidate")
