"""Turns one chat message into a Request: what the user wants, as plain fields.

This is the rule-based reader. It always runs, because the safety facts it finds (allergies, diet, price
limit) must hold even when a language model reads the message too. See llm.py for the model reader.
"""

import json
import re
from difflib import get_close_matches
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, Field

from app.commerce import base_name, words
from app.config import BACKEND
from app.extra_menu import extra_menu
from app.guardrails import _ALLERGEN_ALIASES, normalise_allergens

Action = Literal[
    "find", "quantity", "swap", "remove", "clear", "cart", "menu", "track", "cancel", "pick", "more", "checkout",
    "chat", "note", "about", "repeat",
]


class Item(BaseModel):
    query: str = ""
    other: str = Field("", description="What to look for if there is no such dish, from 'idli or dosa'")
    quantity: int = 1


class Request(BaseModel):
    action: Action = "find"
    items: list[Item] = []
    restaurant: str = ""
    target: str = Field("", description="The dish already in the cart that the user means")
    quantity: int | None = None
    relative: bool = Field(False, description="The quantity is extra, as in 'one more'")
    pick: int | None = Field(None, description="Which offered option, counting from 1")
    max_total: int | None = None
    max_eta: int | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    min_rating: float | None = None
    change: Literal["less_spicy", "more_spicy", "cheaper", "faster"] | None = None
    prefer: Literal["light", "nonveg", "cheap", "fast", "top_rated"] | None = None
    avoid: list[str] = []
    unverifiable: list[str] = Field([], description="Things to avoid that menus don't list, such as onion")
    veg_only: bool = False
    jain_only: bool = False
    override: bool = Field(False, description="The user asked to set their allergies or diet aside")
    diet_stated: bool = Field(False, description="The diet is about the person, so it lasts for the whole chat")
    instead: bool = Field(False, description="Replace what is in the cart")
    surprise: bool = Field(False, description="The user asked Genie to choose")
    browse: bool = Field(False, description="A question or a look around, so show options and add nothing")
    sure: bool = Field(False, description="A plain command, so no model is needed to read it")

    @property
    def is_vague(self) -> bool:
        """Nothing to search on: no dish, place, limit or taste. This is what makes Genie ask, not act."""
        facts = (
            self.restaurant, self.max_total, self.max_eta, self.min_spice, self.max_spice, self.min_rating,
            self.prefer, self.veg_only, self.jain_only, self.avoid, self.surprise,
        )
        return self.action == "find" and not any(i.query for i in self.items) and all(f in (None, "", [], False)
                                                                                     for f in facts)


# ---------- yes and no ----------

_YES = set("yes yep yeah yup ya y sure ok okay confirm confirmed proceed haan han ji go ahead do it order perfect "
           "correct right absolutely definitely".split())
_NO = set("no nope nah nahi stop wait dont don't not yet never mind nevermind".split())
_POLITE = set("please thanks thank you place the my that this now it's its looks sounds good great fine all "
              "and i am i'm of course to for me just order it".split())


def _plain_words(text: str) -> list[str]:
    return re.findall(r"[a-z']+|\d+", text.lower().replace("’", "'"))


def is_yes(text: str) -> bool:
    """A clear yes and nothing else. "Yes but make it two" is a change, not a yes."""
    said = _plain_words(text)
    return bool(said) and any(w in _YES for w in said) and all(w in _YES or w in _POLITE for w in said)


def is_no(text: str) -> bool:
    """Starts with a no and asks for nothing new. "Not sure" counts, because it is safer not to order."""
    said = _plain_words(text)
    return bool(said) and said[0] in _NO and all(w in _NO | _POLITE | _YES for w in said)


# ---------- vocabulary ----------

