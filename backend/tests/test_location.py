"""Using the current location: nearby restaurants, the cart, and what is kept about the position."""

import pytest

from app.places import NEARBY_POINT, distance_km, locate

KORAMANGALA = {"lat": 12.9353, "lng": 77.6246}
SRINAGAR = {"lat": 34.0837, "lng": 74.7973}
LONDON = {"lat": 51.5, "lng": -0.12}


@pytest.fixture
def riya(server):
    """A signed-in visitor in Bengaluru, as a function that makes requests."""
    server.post("/api/auth/demo", json={"persona": "all"})
    token = server.cookies["twiggy_session"]
    server.cookies.clear()

    def ask(method: str, path: str, status: int = 200, **body):
        response = server.request(method, path, json=body or None, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == status, response.text
        return response.json()

    return ask


def add_from(riya, restaurant: dict) -> str:
    dish = riya("GET", f"/api/restaurants/{restaurant['id']}/menu")["dishes"][0]
    return riya("PUT", f"/api/cart/items/{dish['id']}", quantity=1, replace_cart=True)["restaurant_name"]


def test_inside_a_city_its_own_restaurants_are_used(riya):
    me = riya("PUT", "/api/me/location", **KORAMANGALA)
    assert me["address"] == "Current location, Koramangala" and me["city"] == "Bengaluru" and me["current_location"]
    home = riya("GET", "/api/home")["restaurants"]
    assert any(r["id"].startswith("R") for r in home)  # The brief's places are still there.
    distances = [r["distance_km"] for r in home if r["is_open"]]
    assert distances == sorted(distances) and distances[0] < 3


@pytest.mark.parametrize(("place", "city"), [(SRINAGAR, "Srinagar"), (LONDON, "your area")])
def test_anywhere_else_a_whole_order_still_works(riya, place, city):
    me = riya("PUT", "/api/me/location", **place)
    assert me["city"] == city
    home = riya("GET", "/api/home")
    assert len(home["restaurants"]) == 97 and len(home["cuisines"]) == 86
    assert all(r["distance_km"] < 8 and r["city"] == city for r in home["restaurants"])
    add_from(riya, home["restaurants"][0])
    preview = riya("POST", "/api/orders/preview")
    assert city in preview["deliver_to"]
    order = riya("POST", "/api/orders", 201, confirmation_id=preview["confirmation_id"])
    assert order["status"] == "PLACED"


def test_the_exact_position_is_not_kept():
    spot = locate(**SRINAGAR)
    assert (spot.lat, spot.lng) == NEARBY_POINT
    spot = locate(12.935312, 77.624687)
    assert (spot.lat, spot.lng) == (12.935, 77.625)


def test_moving_to_another_market_empties_the_cart_but_moving_nearby_does_not(riya):
    add_from(riya, riya("GET", "/api/home")["restaurants"][0])
    riya("PUT", "/api/me/location", **KORAMANGALA)
    assert riya("GET", "/api/cart")["items"]
    riya("PUT", "/api/me/location", **SRINAGAR)
    assert not riya("GET", "/api/cart")["items"]


def test_a_place_in_another_market_is_refused(riya):
    bengaluru = riya("GET", "/api/home")["restaurants"][0]
    dish = riya("GET", f"/api/restaurants/{bengaluru['id']}/menu")["dishes"][0]
    riya("PUT", "/api/me/location", **SRINAGAR)
    refusal = riya("PUT", f"/api/cart/items/{dish['id']}", 409, quantity=1)
    assert refusal["code"] == "OUT_OF_AREA" and "Srinagar" in refusal["detail"]


def test_the_profile_can_keep_or_leave_the_current_location(riya):
    riya("PUT", "/api/me/location", **SRINAGAR)
    profile = {"name": "Riya", "diet": "nonveg", "city": "Mumbai", "area": "Bandra Kurla Complex", "street": "Flat 4"}
    kept = riya("PUT", "/api/me", **profile, keep_location=True)
    assert kept["address"] == "Flat 4, Current location" and kept["city"] == "Srinagar"
    left = riya("PUT", "/api/me", **profile)
    assert left["address"] == "Flat 4, Bandra Kurla Complex" and left["city"] == "Mumbai"
    assert not left["current_location"]


def test_a_position_that_cannot_exist_is_refused(riya):
    riya("PUT", "/api/me/location", 422, lat=123, lng=0)


def test_towns_are_sensible():
    assert locate(28.45, 77.02).city == "Gurugram"
    assert distance_km(12.97, 77.59, 34.08, 74.8) > 2000
