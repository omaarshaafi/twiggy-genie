"""What happens between speech recognition's guesses and a request Genie can act on."""

import pytest

from app.genie.understand import best_heard, read


@pytest.mark.parametrize(("said", "food"), [
    ("mughali food", ["mughlai"]), ("hyderbadi biriyani", ["hyderabadi biryani"]),
    ("two masala dosha", ["masala dosa"]),
    ("butter none and paneer butter masala", ["butter naan", "paneer butter masala"]), ("mint tea", ["mint tea"]),
    ("tea and samosa", ["chai", "samosa"]), ("chicken sixty five", ["chicken 65"]), ("set dosa", ["set dosa"]),
    ("lebanese food", ["arabian"]), ("chhole bhature", ["chole bhature"]), ("daal makhani", ["dal makhani"]),
])
def test_spoken_and_misspelt_names(said, food):
    assert [i.query for i in read(said).items] == food


@pytest.mark.parametrize(("said", "quantity"), [
    ("chicken 65", 1), ("two chicken 65", 2), ("chicken 65 for three", 3), ("double ka meetha", 1), ("5 rotis", 5),
])
def test_a_number_in_a_name_is_not_a_quantity(said, quantity):
    assert read(said).items[0].quantity == quantity


@pytest.mark.parametrize(("guesses", "chosen"), [
    (["chicken brianna for two", "chicken biryani for two"], "chicken biryani for two"),
    (["get me to masala dosas"], "get me two masala dosas"),
    (["add for samosas"], "add four samosas"),
    (["paneer tikka", "paneer burger"], "paneer tikka"),  # The likeliest guess wins when it makes sense.
    (["order to go"], "order to go"),
    # What Chrome really returned for "Hyderabadi chicken biryani for two", "Two masala dosas and a filter coffee"
    # and "I want Mughlai food", read out by a computer voice.
    (["Hyderabad Chicken Biryani photo", "Idea balance chicken biryani photo", "Hyderabad Chicken Biryani for 2"],
     "Hyderabad Chicken Biryani for 2"),
    (["Tum masala dosage and a filter coffee", "Tum masala doses and a filter coffee"],
     "two masala dosage and a filter coffee"),
    (["I want monthly food", "I want money food"], "I want Mughlai food"),
])
def test_the_guess_that_names_real_food_is_used(guesses, chosen):
    assert best_heard(guesses) == chosen


def test_a_guess_never_adds_a_yes_or_drops_an_allergy():
    assert best_heard(["yet", "yes"]) == "yet"
    assert best_heard(["no peanuts pat tie", "peanuts pad thai"]) == "no peanuts pat tie"
    assert best_heard(["no", "yes"]) == "no"


def test_the_chat_says_what_it_heard(server, user):
    asha = user(city="Hyderabad")
    reply = server.post("/api/chat", headers=asha.headers, json={
        "message": "chicken brianna", "guesses": ["chicken brianna", "chicken biryani"],
    }).text
    assert '"heard": "chicken biryani"' in reply and "Biryani" in reply


def test_the_main_dish_is_kept_when_no_place_has_everything(server):
    server.post("/api/auth/demo", json={"persona": "all"})
    server.post("/api/chat", json={"message": "sushi and garlic naan"})
    cart = server.get("/api/cart").json()
    server.cookies.clear()
    assert "Sushi" in cart["items"][0]["name"]
