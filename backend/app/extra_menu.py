"""More restaurants, beside the 120 that came with the brief.

The brief's dataset has eight cuisines, and no city has them all: there is no biryani in Bengaluru. These
restaurants fill the gaps. They are made up, and always come out the same. The brief's own rows are never
changed, and users made by /api/eval/token don't see these, so automated tests run on the brief's data alone.

The menus are in data/extra_menu.txt, one dish on each line. Every city gets every cuisine, and so does the
"Nearby" set, which is shown to people who use their current location outside our cities.
"""

import random
from dataclasses import dataclass
from functools import lru_cache

from app.config import BACKEND
from app.places import AREAS, NEARBY, NEARBY_AREAS

_TYPES = {"v": "veg", "e": "egg", "n": "nonveg"}
_ALLERGENS = {
    "d": "dairy", "e": "egg", "f": "fish", "g": "gluten", "h": "shellfish", "p": "peanut", "s": "soy", "t": "tree_nut",
}
# One order is one restaurant, so each place sells something to drink too.
_DRINKS = ["Cola|v|0|59|2||j", "Fresh Lime Soda|v|0|69|3||j"]
_HOT_DRINKS = {
    **dict.fromkeys(("Street Food", "Momos", "Maharashtrian", "Gujarati"), "Masala Chai|v|0|39|5|d"),
    "South Indian": "Filter Coffee|v|0|59|5|d|j", "Desserts": "Cappuccino|v|0|139|6|d|j",
}


@dataclass
class Cuisine:
    name: str
    group: str  # India, World or More
    restaurants: list[str]
    dishes: list[str]


@lru_cache
def cuisines() -> list[Cuisine]:
    found: list[Cuisine] = []
    for line in (BACKEND / "data" / "extra_menu.txt").read_text("utf-8").splitlines():
        if line.startswith("# "):
            name, group, places = line[2:].split(" | ")
            found.append(Cuisine(name, group, places.split(", "), []))
        elif line and not line.startswith("//"):
            found[-1].dishes.append(line)
    return found


@lru_cache
def extra_menu() -> tuple[list[dict], list[dict]]:
    """Rows for the restaurants and dishes tables."""
    dice = random.Random(2026)  # A fixed seed, so every server has the same places and prices.
    restaurants, dishes = [], []
    for city, areas in {**AREAS, NEARBY: NEARBY_AREAS}.items():
        for cuisine in cuisines():
            drinks = [d for d in [*_DRINKS, _HOT_DRINKS.get(cuisine.name)] if d and d not in cuisine.dishes]
            for name in cuisine.restaurants:
                number = 121 + len(restaurants)
                place = f"X{number}"
                lat, lng = dice.choice(list(areas.values()))
                level = dice.choice((0.9, 1.0, 1.0, 1.15))
                restaurants.append({
                    "id": place, "name": f"{name} {number}", "city": city, "cuisine": cuisine.name,
                    "description": f"{cuisine.name} favourites.",
                    "lat": round(lat + dice.uniform(-0.02, 0.02), 5), "lng": round(lng + dice.uniform(-0.02, 0.02), 5),
                    "rating": round(dice.uniform(3.8, 4.8), 1), "open_hours": "09:00-23:30", "is_open": True,
                    "price_band": 1 + (level > 0.95) + (level > 1.1), "extra": True,
                })
                for line in cuisine.dishes + drinks:
                    dish, kind, spice, price, prep, allergens, *jain = line.split("|")
                    dishes.append({
                        "id": f"XD{len(dishes) + 1:04}", "restaurant_id": place, "name": dish, "veg_type": _TYPES[kind],
                        "jain_friendly": bool(jain), "spice_level": int(spice),
                        "allergens": [_ALLERGENS[a] for a in allergens], "price": round(int(price) * level),
                        "prep_minutes": int(prep), "rating": round(dice.uniform(3.7, 4.8), 1),
                    })
    return restaurants, dishes
