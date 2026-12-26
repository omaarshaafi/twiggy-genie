"""Cities, areas and travel time.

There is no map service here. A user picks an area or shares their current location, and travel time comes
from the straight-line distance, lengthened by 30% for real roads, at 25 km/h.
"""

import math
from functools import lru_cache
from typing import NamedTuple

from app.config import BACKEND

ROAD_FACTOR = 1.3
SPEED_KMH = 25
MIN_TRAVEL_MINUTES = 3

# Approximate centres. The first area of each city is the default.
AREAS: dict[str, dict[str, tuple[float, float]]] = {
    "Bengaluru": {
        "MG Road": (12.9756, 77.6050), "Indiranagar": (12.9784, 77.6408), "Koramangala": (12.9352, 77.6245),
        "Jayanagar": (12.9299, 77.5826), "Malleshwaram": (13.0035, 77.5710), "Hebbal": (13.0358, 77.5970),
    },
    "Mumbai": {
        "Bandra Kurla Complex": (19.0670, 72.8690), "Dadar": (19.0178, 72.8478), "Bandra West": (19.0596, 72.8295),
        "Andheri East": (19.1155, 72.8727), "Chembur": (19.0522, 72.9005), "Powai": (19.1176, 72.9060),
    },
    "Delhi": {
        "Connaught Place": (28.6315, 77.2167), "Karol Bagh": (28.6514, 77.1907), "Lajpat Nagar": (28.5677, 77.2433),
        "Civil Lines": (28.6814, 77.2226), "Chanakyapuri": (28.5950, 77.1890), "Laxmi Nagar": (28.6304, 77.2773),
    },
    "Hyderabad": {
        "Abids": (17.3930, 78.4740), "Banjara Hills": (17.4156, 78.4347), "Secunderabad": (17.4399, 78.4983),
        "Charminar": (17.3616, 78.4747), "Dilsukhnagar": (17.3688, 78.5247), "Ameerpet": (17.4375, 78.4483),
    },
    "Chennai": {
        "Egmore": (13.0732, 80.2609), "T. Nagar": (13.0418, 80.2341), "Adyar": (13.0067, 80.2570),
        "Mylapore": (13.0339, 80.2676), "Anna Nagar": (13.0850, 80.2101), "Perambur": (13.1210, 80.2326),
    },
    "Pune": {
        "Shivajinagar": (18.5314, 73.8446), "Koregaon Park": (18.5362, 73.8940), "Kothrud": (18.5074, 73.8077),
        "Swargate": (18.5018, 73.8636), "Viman Nagar": (18.5679, 73.9143), "Hadapsar": (18.5089, 73.9260),
    },
}
# A set of made-up restaurants for people whose current location is outside the areas above. They are placed
# around one fixed point, and so is the user, so distances work and the real position is never stored.
NEARBY = "Nearby"
NEARBY_POINT = (20.0, 78.0)
NEARBY_AREAS = {
    "here": NEARBY_POINT, "north": (20.018, 78.004), "south": (19.982, 77.996), "east": (20.004, 78.02),
    "west": (19.996, 77.98),
}
CURRENT = "Current location"
UNKNOWN_TOWN = "your area"
AREA_REACH_KM = 6
TOWN_REACH_KM = 45
CITY_ALIASES = {
    "bangalore": "Bengaluru", "bombay": "Mumbai", "new delhi": "Delhi", "madras": "Chennai", "poona": "Pune",
}


def find_city(name: str | None) -> str | None:
    key = (name or "").strip().lower()
    return CITY_ALIASES.get(key) or next((city for city in AREAS if city.lower() == key), None)


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance (haversine)."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(a))


def travel_minutes(km: float) -> int:
    return max(MIN_TRAVEL_MINUTES, math.ceil(km * ROAD_FACTOR / SPEED_KMH * 60))


class Spot(NamedTuple):
    """Where a current location is, in the terms the shop uses."""

    city: str
    address: str
    lat: float
    lng: float


@lru_cache
def _towns() -> dict[str, tuple[float, float]]:
    lines = (BACKEND / "data" / "towns.txt").read_text("utf-8").splitlines()
    rows = [line.rsplit(" ", 2) for line in lines if line and not line.startswith("//")]
    centres = {city: next(iter(areas.values())) for city, areas in AREAS.items()}
    return centres | {name: (float(lat), float(lng)) for name, lat, lng in rows}


def locate(lat: float, lng: float) -> Spot:
    """Close to one of our areas, use that city's restaurants. Anywhere else, use the "Nearby" set."""
    km, city, area = min((distance_km(lat, lng, *at), c, a) for c, areas in AREAS.items() for a, at in areas.items())
    if km <= AREA_REACH_KM:
        # Three decimals is about 100 metres, which is all that travel time needs.
        return Spot(city, f"{CURRENT}, {area}", round(lat, 3), round(lng, 3))
    km, town = min((distance_km(lat, lng, *at), name) for name, at in _towns().items())
    return Spot(town if km <= TOWN_REACH_KM else UNKNOWN_TOWN, CURRENT, *NEARBY_POINT)
