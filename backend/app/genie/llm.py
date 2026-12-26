"""The language model's two jobs: read a message into a Request, and pick the best of a few safe dishes.

It never calls a tool and never sees a confirmation id. Its output is checked against a schema, and code
decides what happens next. Groq and Gemini both speak the OpenAI chat format, so one client covers both.
"""

import json
import logging
import re
import time
from dataclasses import dataclass, field

import httpx
from pydantic import ValidationError

from app.config import settings
from app.extra_menu import extra_menu
from app.genie.understand import Request, menu_words
from app.guardrails import ALLERGENS

log = logging.getLogger("genie.llm")


@dataclass(frozen=True)
class Model:
    provider: str
    name: str
    url: str
    key: str
    # Paid list price in dollars per million tokens, used to report cost. Free-tier calls cost nothing.
    price_in: float
    price_out: float


_PRICES = {  # From the providers' price pages, December 2026.
    "openai/gpt-oss-120b": (0.33, 0.71), "openai/gpt-oss-20b": (0.17, 0.36), "gemini-helium": (1.50, 7.50),
}


def models() -> list[Model]:
    """Every configured model, in the order they are tried."""
    if settings.genie_brain == "rules":
        return []
    found = []
    for provider, key, names, url in (
        ("groq", settings.groq_api_key, settings.groq_models, "https://api.groq.com/openai/v1"),
        ("gemini", settings.gemini_api_key, settings.gemini_models,
         "https://generativelanguage.googleapis.com/v1beta/openai"),
    ):
        if key:
            found += [Model(provider, n.strip(), url, key, *_PRICES.get(n.strip(), (0, 0))) for n in names]
    return found


@dataclass
class Usage:
    """What the model calls of one turn used."""

    model: str = ""
    calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    dollars: float = 0.0
    failures: list[str] = field(default_factory=list)


_resting: dict[str, float] = {}  # A model that hit its rate limit, and when to try it again.
_client: httpx.AsyncClient | None = None


def _http() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(timeout=settings.llm_timeout_seconds)
    return _client


async def _ask(system: str, user: str, name: str, schema: dict, usage: Usage) -> dict | None:
    """One JSON answer from the first model that gives one, or None if they all fail."""
    for model in models():
        if _resting.get(model.name, 0) > time.time():
            continue
        body = {
            "model": model.name,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": schema}},
            "reasoning_effort": "low",
            "max_completion_tokens": 1500,
        }
        try:
            response = await _http().post(
                f"{model.url}/chat/completions", json=body, headers={"Authorization": f"Bearer {model.key}"}
            )
            if response.status_code == 429:
                try:
                    wait = float(response.headers.get("retry-after", 30))
                except ValueError:
                    wait = 30.0
                _resting[model.name] = time.time() + min(wait, 3600)
            response.raise_for_status()
            data = response.json()
            used = data.get("usage") or {}
            tokens_in, tokens_out = used.get("prompt_tokens", 0), used.get("completion_tokens", 0)
            usage.model, usage.calls = model.name, usage.calls + 1
            usage.tokens_in += tokens_in
            usage.tokens_out += tokens_out
            usage.dollars += (tokens_in * model.price_in + tokens_out * model.price_out) / 1e6
            answer = json.loads(data["choices"][0]["message"]["content"])
            if isinstance(answer, dict):
                return answer
            raise ValueError("the answer is not an object")
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError) as error:
            status = getattr(getattr(error, "response", None), "status_code", None)
            usage.failures.append(f"{model.name}: {status or type(error).__name__}")
            log.warning("model %s failed: %s", model.name, status or type(error).__name__)
    return None


# ---------- job 1: read the message ----------


def _nullable(kind: str, **more) -> dict:
    return {"type": [kind, "null"], **more}


def _choice(*values: str) -> dict:
    return {"type": ["string", "null"], "enum": [*values, None]}