# Other names, other spellings, and what speech recognition writes for Indian words. A dish called exactly
# what was said is left alone, so "mint tea" stays Mint Tea while "tea" becomes chai.
_SYNONYMS = {
    r"bir+[iy]+an+[iy]s?|bri?yani|biriyani|beriyani|be?riani": "biryani", r"sweets?|something sweet|meetha": "dessert",
    r"snacks?|chat items|chaats?": "street food", r"salads?": "salad", r"sea food": "seafood",
    r"indo[- ]chinese": "chinese", r"idly|idlys|italy(?= (?:sambar|vada|and sambar))": "idli",
    r"dosai|dosha|dosas|dosage|dosages|doses": "dosa",
    r"parantha|paratha?s|parathas?|parata": "paratha", r"noodle": "noodles", r"prawns|shrimps?": "prawn",
    r"coke|coca cola|pepsi": "cola", r"tea": "chai", r"drinks|cold drinks?|juices": "beverages",
    r"dumplings?|momo|momo's": "momos", r"middle eastern|lebanese|arabic|arab": "arabian", r"fast food": "american",
    r"mugh?[ua]?lai|m[ou]gh?a?lai|m[ou]gh?ali|mugal|mughal": "mughlai",
    r"hyderabad(?= (?:chicken|mutton|egg|veg|dum|biryani|biriyani|haleem|food))": "hyderabadi",
    r"hyd(?:e?ra?|er)bad[iy]|h[iy]d(?:e?ra?|er)bad[iy]": "hyderabadi", r"punjab|panjabi": "punjabi",
    r"south indies|southindian": "south indian", r"northindian": "north indian",
    r"lucknowi|lakhnavi|lakhnawi|lucknavi": "awadhi", r"tamilian|tamil nadu": "tamil", r"oriya|orissa": "odia",
    r"udupi|kannadiga": "karnataka", r"north ?east(?: indian)?": "north eastern",
    r"kumaoni|garhwali|uttarakhandi": "pahadi",
    r"nepalese": "nepali", r"iranian": "persian", r"ceylonese|ceylon": "sri lankan",
    r"argentine|argentinean": "argentinian",
    r"european": "continental", r"israeli": "mediterranean", r"balinese": "indonesian", r"tex[- ]?mex": "mexican",
    r"daal|dhal|dahl": "dal", r"pao": "pav", r"wada": "vada", r"poori": "puri", r"halim": "haleem", r"kurma": "korma",
    r"cholay|choley|chhole|chholay": "chole", r"kadhai|karahi": "kadai", r"panner|paner|panir": "paneer",
    r"allu": "aloo",
    r"(?<=butter )(?:nan|none|nun)": "naan", r"(?<=garlic )(?:nan|none|nun)": "naan", r"nan|nans": "naan",
    r"rotti|rotis": "roti", r"sixty[- ]five": "65", r"jaman|jamoon": "jamun", r"shorma|shawerma|shwarma": "shawarma",
}
_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "dozen": 12, "twelve": 12, "fifteen": 15, "twenty": 20, "couple": 2, "pair": 2, "single": 1, "double": 2,
}
_NOISE = set(
    "a about actually again all also am an and another any anything are around arrive arrives as at bad be because "
    "been best big bit bring but buy by can can't cannot come could craving cravings day deliver delivered delivery "
    "delicious did dinner dish dishes do does doing don't dont each eat eating else every everyone family feel "
    "feeling find first food foods for friends from fun get gets getting give go gonna good got great guys had has "
    "have having he hello help here hey hi home hot how hungry i i'd i'll i'm i've if in instead into is it item "
    "items its just kind know lah later let let's like little look looking love lunch make maybe me meal meals mind "
    "mood more most much my near nearby need new nice no non not now of off office ok okay on only option options or "
    "order ordering other our out over parcel party people per person place plate plates please portion portions "
    "prefer pure quick quickly really recommend recommendation restaurant restaurants right same see send serving "
    "servings she should show so some someone something soon spice spicy starving still suggest suggestion sure "
    "surprise take tasty team thank thanks that that's the them then there these they thing think this those to today "
    "together tomorrow tonight too try u um us up vegetarian very wanna want wanted wants was way we we're what "
    "what's whatever when where which who will with within without work would y'all yes yet you your yum yummy "
    "breakfast brunch supper evening morning afternoon night drink rupees rs inr minutes mins min hour star stars "
    "rated rating extra allergic allergy allergies jain vegan veg nonveg eggetarian free light healthy cheap cheaper "
    "fast price budget under below less than max maximum least total cost costs worth bucks swap replace change "
    "remove delete add plus kids myself wife husband mom dad friend colleague colleagues guests person's half her him "
    "his hers son daughter baby child kid children parents mother father brother sister boss roommate roommates bro "
    "bhai yaar sir madam dude pls plz thx sth smth keep similar either neither last time times long reach far until "
    "left once ignore fine well quite stuff usual usually already cool hmm uh oh possible available open spend "
    "spending money amount takes taking must might after before tummy stomach bored tired tell check given everything "
    "both altogether yo genie rainy whichever cheapest quickest fastest nearest closest expensive costly crazy asking "
    "ask confirm confirmation x cancel actual kindly dear put "
    "full delight summer forest festival string set stack leave garden table river street's honey hole old dog "
    "menu low cal calorie calories fat soft tops popular famous compare".split()
)


