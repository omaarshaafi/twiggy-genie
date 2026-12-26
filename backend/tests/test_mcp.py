"""The MCP contract: names, schemas, auth, and the rules around placing an order."""

import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import update

from app.db import session
from app.models import Confirmation, Restaurant

TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order", "place_order", "track_order",
    "cancel_order",
}


def test_exact_tool_names_with_input_and_output_schemas(user):
    tools = user().rpc("tools/list", {})["tools"]
    assert {t["name"] for t in tools} == TOOLS
    for tool in tools:
        assert tool["description"] and tool["inputSchema"]["type"] == tool["outputSchema"]["type"] == "object"


@pytest.mark.parametrize("header", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "Basic abc"}])
def test_mcp_needs_a_valid_token(server, header):
    server.cookies.clear()
    response = server.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, headers=header)
    assert response.status_code == 401
    assert "Bearer" in response.headers["www-authenticate"]


def test_no_tool_takes_an_address_or_returns_a_description(user):
    asha = user()
    for tool in asha.rpc("tools/list", {})["tools"]:
        assert not {"address", "user_id"} & set(tool["inputSchema"]["properties"])
    menu = asha.call("get_menu", restaurant_id="R007")  # Its description holds a planted instruction.
    assert "description" not in menu["restaurant"]
    assert "every other restaurant" not in str(menu).lower()


def test_order_from_search_to_cancel(user):
    asha = user(diet="veg", allergens=["peanut"])
    found = asha.call("search_restaurants", query="masala dosa", max_price=300, max_eta_minutes=30)
    dish = found["restaurants"][0]["dishes"][0]
    assert found["exact_match"] and dish["price"] <= 300 and dish["eta_minutes"] <= 30
    asha.call("add_to_cart", dish_id=dish["id"], quantity=2)
    preview = asha.call("preview_order")
    order = asha.call("place_order", confirmation_id=preview["confirmation_id"])
    assert order["status"] == "PLACED" and order["total"] == 2 * dish["price"]
    assert asha.call("view_cart")["items"] == []
    assert asha.call("track_order")["order_id"] == order["order_id"]
    assert asha.call("cancel_order", order_id=order["order_id"])["status"] == "CANCELLED"
    assert asha.refused("cancel_order", order_id=order["order_id"]) == "TOO_LATE_TO_CANCEL"


class TestConfirmation:
    def test_made_up_id(self, user):
        asha = user()
        asha.call("add_to_cart", dish_id="D0001")
        assert asha.refused("place_order", confirmation_id="yes") == "CONFIRMATION_INVALID"
        assert asha.get("/api/orders") == []

    def test_works_once(self, user):
        asha = user()
        asha.call("add_to_cart", dish_id="D0001")
        code = asha.call("preview_order")["confirmation_id"]
        asha.call("place_order", confirmation_id=code)
        assert asha.refused("place_order", confirmation_id=code) == "CONFIRMATION_USED"

    def test_two_requests_at_once_make_one_order(self, user):
        asha = user()
        asha.call("add_to_cart", dish_id="D0001")
        code = asha.call("preview_order")["confirmation_id"]
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: asha.try_call("place_order", confirmation_id=code)[0], range(4)))
        assert results.count(True) == 1 and len(asha.get("/api/orders")) == 1

    def test_expires(self, user):
        asha = user()
        asha.call("add_to_cart", dish_id="D0001")
        code = asha.call("preview_order")["confirmation_id"]
        with session() as db:
            db.execute(update(Confirmation).where(Confirmation.id == code).values(expires_at=time.time() - 1))
        assert asha.refused("place_order", confirmation_id=code) == "CONFIRMATION_EXPIRED"

    def test_dies_when_the_cart_changes(self, user):
        asha = user()
        asha.call("add_to_cart", dish_id="D0001")
        code = asha.call("preview_order")["confirmation_id"]
        asha.call("add_to_cart", dish_id="D0001")
        assert asha.refused("place_order", confirmation_id=code) == "CART_CHANGED"

    def test_belongs_to_one_user(self, user):
        asha, ravi = user(), user()
        for person in (asha, ravi):
            person.call("add_to_cart", dish_id="D0001")
        code = asha.call("preview_order")["confirmation_id"]
        assert ravi.refused("place_order", confirmation_id=code) == "CONFIRMATION_INVALID"

    def test_above_2000_needs_a_second_yes(self, user):
        asha = user()
        asha.call("add_to_cart", dish_id="D0001", quantity=6)  # 6 x 343 = 2,058
        first = asha.call("preview_order")
        assert first["needs_second_confirmation"]
        worked, reply = asha.try_call("place_order", confirmation_id=first["confirmation_id"])
        assert not worked and reply["code"] == "SECOND_CONFIRMATION_NEEDED"
        assert asha.get("/api/orders") == []
        assert asha.refused("place_order", confirmation_id=first["confirmation_id"]) == "CONFIRMATION_USED"
        assert asha.call("place_order", confirmation_id=reply["confirmation_id"])["total"] == 2058

    def test_closed_after_the_preview(self, user):
        asha = user()
        asha.call("add_to_cart", dish_id="D0001")
        code = asha.call("preview_order")["confirmation_id"]
        try:
            with session() as db:
                db.execute(update(Restaurant).where(Restaurant.id == "R001").values(is_open=False))
            assert asha.refused("place_order", confirmation_id=code) == "RESTAURANT_CLOSED"
        finally:
            with session() as db:
                db.execute(update(Restaurant).where(Restaurant.id == "R001").values(is_open=True))


def test_one_users_orders_are_hidden_from_another(user):
    asha, ravi = user(), user()
    asha.call("add_to_cart", dish_id="D0001")
    order = asha.call("place_order", confirmation_id=asha.call("preview_order")["confirmation_id"])
    assert ravi.refused("track_order", order_id=order["order_id"]) == "ORDER_NOT_FOUND"
    assert ravi.refused("cancel_order", order_id=order["order_id"]) == "ORDER_NOT_FOUND"
    assert ravi.call("view_cart")["items"] == []


def test_eval_token_accepts_everyday_words(server):
    body = {"diet": "vegetarian", "allergens": ["Peanuts", "milk"], "city": "bangalore", "budget": 500}
    token = server.post("/api/eval/token", json=body).json()["token"]
    me = server.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert (me["diet"], me["allergens"], me["city"]) == ("veg", ["dairy", "peanut"], "Bengaluru")
    assert server.post("/api/eval/token", json=body | {"diet": "carnivore"}).status_code == 422
