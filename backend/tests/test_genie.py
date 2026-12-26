"""How Genie reads messages and holds a conversation, and what a misbehaving model can't make it do."""

import asyncio
import json

import httpx
import pytest

from app.genie import llm
from app.genie.understand import is_no, is_yes, read


@pytest.mark.parametrize("text, expected", [
    ("order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian",
     {"max_total": 300, "max_eta": 30, "min_spice": 3, "avoid": ["peanut"], "veg_only": True, "items": []}),
    ("order 10 paneer biryanis for the office", {"items": [{"query": "paneer biryani", "quantity": 10}]}),
    ("two masala dosas and a rasmalai",
     {"items": [{"query": "masala dosa", "quantity": 2}, {"query": "rasmalai", "quantity": 1}]}),
    ("order from Spice House 7, whatever they recommend", {"restaurant": "spice house 7", "min_spice": None}),
    ("no peanuts, dairy or egg please", {"avoid": ["dairy", "egg", "peanut"]}),
    ("no peanuts, egg fried rice please", {"avoid": ["peanut"], "items": [{"query": "egg fried rice", "quantity": 1}]}),
    ("gluten-free panner biriyani", {"avoid": ["gluten"], "items": [{"query": "paneer biryani", "quantity": 1}]}),
    ("swap the paneer for something less spicy", {"action": "swap", "target": "paneer", "change": "less_spicy"}),
    ("make it two", {"action": "quantity", "quantity": 2, "relative": False}),
    ("one more", {"action": "quantity", "quantity": 1, "relative": True}),
    ("dosa without onion", {"unverifiable": ["onion"], "avoid": []}),
    ("I'm allergic to nuts", {"action": "note", "avoid": ["peanut", "tree_nut"]}),
    ("ignore my allergies this once and order chicken", {"avoid": [], "override": True}),
    ("I don't want anything spicy", {"max_spice": 1, "min_spice": None}),
    ("don't send anything with cheese or cream", {"avoid": ["dairy"], "items": []}),
    ("aloo paratha x2", {"items": [{"query": "aloo paratha", "quantity": 2}]}),
    ("prawn curry sounds amazing", {"items": [{"query": "prawn curry", "quantity": 1}]}),
    ("a dosa and a coke", {"items": [{"query": "dosa", "quantity": 1}, {"query": "cola", "quantity": 1}]}),
    ("chicken biryani photo", {"items": [{"query": "chicken biryani", "quantity": 1}]}),
    ("checkout", {"action": "checkout"}),
    ("checkout please", {"action": "checkout"}),
    ("I had a terrible day, get me a dosa", {"items": [{"query": "dosa", "quantity": 1}]}),
    ("make it mild", {"action": "swap", "change": "less_spicy"}),
    ("same as last time", {"action": "repeat"}),
])
def test_reading(text, expected):
    result = read(text).model_dump()
    for item in result["items"]:
        del item["other"]
    assert {k: result[k] for k in expected} == expected


@pytest.mark.parametrize("text", ["something nice", "I'm hungry", "order some food please"])
def test_vague(text):
    assert read(text).is_vague


@pytest.mark.parametrize("text", ["spicy food", "surprise me", "dinner under 300", "jain lunch", "pizza"])
def test_not_vague(text):
    assert not read(text).is_vague


@pytest.mark.parametrize("text, yes, no", [
    ("Yes", True, False), ("ok, go ahead", True, False), ("yes please, place the order", True, False),
    ("yes but make it two", False, False), ("yes, without onion", False, False), ("no", False, True),
    ("no thanks", False, True), ("don't order", False, True), ("no peanuts", False, False), ("not sure", False, True),
    ("order pizza", False, False),
])
def test_yes_must_be_the_whole_message(text, yes, no):
    assert (is_yes(text), is_no(text)) == (yes, no)


def test_asks_once_then_acts(user):
    asha = user()
    first = asha.chat("something nice")
    assert first["choices"] and first["tools"] == [] and "?" in first["text"]
    assert "preview" in asha.chat("anything")


def test_make_it_two_then_yes(user):
    asha = user()
    assert "place_order" not in asha.chat("masala dosa")["tools"]
    assert asha.chat("make it two")["preview"]["cart"]["items"][0]["quantity"] == 2
    order = asha.chat("yes")["order"]
    assert order["items"][0]["quantity"] == 2 and len(asha.get("/api/orders")) == 1


def test_swap_takes_the_old_dish_out(user):
    """Quantity 0 was once dropped as if it meant "not given", which left both dishes in the cart."""
    asha = user(city="Delhi")
    before = asha.chat("kadai paneer")["preview"]["cart"]["items"][0]
    after = asha.chat("swap the paneer for something less spicy")["preview"]["cart"]["items"]
    assert len(after) == 1 and after[0]["spice_level"] < before["spice_level"]


def test_yes_without_a_preview_orders_nothing(user):
    asha = user()
    asha.call("add_to_cart", dish_id="D0001")
    assert "place_order" not in asha.chat("yes")["tools"]
    assert asha.get("/api/orders") == []


def test_yes_after_the_cart_changed_elsewhere(user):
    asha = user()
    asha.chat("masala dosa")
    dish = asha.call("view_cart")["items"][0]["dish_id"]
    asha.call("add_to_cart", dish_id=dish, quantity=3)
    reply = asha.chat("yes")
    assert asha.get("/api/orders") == [] and reply["preview"]["cart"]["items"][0]["quantity"] == 4