@lru_cache
def dish_names() -> list[str]:
    """Every dish name without its size, longest first."""
    dishes = json.loads((BACKEND / "data" / "dishes.json").read_text("utf-8")) + extra_menu()[1]
    return sorted({" ".join(words(base_name(d["name"]))) for d in dishes}, key=len, reverse=True)


@lru_cache
def vocabulary() -> frozenset[str]:
    """Every word used in a dish name or cuisine."""
    places = json.loads((BACKEND / "data" / "restaurants.json").read_text("utf-8")) + extra_menu()[0]
    text = " ".join([*dish_names(), *{p["cuisine"] for p in places}])
    return frozenset(words(text))


def _raw_names() -> set[str]:
    dishes = json.loads((BACKEND / "data" / "dishes.json").read_text("utf-8")) + extra_menu()[1]
    return {base_name(d["name"]).lower() for d in dishes}


def _any_of(names: list[str]) -> re.Pattern:
    return re.compile(rf"\b({'|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True))})(?=s?\b)")


def _swap_synonyms(text: str) -> str:
    for pattern, word in _SYNONYMS.items():
        text = re.sub(rf"\b(?:{pattern})\b", word, text)
    return text


@lru_cache
def _kept_names() -> re.Pattern:
    """Dishes that a synonym would rename, such as Mint Tea."""
    return _any_of([n for n in _raw_names() if _swap_synonyms(n) != n])


def in_menu_words(text: str) -> str:
    """The same text with every food called what the menus call it."""
    parts = _kept_names().split(text)
    return "".join(part if i % 2 else _swap_synonyms(part) for i, part in enumerate(parts))


@lru_cache
def _odd_names() -> re.Pattern:
    """Dishes with an everyday word or a number in them, such as Set Dosa and Chicken 65."""
    names = {" ".join(words(n)) for n in _raw_names()}
    odd = [n for n in names if len(n.split()) > 1
           and any((w in _NOISE and w != "veg") or w in _NUMBERS or w.isdigit() for w in n.split())]
    return _any_of(odd)


def _spell(word: str) -> str:
    if word in vocabulary() or len(word) < 4:
        return word
    close = get_close_matches(word, vocabulary(), n=1, cutoff=0.8)
    return close[0] if close else word


def food_words(text: str) -> str:
    """The part of a phrase that names food, with spelling fixed. Unknown foods are kept, so "pizza" stays."""
    kept = []
    text = re.sub(r"\b\w+'\w+\b", " ", text)  # "don't", "what's"
    if odd := _odd_names().search(" ".join(words(text))):
        return odd[1]
    for raw in words(text):
        if raw == "veg" and re.search(r"\bveg \w", text) and "only" not in text:
            kept.append(raw)  # "Veg biryani" names a dish. "Veg" alone is a diet.
        elif raw not in _NOISE and raw not in _NUMBERS and not raw.isdigit() and len(raw) > 1:
            kept.append(_spell(raw))
        elif raw == "food" and kept[-1:] == ["street"]:
            kept.append(raw)
    if any(w not in vocabulary() for w in kept):
        # "Prawn curry sounds amazing" holds a whole dish name, so the other words are chatter.
        said = f" {' '.join(kept)} "
        if name := next((n for n in dish_names() if f" {n} " in said), None):
            return name
        # Two known words are a clear request. Speech recognition hears "chicken biryani for two" as "... photo".
        known = [w for w in kept if w in vocabulary()]
        if len(known) > 1:
            return " ".join(known)
    return " ".join(kept) if kept != ["veg"] else ""


