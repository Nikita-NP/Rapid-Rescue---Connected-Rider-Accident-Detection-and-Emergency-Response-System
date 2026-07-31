"""Resilient authentic nearby-hospital discovery using OpenStreetMap.

Primary source:
- Overpass API, queried once per radius against several public instances.

Fallback:
- A single, cached, user-triggered Nominatim search when all Overpass
  instances are unavailable. Results are still genuine OpenStreetMap objects.

The returned hospitals are initially ordered by straight-line distance.
`hospital_service.py` subsequently re-ranks them by OSRM road distance.
"""
from __future__ import annotations

import math
import time
from typing import Any

import requests

from src.common import utc_now
from src.hospitals.haversine import haversine_km

OVERPASS_ENDPOINTS = (
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass.nchc.org.tw/api/interpreter",
)
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "RideGuard-Academic-Impact-System/4.2 (contact: local academic project)"


def _validate_origin(latitude: float, longitude: float) -> None:
    if not (
        math.isfinite(latitude)
        and math.isfinite(longitude)
        and -90 <= latitude <= 90
        and -180 <= longitude <= 180
    ):
        raise ValueError("Invalid accident coordinates")


def _result_name(tags: dict[str, Any]) -> str:
    return str(
        tags.get("name")
        or tags.get("official_name")
        or tags.get("operator")
        or ""
    ).strip()


def _normalise_overpass_results(
    payload: dict[str, Any],
    origin_latitude: float,
    origin_longitude: float,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for element in payload.get("elements", []):
        tags = element.get("tags") or {}
        name = _result_name(tags)
        centre = element.get("center") or {}
        lat = element.get("lat", centre.get("lat"))
        lon = element.get("lon", centre.get("lon"))
        osm_type = str(element.get("type") or "node")
        osm_id = str(element.get("id") or "").strip()

        if not name or lat is None or lon is None or not osm_id:
            continue

        try:
            lat_f = float(lat)
            lon_f = float(lon)
        except (TypeError, ValueError):
            continue

        if not (
            math.isfinite(lat_f)
            and math.isfinite(lon_f)
            and -90 <= lat_f <= 90
            and -180 <= lon_f <= 180
        ):
            continue

        key = (osm_type, osm_id)
        if key in seen:
            continue
        seen.add(key)

        address_parts = [
            tags.get("addr:housenumber"),
            tags.get("addr:street"),
            tags.get("addr:suburb"),
            tags.get("addr:city"),
            tags.get("addr:state"),
            tags.get("addr:postcode"),
        ]
        straight_km = haversine_km(
            origin_latitude, origin_longitude, lat_f, lon_f
        )

        results.append(
            {
                "hospital_id": f"OSM-{osm_type}-{osm_id}",
                "hospital_name": name,
                "latitude": lat_f,
                "longitude": lon_f,
                "address": ", ".join(
                    str(part) for part in address_parts if part
                ),
                "phone": tags.get("phone") or tags.get("contact:phone"),
                "straight_line_distance_km": straight_km,
                "distance_km": straight_km,
                "source": "OPENSTREETMAP_LIVE",
                "source_url": (
                    f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
                ),
                "verified_at": utc_now(),
                "emergency_available": tags.get("emergency"),
                "emergency_capability": (
                    "CONFIRMED"
                    if str(tags.get("emergency") or "").lower() == "yes"
                    else "NOT_AVAILABLE"
                    if str(tags.get("emergency") or "").lower() == "no"
                    else "NOT_MAPPED"
                ),
                "website": (
                    tags.get("website") or tags.get("contact:website")
                ),
                "discovery_provider": "OVERPASS",
            }
        )

    return sorted(
        results,
        key=lambda item: item["straight_line_distance_km"],
    )


def _overpass_query(
    latitude: float,
    longitude: float,
    radius_m: int,
) -> str:
    return f"""[out:json][timeout:25];
(
  nwr["amenity"="hospital"](around:{radius_m},{latitude},{longitude});
  nwr["healthcare"="hospital"](around:{radius_m},{latitude},{longitude});
);
out center tags;"""


def _search_overpass(
    latitude: float,
    longitude: float,
    radii_m: tuple[int, ...],
    timeout: float,
    total_budget: float,
) -> tuple[list[dict[str, Any]], list[str]]:
    started = time.monotonic()
    errors: list[str] = []
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    }

    # One compact query per radius. Rotate endpoints by radius so a slow
    # instance cannot consume the entire budget before larger radii are tried.
    for radius_index, radius in enumerate(radii_m):
        query = _overpass_query(latitude, longitude, radius)
        rotated = (
            OVERPASS_ENDPOINTS[radius_index % len(OVERPASS_ENDPOINTS):]
            + OVERPASS_ENDPOINTS[:radius_index % len(OVERPASS_ENDPOINTS)]
        )

        for endpoint in rotated:
            remaining = total_budget - (time.monotonic() - started)
            if remaining <= 0:
                return [], errors + ["OpenStreetMap lookup budget exhausted"]

            effective_timeout = max(2.0, min(timeout, remaining))
            try:
                response = requests.post(
                    endpoint,
                    data={"data": query},
                    headers=headers,
                    timeout=(3.5, effective_timeout),
                )
                response.raise_for_status()
                payload = response.json()
                results = _normalise_overpass_results(
                    payload,
                    latitude,
                    longitude,
                )
                if results:
                    return results, errors
                errors.append(
                    f"{endpoint}: no named hospital within {radius} m"
                )
            except (
                requests.RequestException,
                ValueError,
                TypeError,
            ) as exc:
                errors.append(f"{endpoint}: {type(exc).__name__}: {exc}")

    return [], errors


