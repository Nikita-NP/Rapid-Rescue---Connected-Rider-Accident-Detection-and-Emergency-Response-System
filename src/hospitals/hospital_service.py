"""Authentic hospital selection using OpenStreetMap plus road-route ranking."""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from typing import Any

from src.common import PROJECT_ROOT, load_config, parse_utc, utc_now
from src.hospitals.haversine import haversine_km
from src.hospitals.overpass_client import search_hospitals
from src.hospitals.route_ranking import rank_hospitals_by_route

CACHE_PATH = PROJECT_ROOT / "runtime_state" / "hospital_cache.json"
CACHE_VERSION = 2


def _read_cache() -> list[dict[str, Any]]:
    if not CACHE_PATH.exists():
        return []
    try:
        payload = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        return payload if isinstance(payload, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _write_cache(entries: list[dict[str, Any]]) -> None:
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CACHE_PATH.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(entries[-100:], indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary.replace(CACHE_PATH)


def cache_hospitals(
    query_latitude: float,
    query_longitude: float,
    candidates: list[dict[str, Any]],
    selected: dict[str, Any],
) -> None:
    """Cache authentic OSM candidates, not only one previously selected item."""
    entries = _read_cache()
    entries.append({
        "cache_version": CACHE_VERSION,
        "query_latitude": float(query_latitude),
        "query_longitude": float(query_longitude),
        "saved_at": utc_now(),
        "selected_hospital_id": selected.get("hospital_id"),
        "candidates": candidates[:60],
    })
    _write_cache(entries)


def _valid_cached_candidate(candidate: dict[str, Any]) -> dict[str, Any] | None:
    try:
        hospital_id = str(candidate["hospital_id"])
        hospital_name = str(candidate["hospital_name"]).strip()
        latitude = float(candidate["latitude"])
        longitude = float(candidate["longitude"])
        source_url = str(candidate["source_url"])
    except (KeyError, TypeError, ValueError):
        return None
    if (
        not hospital_name
        or not hospital_id.startswith("OSM-")
        or "openstreetmap.org" not in source_url
        or not (-90 <= latitude <= 90 and -180 <= longitude <= 180)
    ):
        return None
    cleaned = dict(candidate)
    cleaned.update({
        "hospital_id": hospital_id,
        "hospital_name": hospital_name,
        "latitude": latitude,
        "longitude": longitude,
        "source_url": source_url,
    })
    return cleaned


def nearest_cached_hospital(latitude: float, longitude: float) -> dict[str, Any] | None:
    """Re-rank recent authentic cached candidates for the current origin."""
    config = load_config()
    max_age = timedelta(days=int(config.get("hospital_cache_max_age_days", 30)))
    search_radius = float(config.get("hospital_cache_search_radius_km", 25))
    now = datetime.now(timezone.utc)
    by_id: dict[str, dict[str, Any]] = {}

    for entry in _read_cache():
        saved_at = parse_utc(entry.get("saved_at"))
        try:
            query_distance = haversine_km(
                latitude,
                longitude,
                float(entry["query_latitude"]),
                float(entry["query_longitude"]),
            )
        except (KeyError, TypeError, ValueError):
            continue
        if not saved_at or now - saved_at > max_age or query_distance > search_radius:
            continue

        raw_candidates = entry.get("candidates")
        if not isinstance(raw_candidates, list):
            # Backward compatibility with the earlier one-hospital cache.
            legacy = entry.get("hospital")
            raw_candidates = [legacy] if isinstance(legacy, dict) else []
        for raw in raw_candidates:
            if not isinstance(raw, dict):
                continue
            candidate = _valid_cached_candidate(raw)
            if not candidate:
                continue
            candidate["source"] = "OPENSTREETMAP_CACHE"
            candidate["verified_at"] = entry["saved_at"]
            candidate["straight_line_distance_km"] = haversine_km(
                latitude, longitude, candidate["latitude"], candidate["longitude"]
            )
            candidate["distance_km"] = candidate["straight_line_distance_km"]
            previous = by_id.get(candidate["hospital_id"])
            if previous is None or str(candidate["verified_at"]) > str(previous.get("verified_at") or ""):
                by_id[candidate["hospital_id"]] = candidate

    if not by_id:
        return None
    ranked = rank_hospitals_by_route(latitude, longitude, list(by_id.values()))
    if not ranked:
        return None
    selected = dict(ranked[0])
    selected["source"] = "OPENSTREETMAP_CACHE"
    return selected


def find_nearest_hospital(
    latitude: float,
    longitude: float,
    force_cache: bool | None = None,
) -> dict[str, Any]:
    """Return a genuine named hospital selected by road route where available."""
    config = load_config()
    if force_cache is None:
        force_cache = os.getenv("RIDEGUARD_FORCE_OSM_CACHE", "0") == "1"
    live_error: Exception | None = None
    if not force_cache:
        try:
            candidates = search_hospitals(
                latitude,
                longitude,
                timeout=float(config.get("overpass_request_timeout_seconds", 5)),
                total_budget=float(config.get("overpass_total_budget_seconds", 12)),
            )
            ranked = rank_hospitals_by_route(
                latitude,
                longitude,
                candidates,
                timeout=float(config.get("osrm_timeout_seconds", 6)),
            )
            if not ranked:
                raise RuntimeError("No valid hospital candidate remained after route ranking")
            selected = ranked[0]
            cache_hospitals(latitude, longitude, candidates, selected)
            return selected
        except Exception as exc:
            live_error = exc

    cached = nearest_cached_hospital(latitude, longitude)
    if cached:
        return cached
    message = (
        "No verified nearby hospital could be confirmed from live OpenStreetMap "
        "or a recent authentic OpenStreetMap cache"
    )
    if live_error:
        message += f": {live_error}"
    raise RuntimeError(message)