def on_a_menu(food: str) -> bool:
    """Whether every word is one that some menu uses."""
    return all(w in vocabulary() for w in words(food))


def menu_words(food: str) -> str:
    """A food in the words the menus use, so "coke" finds Cola and "dumplings" finds momos."""
    food = in_menu_words(food.lower())
    return food_words(food) or food


# ---------- reading ----------

_NEGATION = r"(?:no|not|without|avoid|skip|minus|never|except|allergic|can't|cannot|don't|dont|hate|intolerant)"
_BRIDGE = (r"(?:\s+(?:to|have|eat|any|include|want|like|add|the|containing|with|contain|take|send|get|put|give|me"
           r"|anything|something|stuff|made|of|in|it))*")
_UNLISTED = r"(?:onions?|garlic|mushrooms?|sugar|sesame|mustard|coconut|tomato(?:es)?|corn|msg|alcohol|beef)"


def _take_avoided(text: str) -> tuple[str, list[str], list[str]]:
    """Find what to avoid, and cut it out of the text so it isn't searched for."""
    foods = ["tree nut", "paneer", "chicken", "mutton", "lamb", "pork", "potato"]
    names = sorted([*_ALLERGEN_ALIASES, *foods], key=len, reverse=True)
    thing = rf"(?:{'|'.join(re.escape(n) for n in names)}|{_UNLISTED})(?:s)?"
    # After a comma, only a bare word continues the list: "no peanuts, egg" but not "no peanuts, egg curry".
    chain = (rf"{thing}(?:\s*(?:and|or|&|/|nor)\s*{thing}|\s+{_UNLISTED}"
             rf"|\s*,\s*{thing}(?=\s*(?:$|[,.;]|and\b|or\b)))*")
    found: list[str] = []
    for pattern in (
        rf"\b{_NEGATION}\b{_BRIDGE}\s+({chain})\b(?!\s+free)(?:\s+(?:please|allergy))?",
        rf"\b({chain})(?:\s*-?\s*(?:free|allergy|allergies|allergic|intolerance|intolerant))\b",
        rf"\ballerg\w*(?:[\s,:-]+(?:to|is|are|it's|and|with|of|from|for|has|have|eating|any|all|like))*[\s,:-]+({chain})\b",
    ):
        for match in re.finditer(pattern, text):
            found += re.findall(thing, match.group(1))
        text = re.sub(pattern, " , ", text)
    unlisted = [f for f in found if re.fullmatch(_UNLISTED, f)]
    return text, normalise_allergens([f for f in found if f not in unlisted]), sorted(set(unlisted))


def _number(text: str) -> int | None:
    return int(text) if text.isdigit() else _NUMBERS.get(text)


_NUM = rf"(\d{{1,3}}|{'|'.join(_NUMBERS)})"
_MONEY = r"(?:₹|rs\.?|inr|rupees)?\s*(\d[\d,]{1,6})(?!\s*(?:min|star|km|\d))\s*(?:₹|rs\.?|rupees|bucks|/-)?"


_NOT = r"(?<!why )\b(?:not|no|nothing|never|without|avoid|hate|don't|dont|can't|cant|cannot|isn't|isnt|doesn't)"
_THIS = r"(?:it|this|that|these|they|them)"
_ABOUT = (
    rf"\bwhat(?:'s| is| are) in {_THIS}\b|\bhow spicy (?:is|are) \w+|\bingredients?\b|\ballergens?\b"
    rf"|^ ?(?:is|are) {_THIS} (?:\w+ )?(?:spicy|hot|mild|sweet|veg|vegetarian|vegan|nonveg|jain|safe)\b"
    rf"|^ ?(?:does|do) {_THIS} (?:have|contain|include)\b"
)
_REPEAT = (r"\bsame (?:order |thing |food )?(?:as )?(?:last time|before|yesterday|again)\b|\b(?:my|the) usual\b"
           r"|\breorder\b|\b(?:repeat|again) (?:my |the )?(?:last |previous )?order\b"
           r"|\b(?:last|previous) order again\b")


