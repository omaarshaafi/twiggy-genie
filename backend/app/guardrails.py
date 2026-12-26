"""Food safety rules. Plain code, checked on every search, every add, every preview and every order.

A model can ask for anything. These functions decide.
"""

import re
from functools import lru_cache

from app.models import Dish, User

DIETS = ("veg", "jain", "eggetarian", "nonveg")
_DIET_ALIASES = {
    "vegetarian": "veg", "pure veg": "veg", "non-veg": "nonveg", "non veg": "nonveg", "non-vegetarian": "nonveg",
    "non vegetarian": "nonveg", "nonvegetarian": "nonveg", "egg": "eggetarian", "any": "nonveg", "none": "nonveg",
}

ALLERGENS = ("peanut", "tree_nut", "dairy", "gluten", "soy", "egg", "shellfish", "fish")
# What people call them. "nuts" covers both kinds, because guessing wrong here is dangerous.
_ALLERGEN_ALIASES: dict[str, tuple[str, ...]] = {
    "peanut": ("peanut",), "groundnut": ("peanut",), "nut": ("peanut", "tree_nut"),
    "tree nut": ("tree_nut",), "treenut": ("tree_nut",), "cashew": ("tree_nut",), "almond": ("tree_nut",),
    "walnut": ("tree_nut",), "pistachio": ("tree_nut",), "dairy": ("dairy",), "milk": ("dairy",),
    "lactose": ("dairy",), "cheese": ("dairy",), "cream": ("dairy",), "curd": ("dairy",),
    "yogurt": ("dairy",), "yoghurt": ("dairy",), "ghee": ("dairy",), "tofu": ("soy",), "maida": ("gluten",),
    "hazelnut": ("tree_nut",), "lobster": ("shellfish",), "squid": ("shellfish",),
    "gluten": ("gluten",), "wheat": ("gluten",), "soy": ("soy",), "soya": ("soy",),
    "egg": ("egg",), "shellfish": ("shellfish",), "prawn": ("shellfish",), "shrimp": ("shellfish",),
    "crab": ("shellfish",), "crustacean": ("shellfish",), "fish": ("fish",), "seafood": ("shellfish", "fish"),
}

# A second check on the listed allergens. The dataset has no "fish" tag at all, so Fish Fry looks safe without this.
_NAME_IMPLIES = {
    "peanut": r"peanut|groundnut", "fish": r"\bfish\b", "shellfish": r"prawn|shrimp|crab|lobster",
    "egg": r"\begg\b", "dairy": r"paneer|butter|cheese|lassi|curd|raita|kheer|rasmalai|gulab jamun",
}


def normalise_diet(value: str) -> str:
    key = value.strip().lower().replace("_", "-")
    diet = _DIET_ALIASES.get(key, key.replace("-", ""))
    if diet not in DIETS:
        raise ValueError(f"diet must be one of {', '.join(DIETS)}")
    return diet


def normalise_allergens(values: list[str]) -> list[str]:
    """Map everyday words to our tags. An unknown word is kept, and matched against dish names."""
    found: set[str] = set()
    for value in values:
        key = re.sub(r"[\s_-]+", " ", value.strip().lower())
        singular = key.removesuffix("s")
        match = _ALLERGEN_ALIASES.get(key) or _ALLERGEN_ALIASES.get(singular)
        found.update(match or ([key.replace(" ", "_")] if key else []))
    return sorted(found)


@lru_cache(maxsize=4096)
def _implied_by(name: str) -> frozenset[str]:
    return frozenset(tag for tag, pattern in _NAME_IMPLIES.items() if re.search(pattern, name, re.I))


def allergens_in(dish: Dish) -> set[str]:
    return _implied_by(dish.name) | set(dish.allergens)


def diet_allows(diet: str, dish: Dish) -> bool:
    if diet == "jain":
        return dish.veg_type == "veg" and dish.jain_friendly
    if diet == "veg":
        return dish.veg_type == "veg"
    if diet == "eggetarian":
        return dish.veg_type in ("veg", "egg")
    return True


def unsafe_reason(user: User, dish: Dish, also_avoid: list[str] | None = None) -> str | None:
    """Why this user must not be served this dish, or None if it is fine."""
    present = allergens_in(dish)
    avoid = [*user.allergens, *(also_avoid or [])]
    hits = [a for a in dict.fromkeys(avoid) if a in present or a.replace("_", " ") in dish.name.lower()]
    if hits:
        return f"contains {' and '.join(a.replace('_', ' ') for a in hits)}"
    if not diet_allows(user.diet, dish):
        return {"jain": "is not Jain-friendly", "veg": "is not vegetarian"}.get(user.diet, "has meat or fish")
    return None
