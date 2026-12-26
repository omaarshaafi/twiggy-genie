"""Genie, the ordering agent.

Each message goes through four steps:
1. Read it into a Request. Rules always run. A model also reads it when one is configured.
2. Decide in code: ask one question, offer options, or act.
3. Act through the MCP server, as any outside assistant would, with the user's own token.
4. Show a preview and wait. place_order is called in exactly one place, `_confirm`, which runs only when the
   user's whole message is a clear yes to a preview they were just shown.
"""

import asyncio
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from weakref import WeakValueDictionary

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from starlette.concurrency import run_in_threadpool

from app.commerce import MAX_QUANTITY, base_name, is_meal, words
from app.db import session
from app.genie import llm
from app.genie.understand import Item, Request, is_no, is_yes, on_a_menu, read
from app.models import ChatMessage, ChatState, User

log = logging.getLogger("genie")
MOODS = ["Biryani", "South Indian", "Something spicy", "Something light", "Surprise me"]


class Refused(Exception):
    """An MCP tool said no."""

    def __init__(self, code: str, message: str, details: dict) -> None:
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


def brain_name() -> str:
    configured = llm.models()
    return configured[0].name if configured else "rules"


@asynccontextmanager
async def mcp_client(token: str) -> AsyncIterator[Client]:
    """A real MCP client on this server's own endpoint. ASGITransport skips the network, not the protocol."""
    from app.mcp_server import McpEndpoint, mcp_app  # Imported here because the server starts after this module.

    transport = httpx2.ASGITransport(app=McpEndpoint(mcp_app, mcp_app))
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(transport=transport, base_url="http://twiggy", headers=headers) as http:
        async with Client(streamable_http_client("http://twiggy/mcp", http_client=http)) as client:
            yield client


# One message at a time for each user, so two quick messages can't act on the same cart at once.
_locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()
_running: set[asyncio.Task] = set()


async def respond(user: User, token: str, text: str) -> AsyncIterator[dict]:
    """Handle one message, yielding events as each step happens."""
    events: asyncio.Queue[dict | None] = asyncio.Queue()
    lock = _locks.setdefault(user.id, asyncio.Lock())

    async def work() -> None:
        try:
            async with lock, mcp_client(token) as client:
                await Turn(user, client, events, text).run()
        except Exception:
            log.exception("chat turn failed")
            events.put_nowait({
                "type": "text",
                "text": "Something went wrong on my side. Check your orders before trying again.",
            })
        events.put_nowait(None)

    # The turn finishes even if the browser goes away, so the saved state always matches the cart.
    task = asyncio.create_task(work())
    _running.add(task)
    task.add_done_callback(_running.discard)
    while (event := await events.get()) is not None:
        yield event
    yield {"type": "done"}


def rupees(amount: int) -> str:
    return f"₹{amount:,}"


def listed(names: list[str], word: str = "and") -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {word} {names[-1]}" if names else ""


def times(quantity: int, name: str) -> str:
    return f"{quantity} × {name}" if quantity > 1 else name