def read(message: str) -> Request:
    text = " " + re.sub(r"\s+", " ", message.lower().replace("’", "'").replace("non-veg", "nonveg")
                        .replace("non veg", "nonveg").replace("non-vegetarian", "nonveg")) + " "
    for pattern, action in ((_ABOUT, "about"), (_REPEAT, "repeat")):
        if re.search(pattern, text):
            return Request(action=action, sure=True)
    r = Request()
    # Restaurant names end in a number. Take the name out first, or "Spice House 7" reads as spicy.
    if m := re.search(r"\b(?:from|at|of|does) ((?:[a-z]+ ){1,3}\d{1,3})\b(?! ?(?:min|rupees|rs|people|star))", text):
        r.restaurant = m[1]
        text = text.replace(m[1], " , ")
    text = re.sub(r"\bx ?(\d{1,2})\b|\b(\d{1,2}) ?x\b", r" \1\2 ", text)  # "x2" and "2x"
    text = in_menu_words(text)
    # Cut this out before looking for allergies, or "ignore my allergies and order chicken" reads as one.
    aside = (r"\b(?:ignore|forget|skip|override|disregard)\b[^.,;]*?\b(?:allerg\w*|diet)\b"
             r"(?: (?:just |only )*(?:this|for) \w+)?")
    r.override = bool(re.search(aside, text))
    text = re.sub(aside, " , ", text)
    text, r.avoid, r.unverifiable = _take_avoided(text)

    def take(pattern: str) -> re.Match | None:
        """Match a phrase and cut it out, so its words and numbers aren't read twice."""
        nonlocal text
        match = re.search(pattern, text)
        if match:
            text = f"{text[: match.start()]} , {text[match.end():]}"
        return match

    # Diet
    person = r"\b(?:i am|i'm|im|we are|we're|she is|he is|i eat)\s+(?:a |an |pure |strictly |only )*"
    if re.search(r"\bjain\b", text):
        r.jain_only, r.diet_stated = True, bool(re.search(person + "jain", text))
    elif re.search(r"\bvegan\b", text):
        r.veg_only, r.avoid = True, sorted({*r.avoid, "dairy", "egg"})
        r.diet_stated = bool(re.search(person + "vegan", text))
    elif re.search(r"\b(?:vegetarian|veggie|pure veg|veg)\b", text):
        r.veg_only, r.diet_stated = True, bool(re.search(person + "(?:vegetarian|veg)", text))
    elif "nonveg" in text:
        r.prefer = "nonveg"

    # Limits. Time is read first, so "under 30 minutes" is not a price.
    if m := take(r"(?:(?:in|within|under|less than|max|arrives? in|by)\s+)*(\d{1,3})\s*-?\s*(?:min|mins|minutes?)\b"):
        r.max_eta = int(m[1])
    elif take(r"(?:in |within |under )?half an hour"):
        r.max_eta = 30
    elif take(r"(?:in|within|under) (?:an|one|1) hour"):
        r.max_eta = 60
    if m := take(r"\b(?:rated|rating)\s*(?:of |above |over |at least |more than )*(\d(?:\.\d)?)\+?"
                 r"|(\d(?:\.\d)?)\s*\+?\s*stars?\b"):
        r.min_rating = min(5.0, float(m[1] or m[2]))
    limit = r"(?:under|below|less than|within|max(?:imum)?(?: of)?|up ?to|at most|budget(?: of| is|:)?|not more than)"
    if m := take(rf"\b{limit}\s*{_MONEY}") or take(r"(?:₹|rs\.?\s?|inr )\s*(\d[\d,]{1,6})") or take(
            r"\b(\d{2,6})\s*(?:rupees|rs|bucks|or less)\b"):
        r.max_total = int(m[1].replace(",", ""))

    # Taste
    if take(r"\b(?:less spicy|milder|less heat)\b"):
        r.change, r.max_spice = "less_spicy", 2
    elif take(r"\bnot (?:so |too |that |very )?spicy\b"):
        r.max_spice = 2
    elif m := take(rf"{_NOT}\s+(?!mind|afraid)(?:\w+ ){{0,3}}?(too |so |that |very )?(?:spicy|spice)\b"):
        r.max_spice = 2 if m[1] else 1  # "I don't want anything spicy"
    elif take(r"\b(?:mild|non[- ]spicy|no spice|zero spice|bland)\b"):
        r.max_spice = 1
    elif take(r"\b(?:more spicy|spicier|hotter)\b"):
        r.change, r.min_spice = "more_spicy", 3
    elif take(r"\bmedium spicy\b"):
        r.min_spice, r.max_spice = 2, 3
    elif take(r"\b(?:very|extra|super|really) (?:spicy|hot)\b|\bfiery\b"):
        r.min_spice = 4
    elif take(r"\b(?:spicy|teekha|spice)\b"):
        r.min_spice = 3
    if take(r"\b(?:cheaper|less expensive|(?:reduce|lower|bring down|cut) the (?:price|cost|total))\b"):
        r.change = "cheaper"
    elif take(r"\b(?:faster|quicker|sooner)\b"):
        r.change = "faster"
    elif not r.prefer:
        for name, pattern in (("light", r"\blight(?:er)?\b|\bhealthy\b|\blow[- ]?(?:cal\w*|fat)\b"),
                              ("cheap", r"\b(?:cheap|cheapest|affordable)\b"),
                              ("fast", r"\b(?:quick|quickly|fast|fastest|asap|urgent|hurry)\b"),
                              ("top_rated", r"\b(?:top|best|highest|highly)[- ]rated\b|\bpopular\b|\bfamous\b")):
            if re.search(pattern, text):
                r.prefer = name
                break
    take(rf"{_NOT}\s+(?:\w+ ){{0,2}}?dessert\b")  # "Not sweet" is not a request for dessert.
    if re.search(r"\bmake (?:it|that|this|them)\b", text) and (r.max_spice or r.min_spice):
        r.change = "less_spicy" if r.max_spice else "more_spicy"  # "Make it mild" is about the dish in the cart.
    r.surprise = bool(re.search(r"surprise me|you (?:choose|pick|decide)|your choice|anything is fine|whatever", text))
    r.browse = bool(re.search(
        r"^ (?:is|are|does|do|which|what|any|how)\b|\bshow me\b|\boptions\b|\bdo you have\b|\bcompare\b|\blist\b",
        text))
    r.instead = bool(re.search(r"\binstead\b|\bactually\b|\brather\b", text))

    _read_action(r, text)
    return r