def _bounding_box(
    latitude: float,
    longitude: float,
    radius_km: float,
) -> tuple[float, float, float, float]:
    lat_delta = radius_km / 111.32
    cosine = max(0.15, abs(math.cos(math.radians(latitude))))
    lon_delta = radius_km / (111.32 * cosine)
    left = longitude - lon_delta
    right = longitude + lon_delta
    top = latitude + lat_delta
    bottom = latitude - lat_delta
    return left, top, right, bottom


def _search_nominatim_once(
    latitude: float,
    longitude: float,
    radius_km: float,
    timeout: float,
) -> list[dict[str, Any]]:
    left, top, right, bottom = _bounding_box(
        latitude,
        longitude,
        radius_km,
    )
    response = requests.get(
        NOMINATIM_URL,
        params={
            "format": "jsonv2",
            "q": "hospital",
            "viewbox": f"{left},{top},{right},{bottom}",
            "bounded": 1,
            "limit": 40,
            "addressdetails": 1,
            "extratags": 1,
            "namedetails": 1,
        },
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        },
        timeout=(3.5, timeout),
    )
    response.raise_for_status()
    payload = response.json()

    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in payload:
        osm_type_raw = str(item.get("osm_type") or "").lower()
        osm_type = {
            "n": "node",
            "w": "way",
            "r": "relation",
            "node": "node",
            "way": "way",
            "relation": "relation",
        }.get(osm_type_raw)
        osm_id = str(item.get("osm_id") or "").strip()
        item_type = str(item.get("type") or "").lower()
        category = str(
            item.get("category") or item.get("class") or ""
        ).lower()
        extratags = item.get("extratags") or {}

        is_hospital = (
            item_type == "hospital"
            or str(extratags.get("amenity") or "").lower() == "hospital"
            or str(extratags.get("healthcare") or "").lower() == "hospital"
            or (category in {"amenity", "healthcare"} and "hospital" in item_type)
        )
        if not is_hospital or not osm_type or not osm_id:
            continue

        try:
            lat_f = float(item["lat"])
            lon_f = float(item["lon"])
        except (KeyError, TypeError, ValueError):
            continue

        key = (osm_type, osm_id)
        if key in seen:
            continue
        seen.add(key)

        namedetails = item.get("namedetails") or {}
        name = str(
            namedetails.get("name")
            or item.get("name")
            or str(item.get("display_name") or "").split(",")[0]
        ).strip()
        if not name:
            continue

        straight_km = haversine_km(
            latitude,
            longitude,
            lat_f,
            lon_f,
        )
        results.append(
            {
                "hospital_id": f"OSM-{osm_type}-{osm_id}",
                "hospital_name": name,
                "latitude": lat_f,
                "longitude": lon_f,
                "address": str(item.get("display_name") or ""),
                "phone": (
                    extratags.get("phone")
                    or extratags.get("contact:phone")
                ),
                "straight_line_distance_km": straight_km,
                "distance_km": straight_km,
                "source": "OPENSTREETMAP_LIVE",
                "source_url": (
                    f"https://www.openstreetmap.org/{osm_type}/{osm_id}"
                ),
                "verified_at": utc_now(),
                "emergency_available": extratags.get("emergency"),
                "emergency_capability": (
                    "CONFIRMED"
                    if str(extratags.get("emergency") or "").lower() == "yes"
                    else "NOT_AVAILABLE"
                    if str(extratags.get("emergency") or "").lower() == "no"
                    else "NOT_MAPPED"
                ),
                "website": (
                    extratags.get("website")
                    or extratags.get("contact:website")
                ),
                "discovery_provider": "NOMINATIM_FALLBACK",
            }
        )

    return sorted(
        results,
        key=lambda item: item["straight_line_distance_km"],
    )


def search_hospitals(
    latitude: float,
    longitude: float,
    radii_m: tuple[int, ...] = (10000, 25000, 50000),
    timeout: float = 12.0,
    total_budget: float = 45.0,
) -> list[dict[str, Any]]:
    """Return genuine nearby OSM hospitals.

    Overpass is primary. When all Overpass instances fail, one bounded
    Nominatim request is used as a low-volume emergency fallback. Results
    remain authentic OpenStreetMap objects and are cached by hospital_service.
    """
    _validate_origin(latitude, longitude)

    effective_total_budget = max(30.0, float(total_budget))
    effective_timeout = max(8.0, float(timeout))

    results, errors = _search_overpass(
        latitude,
        longitude,
        radii_m,
        effective_timeout,
        effective_total_budget,
    )
    if results:
        return results

    # Single user-triggered fallback request; never loop this endpoint.
    try:
        fallback = _search_nominatim_once(
            latitude,
            longitude,
            radius_km=max(radii_m) / 1000.0,
            timeout=min(12.0, effective_timeout),
        )
        if fallback:
            return fallback
        errors.append("Nominatim fallback returned no hospital")
    except (
        requests.RequestException,
        ValueError,
        TypeError,
    ) as exc:
        errors.append(
            f"Nominatim fallback: {type(exc).__name__}: {exc}"
        )

    detail = " | ".join(errors[-8:]) if errors else "no result"
    raise RuntimeError(
        "No authentic nearby OpenStreetMap hospital could be retrieved: "
        + detail
    )