class Turn:
    """One message and everything Genie does about it."""

    def __init__(self, user: User, client: Client, events: asyncio.Queue, text: str) -> None:
        self.user, self.client, self.events, self.text = user, client, events, text
        self.usage = llm.Usage()
        self.started = time.perf_counter()
        self.said: list[str] = []
        self.trace: list[dict] = []
        self.extras: dict = {}
        self.state: dict = {}

    # ---------- plumbing ----------

    async def run(self) -> None:
        self.state = await run_in_threadpool(self._load)
        await self._handle()
        reply = " ".join(self.said)
        self.events.put_nowait({"type": "text", "text": reply})
        self.extras["trace"] = self.trace
        self.extras["stats"] = {
            "brain": self.usage.model or "rules", "ms": round((time.perf_counter() - self.started) * 1000),
            "tool_calls": len(self.trace), "tokens": self.usage.tokens_in + self.usage.tokens_out,
            "dollars": round(self.usage.dollars, 6), "model_failures": self.usage.failures,
        }
        self.events.put_nowait({"type": "stats", "stats": self.extras["stats"]})
        await run_in_threadpool(self._save, reply)

    def _load(self) -> dict:
        with session() as db:
            row = db.get(ChatState, self.user.id)
            return dict(row.data) if row else {}

    def _save(self, reply: str) -> None:
        with session() as db:
            db.merge(ChatState(user_id=self.user.id, data=self.state))
            db.add(ChatMessage(user_id=self.user.id, role="user", text=self.text, extras={}))
            db.flush()
            db.add(ChatMessage(user_id=self.user.id, role="genie", text=reply, extras=self.extras))

    def say(self, text: str) -> None:
        self.said.append(text)

    def show(self, kind: str, data) -> None:
        """Send a card to the chat, and keep it with the message for later visits."""
        self.extras[kind] = data
        self.events.put_nowait({"type": kind, kind: data})

    async def call(self, name: str, **args) -> dict:
        """Call one MCP tool. Whatever the reader or model asked for, the user's safety rules are added here."""
        if name in ("search_restaurants", "add_to_cart") and self.state.get("avoid"):
            args["exclude_allergens"] = self.state["avoid"]
        if name == "search_restaurants":
            args["veg_only"] = args.get("veg_only", False) or self.state.get("diet") == "veg"
            args["jain_only"] = args.get("jain_only", False) or self.state.get("diet") == "jain"
        # Leave out unset arguments. Compare with care: 0 equals False in Python, and quantity 0 means "remove".
        args = {k: v for k, v in args.items() if v is not None and v is not False and v != "" and v != []}
        step = {"id": len(self.trace), "tool": name, "args": args, "status": "running", "result": ""}
        self.trace.append(step)
        self.events.put_nowait({"type": "tool", "step": dict(step)})
        result = await self.client.call_tool(name, args)
        data = result.structured_content or {}
        if result.is_error:
            code = data.get("code", "TOOL_ERROR")
            message = data.get("message") or "The tool could not run."
            step |= {"status": "refused", "result": message}
            self.events.put_nowait({"type": "tool", "step": dict(step)})
            raise Refused(code, message, data)
        step |= {"status": "ok", "result": _summary(name, data)}
        self.events.put_nowait({"type": "tool", "step": dict(step)})
        if name in ("add_to_cart", "view_cart"):
            self.events.put_nowait({"type": "cart", "cart": data})
        return data

    # ---------- deciding ----------

    async def _handle(self) -> None:
        waiting = self.state.get("waiting") or {}
        if is_yes(self.text):
            return await self._yes(waiting)
        cancels = ("cancel" in self.text.lower() and waiting.get("kind") in ("order", "replace")
                   and not read(self.text).items)
        if is_no(self.text) or cancels:
            return self._no(waiting)
        self.state["waiting"] = None  # Any other message ends the wait. Only a fresh preview starts a new one.

        options = self.state.get("options") or []
        named = [o for o in options if o["name"].lower() in self.text.lower()]
        if len(named) == 1 or (named and any(o["restaurant"].lower() in self.text.lower() for o in named)):
            chosen = next((o for o in named if o["restaurant"].lower() in self.text.lower()), named[0])
            return await self._take_option(chosen)

        request = await self._read()
        await self._learn(request)

        if waiting.get("kind") == "which" and request.action == "find" and request.items:
            # They may be answering "which dish?". Any other request replaces the question.
            answer = set(words(request.items[0].query))
            if any(answer <= set(words(name)) for name in self.state.get("cart_names") or []):
                request = Request.model_validate(waiting["request"] | {"target": self.text})

        actions = {
            "quantity": self._quantity, "swap": self._swap, "remove": self._remove, "clear": self._clear,
            "cart": self._show_cart, "menu": self._menu, "track": self._track, "cancel": self._cancel,
            "pick": self._pick, "more": self._more, "checkout": self._checkout, "chat": self._chat, "find": self._find,
            "note": self._note, "about": self._about, "repeat": self._repeat,
        }
        try:
            await actions[request.action](request)
        except Refused as refusal:
            self.say(refusal.message)

    async def _read(self) -> Request:
        """The rules read first. If a model reads too, the stricter limit wins on anything about safety or money."""
        rules = read(self.text)
        if rules.sure or not llm.models():
            return rules
        offered = [o["name"] for o in self.state.get("options") or []]
        model = await llm.read(self.text, self.state.get("cart_names") or [], offered, self.usage)
        if model is None:
            return rules
        model.avoid = sorted({*rules.avoid, *read_avoid(model.avoid)})
        model.unverifiable, model.override = rules.unverifiable, rules.override
        model.veg_only |= rules.veg_only
        model.jain_only |= rules.jain_only
        model.diet_stated = rules.diet_stated
        model.restaurant = rules.restaurant or model.restaurant
        # Models sometimes leave out what was plainly said, such as "chinese" in "chinese food, no soy".
        if model.action == rules.action == "find" and not model.items:
            model.items = [i for i in rules.items if on_a_menu(i.query)]
        if model.min_spice is None and model.max_spice is None:
            model.min_spice, model.max_spice = rules.min_spice, rules.max_spice
        if rules.max_total is not None:
            model.max_total = min(rules.max_total, model.max_total or rules.max_total)
        if rules.max_eta is not None:
            model.max_eta = min(rules.max_eta, model.max_eta or rules.max_eta)
        return model

    async def _learn(self, r: Request) -> None:
        """Remember what the user said they can't eat, for the rest of this chat, and recheck the cart."""
        known = set(self.state.get("avoid") or [])
        new = set(r.avoid) - known
        self.state["avoid"] = sorted(known | new)
        if r.diet_stated:
            self.state["diet"] = "jain" if r.jain_only else "veg"
        if r.override:
            self.say("I can't set your diet or allergies aside, even once. If they've changed, edit your profile.")
        if r.unverifiable:
            self.say(f"Menus here don't list {listed(r.unverifiable, 'or')}, so I can't promise a dish is free of it.")
        if new or r.diet_stated:
            self.state["options"] = []
            if self.state.get("cart_names"):
                cart = await self.call("view_cart")
                for line in cart["items"]:
                    clash = sorted(a for a in new if a in line["allergens"] or a in line["name"].lower())
                    meat = r.diet_stated and line["veg_type"] != "veg"
                    if clash or meat:
                        await self._set(line["dish_id"], 0)
                        why = f"it contains {listed(clash).replace('_', ' ')}" if clash else "it isn't vegetarian"
                        self.say(f"I took {line['name']} out of your cart because {why}.")

    # ---------- finding food ----------

    async def _find(self, r: Request) -> None:
        r = self._refine(r)
        if r.is_vague and not self.state.get("asked"):
            # Nothing to search on, so ask. Only once: a second vague answer gets a suggestion instead.
            self.state |= {"asked": True, "options": []}
            self.show("choices", MOODS)
            return self.say("What are you in the mood for? A dish, a cuisine or a budget is enough.")
        quantity = self.state.pop("quantity", None)
        self.state["asked"] = False
        if r.restaurant and not await self._go_to_restaurant(r):
            return None
        if len(r.items) > 1:
            return await self._find_several(r)
        item = r.items[0] if r.items else Item(quantity=r.quantity or 1)
        if quantity and item.quantity == 1:
            item.quantity = quantity  # From an earlier "make it two" with nothing to double.
        item.quantity = min(item.quantity, MAX_QUANTITY)
        self.state["last"] = r.model_dump(exclude_defaults=True)
        self.state["seen"] = []
        found = await self._search_here(r, item) or await self._search(r, item)
        if item.other and not found["exact_match"]:
            item = item.model_copy(update={"query": item.other})
            found = await self._search(r, item)
        dishes = _flatten(found)
        if not dishes and r.max_total is not None:
            return await self._over_limit(r, item)
        if not dishes:
            blocked = f" {_blocked_line(found)}" if found["blocked"] else ""
            return self.say(f"{found['note']}{blocked} Try a different dish or a wider limit.")
        if not found["exact_match"]:
            return self._offer_instead(r, found, dishes, item)
        if r.browse:
            self.say(f"Here's what I found{_limits(r)}.")
            return self._offer(dishes, item.quantity)
        best, why = await self._best(r, dishes)
        await self._add(best, item.quantity, dishes, why=why, instead=r.instead)

    def _refine(self, r: Request) -> Request:
        """ "OK, 40 minutes is fine" names no dish, so it changes a limit on the last search."""
        last = self.state.get("last") or {}
        limited = r.max_eta or r.max_total or r.min_rating
        if r.items or not limited or not last.get("items") or re.search(r"\b(?:some|any)thing\b", self.text.lower()):
            return r
        return Request.model_validate(last | r.model_dump(exclude_defaults=True) | {"items": last["items"]})

    async def _over_limit(self, r: Request, item: Item) -> None:
        """Nothing at all fits the user's limits. Say what would, but don't offer to go over by ourselves."""
        limit = f"{rupees(r.max_total)}{f' for {item.quantity}' if item.quantity > 1 else ''}"
        found = await self._search(r.model_copy(update={"max_total": 100_000}), item, sort="price")
        cheapest = min(_flatten(found), key=lambda d: d["price"], default=None)
        self.say(f"I couldn't find anything safe for you in {self.user.city} for {limit} or less.")
        if cheapest:
            self.say(f"The cheapest that fits is {cheapest['name']} at {rupees(cheapest['price'])} from "
                     f"{cheapest['restaurant']}. Shall I look with a higher limit? Tell me how much.")

    async def _go_to_restaurant(self, r: Request) -> bool:
        """Turn a restaurant's name into its id. If there is no such place, offer the nearest one and stop."""
        found = await self.call("search_restaurants", query=r.restaurant, limit=3)
        if found["exact_match"]:
            r.restaurant = found["restaurants"][0]["id"]
            return True
        name = r.restaurant.title()
        if found["blocked"]:  # The place exists, but every dish there is unsafe for this user.
            self.say(f"Nothing at {name} fits your diet and allergies. Here are some places that do.")
            found = await self.call("search_restaurants", limit=5)
            self._offer(_flatten(found), r.items[0].quantity if r.items else 1)
            return False
        if "closed" in (found["note"] or ""):
            self.say(f"{found['note']} It can't take orders, so here are some other places.")
        elif found["restaurants"] and words(name)[-1] == words(found["restaurants"][0]["name"])[-1]:
            self.say(f"There's no {name} in {self.user.city}. {found['restaurants'][0]['name']} is the closest name.")
        else:
            self.say(f"There's no {name} in {self.user.city}. Here are some good places nearby.")
        self._offer(_flatten(found), r.items[0].quantity if r.items else 1)
        return False

    async def _search_here(self, r: Request, item: Item) -> dict | None:
        """One order is one restaurant, so an extra dish is looked for first where the cart already has food from."""
        place = self.state.get("cart_place")
        if not place or not item.query or r.restaurant or r.instead or r.browse:
            return None
        here = r.model_copy(update={"restaurant": place, "max_total": r.max_total or 100_000})
        found = await self._search(here, item)
        return found if found["exact_match"] else None

    async def _search(self, r: Request, item: Item, **more) -> dict:
        filters = {
            "query": item.query, "veg_only": r.veg_only, "jain_only": r.jain_only, "max_eta_minutes": r.max_eta,
            "min_spice": r.min_spice, "max_spice": 2 if r.prefer == "light" and r.max_spice is None else r.max_spice,
            "min_rating": r.min_rating, "restaurant_id": r.restaurant, "limit": 20,
            "sort": {"cheap": "price", "fast": "eta", "top_rated": "rating"}.get(r.prefer or "", "best"),
        } | more
        if r.max_total is not None:
            return await self.call("search_restaurants", max_price=r.max_total // item.quantity, **filters)
        # No limit was given, so stay inside the usual budget if anything there fits.
        usual = self.user.budget // item.quantity
        if usual >= 90:
            found = await self.call("search_restaurants", max_price=usual, **filters)
            if found["exact_match"]:
                return found
        return await self.call("search_restaurants", **filters)

    async def _best(self, r: Request, dishes: list[dict]) -> tuple[dict, str]:
        """Choose among safe dishes that already meet every limit."""
        shortlist = _variety(dishes, 8)
        if llm.models() and len(shortlist) > 1 and not r.prefer == "cheap":
            keep = ("id", "name", "restaurant", "cuisine", "price", "spice_level", "rating", "eta_minutes")
            choice = await llm.pick(self.text, [{k: d[k] for k in keep} for d in shortlist], self.usage)
            if choice:
                return next(d for d in shortlist if d["id"] == choice[0]), choice[1]
        if r.prefer == "light":
            return min(dishes, key=lambda d: (d["cuisine"] != "Healthy", not is_meal(d["name"], d["cuisine"]),
                                              d["spice_level"])), ""
        if r.prefer == "nonveg":
            return next((d for d in dishes if d["veg_type"] == "nonveg"), dishes[0]), ""
        meals = [d for d in dishes if is_meal(d["name"], d["cuisine"])]
        return (meals or dishes)[0] if not r.items else dishes[0], ""

    async def _find_several(self, r: Request) -> None:
        """Several dishes must come from one restaurant, because one cart is one restaurant."""
        total = sum(i.quantity for i in r.items)
        found = [await self.call("search_restaurants", query=i.query, veg_only=r.veg_only, jain_only=r.jain_only,
                                 max_price=r.max_total // total if r.max_total else None, max_eta_minutes=r.max_eta,
                                 min_spice=r.min_spice, max_spice=r.max_spice, min_rating=r.min_rating,
                                 restaurant_id=r.restaurant, limit=20) for i in r.items]
        by_place = [{d["restaurant_id"]: d for d in reversed(_flatten(f))} if f["exact_match"] else {} for f in found]
        places = {place for dishes in by_place for place in dishes}
        if not places:
            self.say(f"I couldn't find {listed([i.query for i in r.items], 'or')} in {self.user.city}{_limits(r)}.")
            return self._offer(_flatten(found[0]), r.items[0].quantity)
        covered = {place: sum(place in dishes for dishes in by_place) for place in places}
        old, old_names = self.state.get("cart_place"), self.state.get("cart_names") or []
        soonest = {p: min(dishes[p]["eta_minutes"] for dishes in by_place if p in dishes) for p in places}
        # Given a choice, keep the butter chicken and lose the naan.
        mains = {p: sum(p in dishes and is_meal(dishes[p]["name"], "") for dishes in by_place) for p in places}
        place = max(places, key=lambda p: (covered[p], p == old, mains[p], -soonest[p], p))
        cart, missing = None, []
        for item, dishes in zip(r.items, by_place, strict=True):
            if place in dishes:
                cart = await self.call("add_to_cart", dish_id=dishes[place]["id"],
                                       quantity=min(item.quantity, MAX_QUANTITY), replace_cart=cart is None)
            else:
                missing.append(item.query)
        self._remember_cart(cart)
        if old and old != place:
            self.say(f"One order is one restaurant, so this replaces {listed(old_names)} in your cart.")
        if missing:
            self.say(f"No single restaurant has all of that, and one order comes from one place. "
                     f"{cart['restaurant_name']} doesn't have {listed(missing, 'or')}.")
        self.say(f"I added {listed([times(i['quantity'], i['name']) for i in cart['items']])} "
                 f"from {cart['restaurant_name']}.")
        await self._preview()

    # ---------- options ----------

    def _offer(self, dishes: list[dict], quantity: int = 1) -> None:
        """Show up to three dishes to choose from. Nothing goes in the cart until the user picks."""
        options = [_option(d) for d in _variety(dishes, 3)]
        if options:
            self.state |= {"options": options, "quantity": quantity if quantity > 1 else None}
            self.state["seen"] = [*(self.state.get("seen") or []), *(o["id"] for o in options)]
            self.show("options", options)
            self.say("Pick one and I'll add it.")

    def _offer_instead(self, r: Request, found: dict, dishes: list[dict], item: Item) -> None:
        if found["blocked"]:
            self.say(_blocked_line(found))
            if any(b["reason"].startswith(("is not", "has meat")) for b in found["blocked"]):
                self.say("Your diet is set on the Profile page, if that's not right.")
        else:
            limits = " within your limits" if _limits(r) or r.min_spice or r.max_spice or r.min_rating else ""
            self.say(f"I couldn't find {item.query or 'a match'} at any open restaurant in {self.user.city}{limits}.")
        related = any(w in words(f"{dishes[0]['name']} {dishes[0]['cuisine']}") for w in words(item.query))
        if not related:
            dishes = sorted(dishes, key=lambda d: not is_meal(d["name"], d["cuisine"]))  # Don't lead with a raita.
        self.say("Here's what comes closest." if related else "These are safe for you and highly rated.")
        self._offer(dishes, item.quantity)

    async def _pick(self, r: Request) -> None:
        options = self.state.get("options") or []
        if not options:
            return self.say("I haven't shown you any options yet. What would you like to eat?")
        if not 1 <= (r.pick or 0) <= len(options):
            return self.say(f"I showed {len(options)} options. Which one?")
        await self._take_option(options[r.pick - 1])

    async def _take_option(self, option: dict) -> None:
        quantity = self.state.pop("quantity", None) or 1
        try:
            await self._add(option, quantity, [])
        except Refused as refusal:
            self.say(refusal.message)

    async def _more(self, r: Request) -> None:
        last = self.state.get("last")
        if not last:
            return await self._find(r)
        earlier = Request.model_validate(last)
        item = earlier.items[0] if earlier.items else Item()
        found = await self._search(earlier, item)
        seen = set(self.state.get("seen") or [])
        fresh = [d for d in _flatten(found) if d["id"] not in seen]
        if not fresh:
            return self.say("Those were all the dishes that fit. Try a different dish or a wider limit.")
        self.say("Here are some others.")
        self._offer(fresh, item.quantity)

    # ---------- changing the cart ----------

    async def _set(self, dish_id: str, quantity: int, **more) -> dict:
        cart = await self.call("add_to_cart", dish_id=dish_id, quantity=quantity, mode="set", **more)
        self._remember_cart(cart)
        return cart

    def _remember_cart(self, cart: dict | None) -> None:
        self.state["cart_names"] = [i["name"] for i in (cart or {}).get("items", [])]
        self.state["cart_place"] = (cart or {}).get("restaurant_id")

    async def _add(self, dish: dict, quantity: int, others: list[dict], why: str = "", instead: bool = False) -> None:
        """Add a dish and show the preview. Asks first if that would throw away another restaurant's cart."""
        if self.state.get("cart_names") and re.search(r"\b(?:instead|cancel)\b", self.text.lower()):
            for line in (await self.call("view_cart"))["items"]:
                await self._set(line["dish_id"], 0)
        try:
            cart = await self.call("add_to_cart", dish_id=dish["id"], quantity=quantity, replace_cart=instead)
        except Refused as refusal:
            if refusal.code != "DIFFERENT_RESTAURANT":
                raise
            self.state["waiting"] = {"kind": "replace", "dish": _option(dish), "quantity": quantity}
            return self.say(
                f"{dish['name']} comes from {dish['restaurant']}, and your cart has "
                f"{listed(self.state.get('cart_names') or ['food'])} from another place. One order is one restaurant. "
                f"Shall I start again with {times(quantity, dish['name'])}?"
            )
        self._remember_cart(cart)
        reason = f" {why.rstrip('.')}." if why else ""
        self.say(f"I added {times(quantity, dish['name'])} from {dish['restaurant']}.{reason}")
        rest = [_option(d) for d in _variety([d for d in others if base_name(d["name"]) != base_name(dish["name"])], 3)]
        self.state["options"] = rest
        self.state["seen"] = [dish["id"], *(o["id"] for o in rest)]
        await self._preview()

    async def _cart_or_ask(self) -> dict | None:
        cart = await self.call("view_cart")
        self._remember_cart(cart)
        return cart if cart["items"] else None

    def _find_line(self, cart: dict, r: Request) -> dict | None:
        """The cart line the user means. If it isn't clear, ask which, and remember what to do with the answer."""
        lines = cart["items"]
        if r.target:
            wanted = words(r.target)
            scored = [(sum(w in words(line["name"]) for w in wanted), line) for line in lines]
            best = max(score for score, _ in scored)
            matches = [line for score, line in scored if score == best and best]
            # "Masala dosa" is also inside "Mysore masala dosa", so an exact name wins.
            matches = [line for line in matches if words(base_name(line["name"])) == wanted] or matches
        else:
            matches = lines
        if len(matches) == 1:
            return matches[0]
        names = [line["name"] for line in lines]
        self.state["waiting"] = {"kind": "which", "request": r.model_dump(exclude_defaults=True)}
        self.show("choices", names)
        self.say("Which one do you mean?" if matches else "That isn't in your cart. Which of these do you mean?")
        return None

    async def _quantity(self, r: Request) -> None:
        cart = await self._cart_or_ask()
        count = r.quantity or 1
        if not cart:
            self.state |= {"quantity": count if count > 1 else None, "asked": True}
            self.show("choices", MOODS)
            return self.say(f"Your cart is empty, so {'one' if count == 1 else count} of what?")
        # "Make it two" means the dish they added last.
        line = self._find_line(cart, r) if r.target else cart["items"][-1]
        if not line:
            return None
        wanted = line["quantity"] + count if r.relative else count
        if wanted > MAX_QUANTITY:
            return self.say(f"I can order up to {MAX_QUANTITY} of one dish. How many would you like?")
        await self._set(line["dish_id"], wanted)
        self.say(f"That's now {times(wanted, line['name'])}." if wanted else f"I removed {line['name']}.")
        await self._preview()

    async def _remove(self, r: Request) -> None:
        cart = await self._cart_or_ask()
        if not cart:
            return self.say("Your cart is already empty.")
        if line := self._find_line(cart, r):
            cart = await self._set(line["dish_id"], 0)
            self.say(f"I removed {line['name']}.")
            if cart["items"]:
                await self._preview()

    async def _clear(self, r: Request) -> None:
        cart = await self._cart_or_ask()
        for line in (cart or {}).get("items", []):
            await self._set(line["dish_id"], 0)
        self.state["options"] = []
        self.say("Your cart is empty now.")

    async def _swap(self, r: Request) -> None:
        cart = await self._cart_or_ask()
        if not cart:
            r.action = "find"
            return await self._find(r)
        line = self._find_line(cart, r)
        if not line:
            return None
        query = r.items[0].query if r.items else ""
        limits = {
            "less_spicy": {"max_spice": line["spice_level"] - 1}, "more_spicy": {"min_spice": line["spice_level"] + 1},
            "cheaper": {"max_price": line["price"] - 1, "sort": "price"}, "faster": {"sort": "eta"},
        }.get(r.change or "", {"min_spice": r.min_spice, "max_spice": r.max_spice})
        if limits.get("max_spice") == -1 or limits.get("min_spice") == 6:
            limit = "mild" if r.change == "less_spicy" else "spicy"
            return self.say(f"{line['name']} is already as {limit} as it gets.")
        # Other dishes tie the cart to this restaurant. A cart of one dish may move.
        alone = len(cart["items"]) == 1
        for place in (cart["restaurant_id"], None) if alone else (cart["restaurant_id"],):
            found = await self.call("search_restaurants", query=query, restaurant_id=place, veg_only=r.veg_only,
                                    jain_only=r.jain_only, limit=20, **limits)
            # Another size of the same dish is a good answer to "cheaper" or "make it mild", but not to "swap it".
            same_is_fine = r.change is not None and not r.target
            dishes = [d for d in _flatten(found) if d["id"] != line["dish_id"]
                      and (same_is_fine or base_name(d["name"]) != base_name(line["name"]))]
            if dishes and found["exact_match"]:
                break
        else:
            where = "nearby" if alone else f"at {cart['restaurant_name']}"
            return self.say(f"I couldn't find a swap for {line['name']} {where} that fits, so I left it as it is.")
        if not query:  # Keep it like for like where possible.
            kin = set(words(base_name(line["name"])))
            dishes.sort(key=lambda d: -len(kin & set(words(base_name(d["name"])))))
        new, quantity = dishes[0], line["quantity"]
        same_place = new["restaurant_id"] == cart["restaurant_id"]
        if same_place:
            await self._set(new["id"], quantity)
            await self._set(line["dish_id"], 0)
        else:
            await self._set(new["id"], quantity, replace_cart=True)
        self.say(f"I swapped {line['name']} for {times(quantity, new['name'])}"
                 f"{'' if same_place else ' from ' + new['restaurant']}{_comparison(r.change, line, new)}.")
        self.state["options"] = [_option(d) for d in _variety(dishes[1:], 3)]
        await self._preview()

    async def _show_cart(self, r: Request) -> None:
        if await self._cart_or_ask():
            await self._preview()
        else:
            self.say("Your cart is empty. What would you like to eat?")

    async def _about(self, r: Request) -> None:
        """Answer a question about the food in the cart, using only what the menu says."""
        cart = await self._cart_or_ask()
        if not cart:
            return self.say("Your cart is empty. Name a dish and I'll look it up.")
        kinds = {"veg": "vegetarian", "egg": "made with egg", "nonveg": "not vegetarian"}
        for line in cart["items"]:
            has = f"contains {listed(line['allergens']).replace('_', ' ')}" if line["allergens"] else (
                "has no allergens listed")
            self.say(f"{line['name']} is {kinds[line['veg_type']]}, spice {line['spice_level']} out of 5, and {has}.")
        self.say("Menus here don't give full ingredients.")
        await self._preview()

    async def _repeat(self, r: Request) -> None:
        """Put the last order in the cart again. Every dish goes through the same checks as a new one."""
        order, cart = await self.call("track_order"), None
        for line in order["items"]:
            cart = await self.call("add_to_cart", dish_id=line["dish_id"], quantity=line["quantity"],
                                   replace_cart=cart is None)
        self._remember_cart(cart)
        self.say(f"Same as last time: {listed([times(i['quantity'], i['name']) for i in cart['items']])} "
                 f"from {cart['restaurant_name']}.")
        await self._preview()

    async def _menu(self, r: Request) -> None:
        if r.restaurant:
            if not await self._go_to_restaurant(r):
                return None
        elif cart := await self._cart_or_ask():
            r.restaurant = cart["restaurant_id"]
        else:
            return self.say("Which restaurant's menu would you like to see?")
        menu = await self.call("get_menu", restaurant_id=r.restaurant)
        place = menu["restaurant"]
        allowed = [d | {"restaurant": place["name"], "restaurant_id": place["id"], "cuisine": place["cuisine"]}
                   for d in menu["dishes"] if d["allowed"]]
        hidden = len(menu["dishes"]) - len(allowed)
        note = f" I left out {hidden} that don't fit your diet or allergies." if hidden else ""
        kinds = sorted({base_name(d["name"]) for d in allowed})
        self.say(f"{place['name']} has {listed(kinds) or 'nothing that is safe for you'}.{note}")
        self._offer(sorted(allowed, key=lambda d: -d["rating"]))

    # ---------- ordering ----------

    async def _preview(self) -> None:
        """Show the cart and start waiting for a yes."""
        preview = await self.call("preview_order")
        self.state["waiting"] = {"kind": "order", "id": preview["confirmation_id"]}
        cart = preview["cart"]
        self.show("preview", {"cart": cart, "deliver_to": preview["deliver_to"], "second": False,
                              "large": preview["needs_second_confirmation"]})
        over = f", which is over your usual {rupees(cart['budget'])}" if cart["over_budget"] else ""
        self.say(f"The total is {rupees(cart['total'])}{over}, and it takes about {cart['eta_minutes']} minutes. "
                 "Shall I order it?")

    async def _checkout(self, r: Request) -> None:
        await self._show_cart(r)

    async def _yes(self, waiting: dict) -> None:
        self.state["waiting"] = None
        try:
            if waiting.get("kind") == "order":
                await self._confirm(waiting["id"])
            elif waiting.get("kind") == "replace":
                await self._add(waiting["dish"], waiting["quantity"], [], instead=True)
            elif options := self.state.get("options"):
                if len(options) == 1:
                    await self._take_option(options[0])
                else:
                    self.show("options", options)
                    self.say("Which one would you like?")
            else:
                await self._show_cart(Request())
        except Refused as refusal:
            self.say(refusal.message)

    async def _confirm(self, confirmation_id: str) -> None:
        """The only place Genie orders anything. The user has just said yes to this exact preview."""
        try:
            order = await self.call("place_order", confirmation_id=confirmation_id)
        except Refused as refusal:
            if refusal.code == "SECOND_CONFIRMATION_NEEDED":
                self.state["waiting"] = {"kind": "order", "id": refusal.details["confirmation_id"]}
                cart = await self.call("view_cart")
                self.show("preview", {"cart": cart, "deliver_to": f"{self.user.address}, {self.user.city}",
                                      "second": True, "large": True})
                return self.say(f"This is a large order, so I'm checking once more. Nothing is ordered yet. "
                                f"Do you want to spend {rupees(refusal.details['total'])}?")
            if refusal.code in ("CONFIRMATION_EXPIRED", "CART_CHANGED", "CONFIRMATION_USED", "CONFIRMATION_INVALID"):
                self.say("Your cart changed or the preview expired, so I haven't ordered. Here is the latest.")
                return await self._show_cart(Request())
            raise
        self.state = {k: self.state[k] for k in ("avoid", "diet") if k in self.state}
        self.events.put_nowait({"type": "cart", "cart": None})
        self.show("order", order)
        self.say(f"Ordered. {order['restaurant_name']} has your order {order['order_id']}, and it should arrive in "
                 f"about {order['minutes_left']} minutes.")

    def _no(self, waiting: dict) -> None:
        self.state["waiting"] = None
        if waiting.get("kind") == "order":
            self.say("OK, I haven't ordered anything. Your cart is still there if you want to change something.")
        else:
            self.say("OK. Tell me what you'd like when you're ready.")

    async def _track(self, r: Request) -> None:
        order = await self.call("track_order")
        self.show("order", order)
        self.say(_status_line(order))

    async def _cancel(self, r: Request) -> None:
        order = await self.call("cancel_order")
        self.show("order", order)
        self.say(f"I cancelled order {order['order_id']} from {order['restaurant_name']}.")

    async def _note(self, r: Request) -> None:
        """The user told us about themself. `_learn` has already saved it and rechecked the cart."""
        if r.avoid or r.diet_stated:
            facts = [f"avoid {listed(r.avoid).replace('_', ' ')}"] if r.avoid else []
            facts += [f"keep to {'Jain' if r.jain_only else 'vegetarian'} food"] if r.diet_stated else []
            self.say(f"Got it. I'll {listed(facts)} for the rest of this chat. To save it for good, edit your profile.")
        if self.state.get("cart_names"):
            return await self._preview()
        self.show("choices", MOODS)
        self.say("What would you like to eat?")

    async def _chat(self, r: Request) -> None:
        self.show("choices", MOODS)
        self.say("I'm Genie. Tell me what you feel like eating, with any budget, time or allergy, and I'll find it. "
                 "I always show you the order before placing it.")


# ---------- small helpers ----------


def read_avoid(values: list[str]) -> list[str]:
    from app.guardrails import ALLERGENS, normalise_allergens

    return [v for v in normalise_allergens(values) if v in ALLERGENS]


def _flatten(found: dict) -> list[dict]:
    """Search results as one list of dishes, best first, each knowing its restaurant."""
    rows = []
    for place in range(3):
        for r in found["restaurants"]:
            if place < len(r["dishes"]):
                rows.append(r["dishes"][place] | {
                    "restaurant": r["name"], "restaurant_id": r["id"], "cuisine": r["cuisine"]
                })
    return rows


def _variety(dishes: list[dict], count: int) -> list[dict]:
    """The first few different dishes, so three sizes of one biryani don't fill the list."""
    chosen: dict[str, dict] = {}
    for dish in dishes:
        chosen.setdefault(base_name(dish["name"]), dish)
    rest = [d for d in dishes if d not in chosen.values()]
    return [*chosen.values(), *rest][:count]


def _option(dish: dict) -> dict:
    keep = ("id", "name", "restaurant", "price", "veg_type", "spice_level", "rating", "eta_minutes")
    return {k: dish[k] for k in keep}


def _blocked_line(found: dict) -> str:
    blocked = found["blocked"]
    reasons = {b["reason"] for b in blocked}
    names = listed([b["name"] for b in blocked])
    if len(blocked) == 1:
        return f"{names} {blocked[0]['reason']}, so I won't add it."
    if len(reasons) == 1:
        reason = reasons.pop().replace("contains", "contain").replace("is not", "are not").replace("has ", "have ")
        return f"{names} {reason}, so I won't add them."
    return f"I won't add {listed([f'{b['name']} ({b['reason']})' for b in blocked])}."


def _limits(r: Request) -> str:
    price = f" under {rupees(r.max_total)}" if r.max_total else ""
    return price + (f" within {r.max_eta} minutes" if r.max_eta else "")


def _comparison(change: str | None, old: dict, new: dict) -> str:
    if change in ("less_spicy", "more_spicy"):
        return f", spice {new['spice_level']} out of 5 instead of {old['spice_level']}"
    if change == "cheaper":
        return f", which saves {rupees((old['price'] - new['price']) * old['quantity'])}"
    return ""


def _status_line(order: dict) -> str:
    left = f"about {order['minutes_left']} minutes left"
    return {
        "PLACED": f"Your order is placed and waiting for {order['restaurant_name']} to accept it, with {left}.",
        "ACCEPTED": f"{order['restaurant_name']} accepted your order, with {left}.",
        "PREPARING": f"{order['restaurant_name']} is cooking your food, with {left}.",
        "OUT_FOR_DELIVERY": f"Your food is on its way, with {left}.",
        "DELIVERED": "Your order was delivered. Enjoy!",
        "CANCELLED": "Your last order was cancelled.",
    }[order["status"]]


def _summary(name: str, data: dict) -> str:
    """One line for the tool trace."""
    if name == "search_restaurants":
        count = data["total_restaurants"]
        kind = "" if data["exact_match"] else "no exact match, "
        return f"{kind}{count} restaurant{'' if count == 1 else 's'}"
    if name == "get_menu":
        return f"{len(data['dishes'])} dishes"
    if name in ("add_to_cart", "view_cart"):
        count = sum(i["quantity"] for i in data["items"])
        return f"{count} item{'' if count == 1 else 's'}, {rupees(data['total'])}" if count else "empty"
    if name == "preview_order":
        return f"{rupees(data['cart']['total'])}, {data['cart']['eta_minutes']} minutes"
    return f"{data['order_id']}, {data['status'].replace('_', ' ').lower()}"