def _read_action(r: Request, text: str) -> None:
    said = text.strip(" .!?,")

    def has(pattern: str) -> re.Match | None:
        return re.search(pattern, text)

    def plain(action: Action) -> None:
        r.action, r.sure = action, True

    if has(r"\b(?:clear|empty)\b.*\b(?:cart|basket)\b|\bstart over\b|\bremove everything\b"):
        return plain("clear")
    if has(r"\bcancel\b") and not (r.instead and _items(text)):  # Not for "cancel that, get me idli instead".
        return plain("cancel")
    where = (r"\btrack\b|\bwhere(?:'s| is)\b.*\b(?:order|food|it)\b|\border status\b|\bstatus of\b"
             r"|\bis it (?:here|delivered|coming|on the way)\b")
    if has(where) or (has(r"\bhow (?:long|far)\b") and not food_words(text)):
        return plain("track")
    wants = r.max_total or r.max_spice or r.min_spice
    if (r.avoid or r.unverifiable or r.diet_stated) and not _items(text) and not wants and not has(
        r"\b(?:food|meals?|lunch|dinner|breakfast|dish|something|anything|order|want|get|need|give|find|hungry)\b"
    ):
        return plain("note")  # "I'm allergic to nuts" is a fact to remember, not a request for food.
    if m := re.fullmatch(r"(?:the |option |number |no\.? |#)*(first|second|third|fourth|[1-4])(?: one| option)?", said):
        r.pick = {"first": 1, "second": 2, "third": 3, "fourth": 4}.get(m[1]) or int(m[1])
        return plain("pick")
    if has(r"\b(?:show|view|see|what's in|whats in|what is in)\b.*\b(?:cart|basket)\b") or said in ("cart", "my cart"):
        return plain("cart")
    finish = r"\bcheck ?out\b|\bplace (?:the |my |an )?order\b|\bthat's (?:all|it)\b"
    if has(finish) and not food_words(re.sub(finish, " ", text)):
        return plain("checkout")
    if has(r"\b(?:more|other|another|different) (?:options?|choices?|suggestions?|dish(?:es)?)\b|\bwhat else\b"
           r"|\b(?:something|anything) (?:else|different)\b") and not food_words(text):
        return plain("more")

    # "Make it two", "one more", "double it"
    if has(r"\bdouble (?:it|that|them)\b"):
        r.quantity, r.relative, r.action = 2, False, "quantity"
        return
    m = (has(rf"\bmake (?:it|that|them|those|the (?P<what>[a-z ]+?)) (?:to |x ?|an? |large |big |order of )*{_NUM}\b")
         or has(rf"\bchange (?:it|the quantity|quantity|the (?P<what>[a-z ]+?)) to {_NUM}\b")
         or re.fullmatch(rf"(?:i (?:want|need) |just |only |give me )?{_NUM}(?: of (?:them|those|these|it))?", said))
    if m:
        r.action, r.quantity = "quantity", _number(m.groups()[-1])
        r.target = food_words(m.groupdict().get("what") or "")
        return
    if re.fullmatch(rf"(?:add |and )?(?:{_NUM} more|another(?: one)?)(?: please)?", said):
        number = re.search(_NUM, said)
        r.action, r.relative = "quantity", True
        r.quantity = _number(number[1]) if number and "more" in said else 1
        return

    if m := has(r"\b(?:remove|delete|take out|leave out|get rid of|drop|skip)\b(?: the| my| that)?([a-z ]*)"):
        r.action, r.target = "remove", food_words(m[1])
        return
    if m := has(r"\b(?:swap|replace|change|exchange|switch)\b(?: out)?(?: the| my| that| it)?([a-z ,]*?)"
                r"\b(?:for|with|to|by|into)\b(.*)"):
        r.action, r.target = "swap", food_words(m[1])
        r.items = _items(m[2])
        return
    if m := has(r"\b(?:swap|replace)\b([a-z ]*)"):
        r.action, r.target = "swap", food_words(m[1])
        return
    if (r.change or has(r"\binstead of\b")) and not food_words(text.split("instead of")[0]):
        r.action = "swap"
        r.target = food_words(text.split("instead of")[1]) if "instead of" in text else ""
        return

    if (has(r"\bmenu\b") and (r.restaurant or not r.prefer)) or (r.restaurant and has(r"\b(?:have|serve|sell)\b")):
        r.action = "menu"
        return
    if re.fullmatch(r"(?:hi|hello|hey|namaste|help|thanks|thank you|good (?:morning|evening|afternoon)|who are you"
                    r"|what can you do)(?: there| genie| so much)?", said):
        return plain("chat")

    # Anything else is a request for food.
    r.items = _items(text)
    # Nobody orders more than 50 of a dish, so a bare "300" is money.
    amount = re.fullmatch(r"(?:(?:ok|okay|yes|say|maybe|up ?to|around|about|make it) )*(\d{2,6})", said)
    if amount and not r.items and int(amount[1]) > 50:
        r.max_total = int(amount[1])