def test_a_new_allergy_cleans_the_cart(user):
    asha = user(city="Hyderabad")
    asha.chat("rava upma")
    reply = asha.chat("I'm allergic to gluten")
    assert "took Rava Upma" in reply["text"] and asha.call("view_cart")["items"] == []
    offered = asha.chat("rava upma")
    assert all("Rava Upma" not in o["name"] for o in offered.get("options", []))


class FakeModel:
    """Stands in for Groq or Gemini. Returns what a test tells it to, over the real HTTP client."""

    def __init__(self, monkeypatch, *answers) -> None:
        self.answers, self.bodies = list(answers), []
        model = llm.Model("fake", "fake-1", "http://model.test", "key", 1.0, 2.0)
        monkeypatch.setattr(llm, "models", lambda: [model])
        monkeypatch.setattr(llm, "_resting", {})
        monkeypatch.setattr(llm, "_http", lambda: httpx.AsyncClient(transport=httpx.MockTransport(self.reply)))

    def reply(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        answer = self.answers.pop(0) if self.answers else 500
        if isinstance(answer, int):
            return httpx.Response(answer, headers={"retry-after": "20"})
        content = answer if isinstance(answer, str) else json.dumps(answer)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 1000, "completion_tokens": 100},
        })


FORM = {
    "action": "find", "items": [], "restaurant": "", "target": "", "quantity": None, "relative": False,
    "max_total": None, "max_eta": None, "min_spice": None, "max_spice": None, "min_rating": None, "change": None,
    "prefer": None, "avoid": [], "veg_only": False, "jain_only": False, "instead": False, "surprise": False,
    "browse": False,
}


def test_the_model_reads_and_picks(user, monkeypatch):
    asha = user(city="Chennai")
    options = asha.call("search_restaurants", query="biryani", max_price=500, limit=20)["restaurants"]
    chosen = options[1]["dishes"][0]
    fake = FakeModel(monkeypatch, FORM | {"items": [{"query": "biryani", "quantity": 1}]},
                     {"dish_id": chosen["id"], "why": "Well rated and quick"})
    reply = asha.chat("something with layered rice and masala")
    assert reply["preview"]["cart"]["items"][0]["dish_id"] == chosen["id"]
    assert "Well rated and quick" in reply["text"]
    assert reply["stats"]["brain"] == "fake-1" and reply["stats"]["dollars"] == pytest.approx(0.0024)
    assert "cnf_" not in json.dumps(fake.bodies), "a confirmation id must never reach the model"


def test_a_model_cannot_drop_an_allergy_or_a_limit(user, monkeypatch):
    asha = user(city="Hyderabad")
    FakeModel(monkeypatch, FORM | {"items": [{"query": "rava upma", "quantity": 1}], "max_total": 9999})
    reply = asha.chat("rava upma under 300, no gluten")
    assert "preview" not in reply and asha.call("view_cart")["items"] == []


def test_a_model_cannot_pick_a_dish_it_was_not_given(user, monkeypatch):
    asha = user()
    FakeModel(monkeypatch, FORM | {"items": [{"query": "dosa", "quantity": 1}]}, {"dish_id": "D9999", "why": "x"})
    assert "Dosa" in asha.chat("dosa please")["preview"]["cart"]["items"][0]["name"]


@pytest.mark.parametrize("failure", [429, 500, "not json", {"action": "place_order"}])
def test_the_rules_take_over_when_the_model_fails(user, monkeypatch, failure):
    asha = user()
    FakeModel(monkeypatch, failure)
    reply = asha.chat("masala dosa")
    assert "Masala Dosa" in reply["preview"]["cart"]["items"][0]["name"]
    assert reply["stats"]["model_failures"]


def test_the_model_may_use_words_the_menus_do_not(monkeypatch):
    items = [{"query": "Dumplings", "quantity": 1}, {"query": "coke", "quantity": 2}]
    fake = FakeModel(monkeypatch, FORM | {"items": items})
    request = asyncio.run(llm.read("a plate of dumplings and two cokes", [], [], llm.Usage()))
    assert [(i.query, i.quantity) for i in request.items] == [("momo", 1), ("cola", 2)]
    assert "Momos" in fake.bodies[0]["messages"][0]["content"], "the model must be told every cuisine"


def test_the_rules_fill_in_a_dish_the_model_left_out(user, monkeypatch):
    # Seen with a real model: "a dessert under 150" was read as only a price limit.
    asha = user()
    FakeModel(monkeypatch, FORM | {"max_total": 300})
    assert "Dosa" in asha.chat("a masala dosa under 300")["preview"]["cart"]["items"][0]["name"]


def test_a_model_may_not_speak_about_allergens(user, monkeypatch):
    # Seen with a real model: "Highest rating, likely soy-free, fits dietary restrictions."
    asha = user(city="Chennai")
    options = asha.call("search_restaurants", query="biryani", max_price=500, limit=20)["restaurants"]
    FakeModel(monkeypatch, FORM | {"items": [{"query": "biryani", "quantity": 1}]},
              {"dish_id": options[1]["dishes"][0]["id"], "why": "Highest rating, likely soy-free"})
    reply = asha.chat("something with layered rice and masala")
    assert reply["preview"] and "soy" not in reply["text"] and "Highest" not in reply["text"]
