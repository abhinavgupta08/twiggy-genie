"""Delivery ETA calculation using real coordinates where available.

Falls back to a clearly labeled deterministic approximation when coordinates are
missing, never fabricating claims of exact GPS distance.
"""

import hashlib
import math
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class ETAResult:
    prep_time_minutes: int
    travel_time_minutes: int
    total_eta_minutes: int
    distance_km: Optional[float]
    eta_method: str  # "haversine" | "deterministic_fallback"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * earth_radius_km * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def calculate_eta(
    *,
    prep_time_minutes: int,
    restaurant_lat: Optional[float] = None,
    restaurant_lon: Optional[float] = None,
    user_lat: Optional[float] = None,
    user_lon: Optional[float] = None,
    fallback_seed: Optional[str] = None,
    avg_city_speed_kmph: float = 20.0,
    dispatch_buffer_minutes: int = 5,
) -> ETAResult:
    prep = max(5, int(prep_time_minutes))

    if (
        restaurant_lat is not None
        and restaurant_lon is not None
        and user_lat is not None
        and user_lon is not None
    ):
        dist = round(haversine_km(restaurant_lat, restaurant_lon, user_lat, user_lon), 2)
        # Apply gentle road-distance factor (1.3x straight line) capped sensibly
        travel = max(5, math.ceil((dist * 1.3 / avg_city_speed_kmph) * 60) + dispatch_buffer_minutes)
        return ETAResult(
            prep_time_minutes=prep,
            travel_time_minutes=travel,
            total_eta_minutes=prep + travel,
            distance_km=dist,
            eta_method="haversine",
        )

    # Deterministic, documented approximation when coordinates are unavailable
    seed_bytes = (fallback_seed or "twiggy-default").encode("utf-8")
    digest = hashlib.sha256(seed_bytes).digest()
    approx_travel = 10 + (digest[0] % 16)  # 10..25 minutes deterministic window
    return ETAResult(
        prep_time_minutes=prep,
        travel_time_minutes=approx_travel,
        total_eta_minutes=prep + approx_travel,
        distance_km=None,
        eta_method="deterministic_fallback",
    )