_READ_FIELDS = {
    "action": {"type": "string", "enum": ["find", "quantity", "swap", "remove", "menu", "more", "chat"]},
    "items": {
        "type": "array",
        "items": {
            "type": "object", "additionalProperties": False, "required": ["query", "quantity"],
            "properties": {"query": {"type": "string"}, "quantity": {"type": "integer"}},
        },
    },
    "restaurant": {"type": "string"},
    "target": {"type": "string"},
    "quantity": _nullable("integer"),
    "relative": {"type": "boolean"},
    "max_total": _nullable("integer"),
    "max_eta": _nullable("integer"),
    "min_spice": _nullable("integer"),
    "max_spice": _nullable("integer"),
    "min_rating": _nullable("number"),
    "change": _choice("less_spicy", "more_spicy", "cheaper", "faster"),
    "prefer": _choice("light", "nonveg", "cheap", "fast", "top_rated"),
    "avoid": {"type": "array", "items": {"type": "string"}},
    "veg_only": {"type": "boolean"},
    "jain_only": {"type": "boolean"},
    "instead": {"type": "boolean"},
    "surprise": {"type": "boolean"},
    "browse": {"type": "boolean"},
}
_READ_SCHEMA = {
    "type": "object", "additionalProperties": False, "properties": _READ_FIELDS, "required": list(_READ_FIELDS),
}
_READ_SYSTEM = """You read one message sent to Genie, a food-ordering assistant in India, and fill in a form.
You do not answer the user. Fill in only what the message says. Never guess a dish the user did not name.

action:
- find: wants food. Also use it when the message is vague, and then leave items empty.
- quantity: changes how many of something, "make it two". quantity holds the number. relative is true for "one more".
- swap: replaces a dish in the cart. target is the dish to remove, items the new one if named.
- remove: takes a dish out. target is the dish.
- menu: wants to see what one restaurant sells.
- more: wants other options than the ones shown.
- chat: not about food or an order.
items: each named dish or cuisine, in plain English with normal spelling, without words for diet, taste or price.
  "chicken biryani for two" is quantity 2. A cuisine is one of CUISINES.
  Something healthy is Healthy. Something sweet is Desserts. A drink with no name is Beverages.
max_total: rupee limit for the whole order. max_eta: minutes.
min_spice, max_spice: from 0 to 5. Spicy is min 3, very spicy min 4, not too spicy max 2, mild max 1.
change: only when compared with what is already in the cart, such as "something less spicy".
avoid: ingredients the user can't or won't eat.
browse: true for a question or "show me", when nothing should be added yet.
surprise: true if the user lets Genie choose. instead: true if it should replace the cart."""
_CUISINES = ", ".join(sorted({r["cuisine"] for r in extra_menu()[0]}))


async def read(message: str, cart: list[str], offered: list[str], usage: Usage) -> Request | None:
    context = json.dumps({"in_cart": cart, "options_just_shown": offered, "message": message}, ensure_ascii=False)
    answer = await _ask(_READ_SYSTEM.replace("CUISINES", _CUISINES), context, "request", _READ_SCHEMA, usage)
    if answer is None:
        return None
    try:
        request = Request.model_validate({k: v for k, v in answer.items() if v is not None})
    except ValidationError as error:
        usage.failures.append(f"{usage.model}: invalid request")
        log.warning("model gave an invalid request: %s", error.error_count())
        return None
    for item in request.items:
        item.quantity = max(1, item.quantity)
        item.query = menu_words(item.query)  # The model may say "coke" where the menu says "Cola".
    return request


# ---------- job 2: pick a dish ----------

_PICK_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["dish_id", "why"],
    "properties": {"dish_id": {"type": "string"}, "why": {"type": "string"}},
}
# Only code may speak about allergens, diet or health. A model once called a dish "likely soy-free".
_CLAIMS = re.compile(rf"\b(?:allerg|diet|safe|health|contain|vegan|veg|jain|suit)|\bfree\b|{'|'.join(ALLERGENS)}", re.I)
_PICK_SYSTEM = """Pick the one dish that best fits what the user asked for. Every dish listed is already safe for
the user and within their limits. Judge fit first, then rating, then time. Give its id, and say why in at most
12 plain words, using only facts from the list. Do not mention health benefits, safety or ordering."""


async def pick(message: str, dishes: list[dict], usage: Usage) -> tuple[str, str] | None:
    """The chosen dish id and a short reason. None if the model fails or names a dish that wasn't offered."""
    context = json.dumps({"message": message, "dishes": dishes}, ensure_ascii=False)
    answer = await _ask(_PICK_SYSTEM, context, "choice", _PICK_SCHEMA, usage)
    if not answer or answer.get("dish_id") not in {d["id"] for d in dishes}:
        return None
    why = str(answer.get("why", "")).strip()[:140]
    return answer["dish_id"], "" if _CLAIMS.search(why) else why
