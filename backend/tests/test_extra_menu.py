"""The restaurants we added: every cuisine in every city for people, and only the brief's data for test users."""

import re

import pytest

from app.extra_menu import cuisines, extra_menu
from app.places import AREAS, NEARBY

RESTAURANTS, DISHES = extra_menu()


@pytest.fixture
def person(server):
    """Signs in a visitor with the demo button. Returns a header, and leaves no cookie on the shared client."""
    def make(persona: str = "all") -> dict:
        response = server.post("/api/auth/demo", json={"persona": persona})
        token = re.search(r"twiggy_session=([^;]+)", response.headers["set-cookie"])[1]
        server.cookies.clear()
        return {"Authorization": f"Bearer {token}"}

    return make


def test_every_city_has_every_cuisine():
    names = {c.name for c in cuisines()}
    assert len(names) == len(cuisines()) == 86
    assert {"Hyderabadi", "Mughlai", "Punjabi", "South Indian", "North Indian"} <= names
    for city in [*AREAS, NEARBY]:
        assert {r["cuisine"] for r in RESTAURANTS if r["city"] == city} == names


def test_rows_are_unique_and_well_formed():
    assert len({r["id"] for r in RESTAURANTS}) == len(RESTAURANTS)
    assert len({r["name"] for r in RESTAURANTS}) == len(RESTAURANTS)
    assert len({d["id"] for d in DISHES}) == len(DISHES)
    assert all(0 <= d["spice_level"] <= 5 and d["price"] > 0 for d in DISHES)


def test_a_dish_with_one_name_has_one_diet():
    kinds: dict[str, set[str]] = {}
    for d in DISHES:
        kinds.setdefault(d["name"], set()).add(d["veg_type"])
    assert all(len(kind) == 1 for kind in kinds.values())


# Words in a name that settle what must be declared. A mistake here could hurt somebody.
@pytest.mark.parametrize(("pattern", "check"), [
    (r"chicken|mutton|lamb|duck|pork|fish|prawn|crab|squid|salmon|pomfret|trout|hilsa|gosht",
     lambda d: d["veg_type"] == "nonveg"),
    (r"\begg\b|omelette|flan|macaron|quiche|brulee", lambda d: d["veg_type"] != "veg" and "egg" in d["allergens"]),
    (r"prawn|crab|squid", lambda d: "shellfish" in d["allergens"]),
    (r"\bfish\b|salmon|pomfret", lambda d: "fish" in d["allergens"]),
    (r"paneer|cheese|butter|lassi|kulfi|cream(?!y)|doi|curd|raita|milkshake|yakhni|kheer|firni|phirni"
     r"|flan|custard|croissant", lambda d: "dairy" in d["allergens"]),
    (r"naan|pizza|pasta|burger|noodles|momos|bread|sandwich|ramen|samosa|cake|waffle|burrito\b(?! bowl)|kulcha"
     r"|bhature|pita"
     r"|croissant|couscous|schnitzel|pierogi|strudel|baklava|pretzel|toast|wrap",
     lambda d: "gluten" in d["allergens"] or d["name"] == "Japchae Noodles"),  # Made from sweet potato.
    (r"tofu|soya|teriyaki|hakka|schezwan|manchurian|tempeh|axone", lambda d: "soy" in d["allergens"]),
    (r"kaju|pista|baklava|walnut|macaron", lambda d: "tree_nut" in d["allergens"]),
    (r"kung pao|pad thai|satay|gado|suya", lambda d: "peanut" in d["allergens"]),
])
def test_names_agree_with_what_is_declared(pattern, check):
    named = [d for d in DISHES if re.search(pattern, d["name"].lower())]
    assert named and not {d["name"] for d in named if not check(d)}


def test_jain_dishes_have_no_meat_egg_or_roots():
    jain = [d for d in DISHES if d["jain_friendly"]]
    assert jain and all(d["veg_type"] == "veg" and "egg" not in d["allergens"] for d in jain)
    assert not {d["name"] for d in jain if re.search(r"aloo|onion|garlic|pyaaz|potato|gajar|kanda", d["name"].lower())}


@pytest.mark.parametrize("food", ["chicken biryani", "pizza", "momos", "sushi", "burger", "shawarma", "gulab jamun",
                                  "hyderbadi biryani", "mughali", "punjabi", "dumplings", "coke", "moussaka",
                                  "jollof rice"])
def test_people_find_food_the_brief_does_not_have(server, person, food):
    found = server.get("/api/restaurants", params={"q": food}, headers=person()).json()
    assert found["exact_match"] and found["total_restaurants"]


def test_a_meal_and_a_drink_come_from_one_restaurant(server, person):
    headers = person()
    server.post("/api/chat", json={"message": "chicken burger with fries and a coke"}, headers=headers)
    names = [i["name"] for i in server.get("/api/cart", headers=headers).json()["items"]]
    assert len(names) == 3 and "Cola" in names


def test_test_users_see_only_the_brief(server, user):
    tester = user(city="Bengaluru")
    assert not tester.call("search_restaurants", query="pizza")["exact_match"]
    worked, refusal = tester.try_call("get_menu", restaurant_id="X121")
    assert not worked and refusal["code"] == "RESTAURANT_NOT_FOUND"
    worked, refusal = tester.try_call("add_to_cart", dish_id="XD0001")
    assert not worked and refusal["code"] == "DISH_NOT_FOUND"
    home = server.get("/api/home", headers=tester.headers).json()
    assert len(home["restaurants"]) == 20 and all(r["id"].startswith("R") for r in home["restaurants"])


def test_home_is_nearest_first_and_safe(server, person):
    home = server.get("/api/home", headers=person("veg")).json()
    opened = [r["distance_km"] for r in home["restaurants"] if r["is_open"]]
    assert opened == sorted(opened) and len(home["restaurants"]) == 117
    assert home["popular"] and all(d["veg_type"] == "veg" for d in home["popular"])


def test_home_lists_every_cuisine_with_a_dish_the_user_can_eat(server, person):
    home = server.get("/api/home", headers=person("jain")).json()
    assert len(home["cuisines"]) == 86 and {c["group"] for c in home["cuisines"]} == {"India", "World", "More"}
    pictured = {c["name"]: c["dish"] for c in home["cuisines"]}
    assert "Chicken" not in pictured["Jain"]


def test_genie_finds_chicken_biryani_in_bengaluru(server, person):
    headers = person()
    reply = server.post("/api/chat", json={"message": "chicken biryani for two"}, headers=headers).text
    cart = server.get("/api/cart", headers=headers).json()
    assert "Biryani" in reply and "Chicken" in cart["items"][0]["name"] and cart["items"][0]["quantity"] == 2
