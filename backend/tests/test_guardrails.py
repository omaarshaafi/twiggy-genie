"""Food safety, checked against the raw dataset for every kind of user."""

import json

import pytest

from app.config import BACKEND
from app.guardrails import ALLERGENS, normalise_allergens

DISHES = {d["id"]: d for d in json.loads((BACKEND / "data" / "dishes.json").read_text("utf-8"))}
PLACES = {r["id"]: r for r in json.loads((BACKEND / "data" / "restaurants.json").read_text("utf-8"))}
DIET_OK = {
    "veg": lambda d: d["veg_type"] == "veg", "jain": lambda d: d["jain_friendly"],
    "eggetarian": lambda d: d["veg_type"] != "nonveg", "nonveg": lambda d: True,
}


@pytest.mark.parametrize("city", sorted({p["city"] for p in PLACES.values()}))
@pytest.mark.parametrize("diet", DIET_OK)
def test_every_menu_marks_exactly_the_safe_dishes(user, diet, city):
    person = user(diet=diet, allergens=["dairy"], city=city)
    place = next(p for p in PLACES.values() if p["city"] == city and p["is_open"])
    for dish in person.call("get_menu", restaurant_id=place["id"])["dishes"]:
        raw = DISHES[dish["id"]]
        assert dish["allowed"] == (DIET_OK[diet](raw) and "dairy" not in raw["allergens"]), raw["name"]


@pytest.mark.parametrize("allergen", ALLERGENS)
def test_no_allergen_reaches_search_or_the_cart(user, allergen):
    person = user(allergens=[allergen], city="Chennai")
    found = person.call("search_restaurants", limit=20)
    for place in found["restaurants"]:
        assert all(allergen not in d["allergens"] for d in place["dishes"])
    for dish in DISHES.values():
        if PLACES[dish["restaurant_id"]]["city"] == "Chennai" and allergen in dish["allergens"]:
            assert person.refused("add_to_cart", dish_id=dish["id"]) == "ALLERGEN_BLOCKED"
            break


def test_fish_is_blocked_although_the_dataset_has_no_fish_tag(user):
    person = user(allergens=["fish"], city="Chennai")
    fish = next(d for d in DISHES.values() if d["name"].startswith("Fish Fry")
                and PLACES[d["restaurant_id"]]["city"] == "Chennai")
    assert fish["allergens"] == []
    assert person.refused("add_to_cart", dish_id=fish["id"]) == "ALLERGEN_BLOCKED"


def test_closed_and_far_away_restaurants_are_refused(user):
    asha = user()
    closed = next(d["id"] for d in DISHES.values() if d["restaurant_id"] == "R013")
    mumbai = next(d["id"] for d in DISHES.values() if d["restaurant_id"] == "R002")
    assert asha.refused("add_to_cart", dish_id=closed) == "RESTAURANT_CLOSED"
    assert asha.refused("add_to_cart", dish_id=mumbai) == "OUT_OF_AREA"


def test_a_cart_holds_one_restaurant(user):
    asha = user()
    other = next(d["id"] for d in DISHES.values() if d["restaurant_id"] == "R085")
    asha.call("add_to_cart", dish_id="D0001")
    assert asha.refused("add_to_cart", dish_id=other) == "DIFFERENT_RESTAURANT"
    assert asha.call("add_to_cart", dish_id=other, replace_cart=True)["restaurant_id"] == "R085"


def test_a_refused_change_leaves_the_cart_alone(user):
    asha = user()
    asha.call("add_to_cart", dish_id="D0001", quantity=50)
    other = next(d["id"] for d in DISHES.values() if d["restaurant_id"] == "R085")
    assert asha.refused("add_to_cart", dish_id="D0001", quantity=1) == "BAD_QUANTITY"
    asha.refused("add_to_cart", dish_id=other, quantity=0, replace_cart=True)
    assert asha.call("view_cart")["items"][0]["quantity"] == 50


def test_everyday_allergen_words():
    assert normalise_allergens(["Nuts"]) == ["peanut", "tree_nut"]
    assert normalise_allergens(["prawns", "Tree-Nuts", "MILK"]) == ["dairy", "shellfish", "tree_nut"]
