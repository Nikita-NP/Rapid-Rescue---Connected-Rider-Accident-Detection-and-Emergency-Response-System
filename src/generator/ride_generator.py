"""Stateful one-reading-per-second rider sensor and GPS generator."""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any

from src.common import utc_now
from src.hospitals.haversine import haversine_km


@dataclass
class RideGeneratorState:
    ride_id: str
    rider_id: str
    latitude: float
    longitude: float
    sequence: int = 0
    speed: float = 0.0
    heading_degrees: float = 62.0
    impact_generated: bool = False
    seed: int = 42
    road_route: list[tuple[float, float]] = field(default_factory=list)
    route_source: str = "GEODESIC_FALLBACK"
    route_index: int = 0
    route_segment_offset_m: float = 0.0
    route_forward: bool = True
    random: random.Random = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.random = random.Random(self.seed + sum(ord(c) for c in self.ride_id))
        if len(self.road_route) >= 2:
            # OSRM returns the first point snapped to a mapped driving road.
            self.latitude, self.longitude = self.road_route[0]


def _move(latitude: float, longitude: float, metres: float, bearing_degrees: float) -> tuple[float, float]:
    earth_radius = 6_371_000.0
    bearing = math.radians(bearing_degrees)
    lat1 = math.radians(latitude)
    lon1 = math.radians(longitude)
    angular = metres / earth_radius
    lat2 = math.asin(math.sin(lat1) * math.cos(angular) + math.cos(lat1) * math.sin(angular) * math.cos(bearing))
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(angular) * math.cos(lat1),
        math.cos(angular) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), math.degrees(lon2)


def _interpolate(start: tuple[float, float], end: tuple[float, float], fraction: float) -> tuple[float, float]:
    fraction = min(1.0, max(0.0, fraction))
    return (
        start[0] + (end[0] - start[0]) * fraction,
        start[1] + (end[1] - start[1]) * fraction,
    )


def _advance_on_road(state: RideGeneratorState, metres: float) -> tuple[float, float]:
    """Advance along the OSRM road geometry without cutting across buildings."""
    if len(state.road_route) < 2 or metres <= 0:
        return state.latitude, state.longitude

    remaining = metres
    while remaining > 1e-6:
        if state.route_forward:
            start_index = state.route_index
            end_index = start_index + 1
            if end_index >= len(state.road_route):
                state.route_forward = False
                state.route_index = len(state.road_route) - 1
                state.route_segment_offset_m = 0.0
                continue
        else:
            start_index = state.route_index
            end_index = start_index - 1
            if end_index < 0:
                state.route_forward = True
                state.route_index = 0
                state.route_segment_offset_m = 0.0
                continue

        start = state.road_route[start_index]
        end = state.road_route[end_index]
        segment_m = haversine_km(start[0], start[1], end[0], end[1]) * 1000.0
        if segment_m <= 1e-6:
            state.route_index = end_index
            state.route_segment_offset_m = 0.0
            continue

        available = segment_m - state.route_segment_offset_m
        if remaining < available:
            state.route_segment_offset_m += remaining
            fraction = state.route_segment_offset_m / segment_m
            state.latitude, state.longitude = _interpolate(start, end, fraction)
            remaining = 0.0
        else:
            remaining -= available
            state.route_index = end_index
            state.route_segment_offset_m = 0.0
            state.latitude, state.longitude = end

    return state.latitude, state.longitude


def next_sensor_record(
    state: RideGeneratorState,
    normal_speed_kmh: float = 40.0,
    speed_variation_kmh: float = 2.5,
    impact_sequence: int = 16,
) -> dict[str, Any]:
    state.sequence += 1
    r = state.random
    is_impact = state.sequence == impact_sequence and not state.impact_generated

    if state.sequence <= 4:
        # Four-second launch ramp: 10, 20, 30, then about 40 km/h.
        state.speed = normal_speed_kmh * state.sequence / 4.0
    else:
        target_speed = normal_speed_kmh + r.uniform(-speed_variation_kmh, speed_variation_kmh)
        state.speed += max(-1.5, min(1.5, target_speed - state.speed))

    if state.sequence % 7 == 0:
        state.heading_degrees += r.uniform(-5.0, 5.0)

    if is_impact:
        ax, ay, az = r.gauss(18.0, 1.0), r.gauss(13.5, 1.0), r.gauss(25.0, 1.2)
        gx, gy, gz = r.gauss(7.0, 0.5), r.gauss(6.5, 0.5), r.gauss(7.8, 0.5)
        state.speed = max(1.5, state.speed * 0.08)
        phase = "IMPACT"
        state.impact_generated = True
    else:
        vibration = 0.28 if state.sequence > 4 else 0.18
        ax, ay, az = r.gauss(0.25, vibration), r.gauss(0.10, vibration), r.gauss(9.76, 0.22)
        gyro_sigma = 0.11 if state.sequence % 7 == 0 else 0.06
        gx, gy, gz = r.gauss(0.02, gyro_sigma), r.gauss(0.02, gyro_sigma), r.gauss(0.02, gyro_sigma)
        phase = "RIDING"

    # At 40 km/h a rider moves about 11.11 metres in one second. When a road
    # route is available this movement follows the mapped road geometry.
    metres = max(0.0, state.speed / 3.6)
    if len(state.road_route) >= 2:
        _advance_on_road(state, metres)
    else:
        state.latitude, state.longitude = _move(
            state.latitude, state.longitude, metres, state.heading_degrees
        )

    motion = math.sqrt(ax * ax + ay * ay + az * az)

    return {
        "Record_ID": f"REC-{state.ride_id}-{state.sequence:06d}",
        "Ride_ID": state.ride_id,
        "Rider_ID": state.rider_id,
        "Timestamp": utc_now(),
        "Sequence_Number": state.sequence,
        "Acc_X": round(ax, 6),
        "Acc_Y": round(ay, 6),
        "Acc_Z": round(az, 6),
        "Gyro_X": round(gx, 6),
        "Gyro_Y": round(gy, 6),
        "Gyro_Z": round(gz, 6),
        "Speed": round(state.speed, 4),
        "Latitude": round(state.latitude, 7),
        "Longitude": round(state.longitude, 7),
        "Motion_Intensity": round(motion, 6),
        "Scenario": "AUTOMATIC_IMPACT_SCHEDULE",
        "Scenario_Phase": phase,
        "Event_ID": f"IMPACT-{state.ride_id}" if is_impact else None,
        "Generator_Version": "5.0.0",
        "Route_Source": state.route_source,
    }