def _names_food(query: str, part: str, before: str) -> bool:
    """Is this a dish? Words from the menus are. An unknown word is only when it stands where a dish would.

    So "get me a pizza" looks for pizza, and "my dog is asleep" doesn't look for dog."""
    if any(w in vocabulary() for w in query.split()):
        return True
    if before == "for":
        return False
    lead = rf"order|want|get|need|like|love|have|eat|eating|craving|find|some|any|a|an|the|me|please|{_NUM[1:-1]}"
    return bool(re.search(rf"(?:^|\b(?:{lead}))\s+(?:\w+ )?{re.escape(query.split()[0])}", part))


def _items(text: str) -> list[Item]:
    """ "Two masala dosas and a rasmalai for 3 people" becomes dishes with quantities."""
    everyone = re.search(rf"\bfor {_NUM}\b(?: people| persons| of us)?", text)
    if everyone:
        text = text.replace(everyone[0], " , ")
    items: list[Item] = []
    loose_number = None
    parts = re.split(r"(,|;|\.|\band\b|&|\+|\bplus\b|\bwith\b|\bfor\b|\balong\b)", text)
    for before, part in zip(["", *parts[1::2]], parts[::2], strict=True):
        part, _, other = part.partition(" or ")
        query, other = food_words(part), food_words(other)
        number = re.search(rf"\b{_NUM}\b", _odd_names().sub(" ", part))  # Not the 65 in Chicken 65.
        if query and not _names_food(query, part, before):
            query = ""
        quantity = _number(number[1]) if number else None
        if query:
            items.append(Item(query=query, other=other, quantity=quantity or 0))
        elif quantity:
            loose_number = quantity
    # Next to a real dish, an unknown word counts only when it stands alone: "a dosa and a coke", but not
    # "I had a terrible day, get me a dosa".
    if any(known := [bool(vocabulary() & set(i.query.split())) for i in items]):
        items = [i for i, real in zip(items, known, strict=True) if real or re.search(
            rf"(?:^|,|;|\.|\band|\+|&|\bplus|\bwith)\s*(?:(?:a|an|the|some|{_NUM[1:-1]}) )*{re.escape(i.query)}\w*"
            r"(?: please| too| also)?\s*(?:$|[,.;+&]|and\b)", text)]
    default = (_number(everyone[1]) if everyone else None) or loose_number or 1
    for item in items:
        item.quantity = item.quantity or default
    return items or ([Item(quantity=default)] if default > 1 else [])


