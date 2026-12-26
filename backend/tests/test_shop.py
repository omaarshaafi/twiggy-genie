"""Accounts, search filters and the order simulator."""

import json

import pytest

from app import commerce, simulator
from app.auth import new_guest
from app.config import BACKEND, settings
from app.db import session
from app.models import Order, Token, User
from app.places import distance_km, travel_minutes

PLACES = {r["id"]: r for r in json.loads((BACKEND / "data" / "restaurants.json").read_text("utf-8"))}
SIGN_UP = {
    "email": "Meera@Example.com", "password": "correct horse", "name": "Meera", "diet": "jain", "allergens": ["nuts"],
    "budget": 450, "city": "Pune", "area": "Kothrud", "street": "Flat 4",
}


def test_sign_up_log_in_and_log_out(server):
    server.cookies.clear()
    response = server.post("/api/auth/signup", json=SIGN_UP)
    assert response.status_code == 201
    assert "httponly" in response.headers["set-cookie"].lower()
    me = server.get("/api/me").json()
    assert (me["email"], me["address"], me["allergens"]) == (
        "meera@example.com", "Flat 4, Kothrud", ["peanut", "tree_nut"])
    assert server.post("/api/auth/signup", json=SIGN_UP).status_code == 409
    server.post("/api/auth/logout")
    assert server.get("/api/me").status_code == 401
    login = {"email": "meera@example.com", "password": "wrong password"}
    assert server.post("/api/auth/login", json=login).status_code == 401
    assert server.post("/api/auth/login", json=login | {"password": "correct horse"}).status_code == 200
    server.cookies.clear()


def test_passwords_and_tokens_are_not_stored(user):
    person = user()
    with session() as db:
        stored = [u.password_hash for u in db.query(User)]
        tokens = [t.hash for t in db.query(Token)]
    assert "correct horse" not in str(stored) and person.token not in tokens


def test_a_new_diet_empties_the_cart(server, user):
    person = user()
    person.call("add_to_cart", dish_id="D0001")
    profile = {k: SIGN_UP[k] for k in ("name", "diet", "allergens", "budget")} | {"city": "Bengaluru", "area": "Hebbal"}
    assert server.put("/api/me", json=profile, headers=person.headers).status_code == 200
    assert person.call("view_cart")["items"] == []


@pytest.mark.parametrize("filters, holds", [
    ({"max_price": 250}, lambda p, d: d["price"] <= 250),
    ({"min_rating": 4.5}, lambda p, d: p["rating"] >= 4.5),
    ({"max_eta_minutes": 30}, lambda p, d: d["eta_minutes"] <= 30),
    ({"cuisine": "South Indian"}, lambda p, d: p["cuisine"] == "South Indian"),
    ({"veg_only": True}, lambda p, d: d["veg_type"] == "veg"),
    ({"jain_only": True}, lambda p, d: d["jain_friendly"]),
    ({"min_spice": 4}, lambda p, d: d["spice_level"] >= 4),
])
def test_filters(user, filters, holds):
    found = user().call("search_restaurants", limit=20, **filters)
    assert found["exact_match"] and found["restaurants"]
    for place in found["restaurants"]:
        assert place["is_open"] and place["city"] == "Bengaluru"
        assert all(holds(place, d) for d in place["dishes"])


def test_eta_is_cooking_plus_travel(user):
    menu = user(city="Mumbai").call("get_menu", restaurant_id="R002")
    raw = {d["id"]: d for d in json.loads((BACKEND / "data" / "dishes.json").read_text("utf-8"))}
    place = PLACES["R002"]
    travel = travel_minutes(distance_km(19.0670, 72.8690, place["lat"], place["lng"]))
    assert all(d["eta_minutes"] == raw[d["id"]]["prep_minutes"] + travel for d in menu["dishes"])


def test_no_match_is_admitted(user):
    found = user(city="Pune", diet="veg").call("search_restaurants", query="paneer biryani")
    assert not found["exact_match"] and "Pune" in found["note"] and found["restaurants"]
    assert user(city="Delhi").call("search_restaurants", query="chicken biryani")["exact_match"] is False


def test_the_order_moves_through_every_step():
    with session() as db:
        guest = new_guest(db, diet="nonveg", allergens=[], city="Bengaluru", budget=500)
        commerce.add_to_cart(db, guest, "D0001")
        placed = commerce.place_order(db, guest, commerce.preview_order(db, guest).confirmation_id)
        order = db.get(Order, placed.order_id)
        start, minute = order.placed_at, 60 / settings.simulator_speed
        seen = []
        for passed in (0, 1, 3, order.prep_minutes, order.eta_minutes):
            simulator.advance(db, order, start + passed * minute + 0.01)
            seen.append(order.status)
        assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        assert [e.status for e in order.events] == seen
        assert order.events[-1].at == pytest.approx(start + order.eta_minutes * minute)


def test_a_late_look_fills_in_every_step_and_blocks_cancelling():
    with session() as db:
        guest = new_guest(db, diet="nonveg", allergens=[], city="Bengaluru", budget=500)
        commerce.add_to_cart(db, guest, "D0001")
        placed = commerce.place_order(db, guest, commerce.preview_order(db, guest).confirmation_id)
        order = db.get(Order, placed.order_id)
        order.placed_at -= 86400  # The server slept for a day.
        db.flush()
        assert len(commerce.track_order(db, guest).history) == 5
        with pytest.raises(commerce.ShopError, match="delivered"):
            commerce.cancel_order(db, guest)