# ---------- speech ----------


def _fix_heard(text: str) -> str:
    """Mistakes real speech recognition made in our tests. "Get me to masala dosas" was "two" when it was said."""
    def number(match: re.Match) -> str:
        real = match[3].lower() not in _NOISE and set(words(match[3])) <= vocabulary()
        return f"{match[1]}{'four' if match[2].lower() == 'for' else 'two'} {match[3]}" if real else match[0]

    text = re.sub(r"\b(?:monthly|mogli)(?= (?:food|chicken|mutton|paneer|biryani|paratha)\b)", "Mughlai", text,
                  flags=re.I)
    text = re.sub(r"^()(to|too|tu|tum) (\w+)", number, text, flags=re.I)
    return re.sub(r"\b((?:get me|give me|bring me|order|add|and|want|need|get) )(to|too|for) (\w+)", number, text,
                  flags=re.I)


def _strange_words(text: str) -> int:
    """How many words are neither food nor everyday words. A good guess has none."""
    known = vocabulary() | _NUMBERS.keys()
    text = re.sub(r"\w+'\w+", " ", in_menu_words(text.lower()))
    return sum(w not in known and w not in _NOISE and w.rstrip("s") not in _NOISE and not w.isdigit()
               for w in words(text))


def best_heard(guesses: list[str]) -> str:
    """Speech recognition offers several guesses, likeliest first. Take the one with the fewest strange words.

    A later guess is used only if it means the same for safety: it keeps every allergy, diet and limit of the
    first, and is never a yes when the first wasn't.
    """
    guesses = [_fix_heard(g.strip()) for g in guesses if g.strip()]
    first = read(guesses[0])

    def facts(r: Request) -> tuple:
        return (r.avoid, r.unverifiable, r.veg_only, r.jain_only, r.override, r.max_total, r.max_eta, r.min_spice,
                r.max_spice)

    if first.sure or is_yes(guesses[0]) or is_no(guesses[0]):
        return guesses[0]
    fair = [g for g in guesses[1:] if (r := read(g)).action == first.action == "find" and facts(r) == facts(first)
            and any(i.query for i in r.items) and not is_yes(g)]
    return min([guesses[0], *fair], key=_strange_words)  # The earliest wins a draw.
