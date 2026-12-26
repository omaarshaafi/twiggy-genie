"""The shop: search, menus, carts, previews and orders.

The web API and the MCP server both call these functions, so there is one set of rules. Every function
takes the signed-in user, and touches only that user's cart and orders.
"""

import hashlib
import json
import re
import secrets
import time
from collections import defaultdict
from datetime import UTC, datetime
from functools import lru_cache

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.extra_menu import cuisines
from app.guardrails import allergens_in, normalise_allergens, unsafe_reason
from app.models import CartItem, Confirmation, Dish, Order, OrderEvent, OrderItem, Restaurant, User
from app.places import NEARBY, distance_km, travel_minutes
from app.schemas import (
    Blocked,
    Cart,
    CartLine,
    DishOut,
    Home,
    HomeCuisine,
    HomeDish,
    HomeRestaurant,
    Menu,
    MenuDish,
    OrderEventOut,
    OrderOut,
    Preview,
    RestaurantMatch,
    RestaurantOut,
    SearchResult,
    SecondConfirmation,
)
from app.simulator import CANCELLABLE, advance, minutes_since_placed, move

MAX_QUANTITY = 50
DISHES_PER_RESTAURANT = 3


class ShopError(Exception):
    """A rule said no. The code is for programs and the message is for people."""

    def __init__(self, code: str, message: str, **details) -> None:
        super().__init__(message)
        self.code, self.message, self.details = code, message, details


# ---------- search and menus ----------


def _distance(user: User, restaurant: Restaurant) -> float:
    return distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng)


def _can_see(user: User, restaurant: Restaurant) -> bool:
    return user.extra_menu or not restaurant.extra


def _eta(user: User, dish: Dish) -> int:
    return dish.prep_minutes + travel_minutes(_distance(user, dish.restaurant))


def _restaurant_out(user: User, r: Restaurant) -> RestaurantOut:
    return RestaurantOut(
        id=r.id, name=r.name, city=user.city if r.city == NEARBY else r.city, cuisine=r.cuisine,
        rating=r.rating, price_band=r.price_band, is_open=r.is_open, open_hours=r.open_hours,
        distance_km=round(_distance(user, r), 1),
    )


def _dish_fields(user: User, d: Dish) -> dict:
    return dict(
        id=d.id, name=d.name, price=d.price, veg_type=d.veg_type, jain_friendly=d.jain_friendly,
        spice_level=d.spice_level, allergens=sorted(allergens_in(d)), rating=d.rating, eta_minutes=_eta(user, d),
    )


# Words that describe a request rather than name a dish.
_FILLER = set(
    "a an the of for with and or in from me my some something any food dish item meal lunch dinner breakfast snack "
    "order want get please restaurant place good nice best light spicy hot vegetarian nonveg non jain near".split()
)


def words(text: str) -> list[str]:
    """Lower-case words with a simple plural removed, so "biryanis" finds "Biryani"."""
    return list(_split_words(text))


@lru_cache(maxsize=8192)  # A search reads the same few thousand names each time.
def _split_words(text: str) -> tuple[str, ...]:
    return tuple(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                 for w in re.findall(r"[a-z0-9]+", text.lower()))


def _is_match(query: list[str], dish: Dish) -> bool:
    """Every word names this food, or every word names this restaurant.

    Restaurant names can mislead: Biryani Express 93 sells street food. So a restaurant's name counts only when
    the request is clearly naming a place, with two or more words or its number.
    """
    food = words(f"{dish.name} {dish.restaurant.cuisine}")
    place = words(dish.restaurant.name)
    if all(w in food for w in query):
        return True
    if len(query) > 1 and all(w in place for w in query):
        return True
    return place[-1] in query and all(w in food + place for w in query)


def _closest(query: list[str], safe: list[Dish], blocked: list[Dish]) -> list[Dish]:
    """Safe dishes to offer when nothing matches, from the nearest idea to the furthest."""
    if same_number := [d for d in safe if words(d.restaurant.name)[-1] in query]:
        return same_number  # "Spice House 7" is most likely the place whose name ends in 7.
    # A word in the dish's name counts double. "Chicken biryani" is nearer to Paneer Biryani than to a raita.
    scores = {
        d.id: sum(2 * (w in words(d.name)) or w in words(d.restaurant.cuisine) for w in query) for d in safe
    }
    if best := max(scores.values(), default=0):
        return [d for d in safe if scores[d.id] == best]
    cuisines = {d.restaurant.cuisine for d in blocked}
    return [d for d in safe if d.restaurant.cuisine in cuisines] or safe


def search_restaurants(
    db: Session, user: User, *, query: str = "", cuisine: str | None = None, veg_only: bool = False,
    jain_only: bool = False,
    max_price: int | None = None, min_rating: float | None = None, max_eta_minutes: int | None = None,
    min_spice: int | None = None, max_spice: int | None = None, exclude_allergens: list[str] | None = None,
    restaurant_id: str | None = None, open_only: bool = True, sort: str = "best", limit: int = 10,
) -> SearchResult:
    """Restaurants in the user's city, each with its best dishes that fit the filters and are safe.

    Filters are never loosened. If only the words fail to match, the closest safe dishes come back with
    exact_match set to false, so an assistant can offer them honestly.
    """
    avoid = normalise_allergens(exclude_allergens or [])
    statement = select(Dish).join(Restaurant).where(Restaurant.city == user.market)
    if not user.extra_menu:
        statement = statement.where(Restaurant.extra.is_(False))
    if open_only:
        statement = statement.where(Restaurant.is_open)
    if min_rating is not None:
        statement = statement.where(Restaurant.rating >= min_rating)
    if restaurant_id:
        statement = statement.where(Restaurant.id == restaurant_id.strip().upper())
    if max_price is not None:
        statement = statement.where(Dish.price <= max_price)
    if veg_only:
        statement = statement.where(Dish.veg_type == "veg")
    if jain_only:
        statement = statement.where(Dish.jain_friendly, Dish.veg_type == "veg")
    if min_spice is not None:
        statement = statement.where(Dish.spice_level >= min_spice)
    if max_spice is not None:
        statement = statement.where(Dish.spice_level <= max_spice)
    dishes = [d for d in db.scalars(statement) if max_eta_minutes is None or _eta(user, d) <= max_eta_minutes]

    wanted = [w for w in words(f"{cuisine or ''} {query}") if w not in _FILLER]
    reasons = {d.id: unsafe_reason(user, d, avoid) for d in dishes}
    safe = [d for d in dishes if not reasons[d.id]]
    found = [d for d in safe if _is_match(wanted, d)]
    # "Biryani" means the dish if there is one, not the raita from a biryani restaurant.
    found = [d for d in found if wanted and set(wanted) <= set(words(d.name))] or found
    blocked = [d for d in dishes if wanted and reasons[d.id] and _is_match(wanted, d)]
    exact = bool(found)
    if not found:
        found = _closest(wanted, safe, blocked)

    def best_first(dish: Dish) -> tuple:
        # Rating matters most. Fifteen minutes of waiting costs as much as half a star.
        return (-(dish.rating + dish.restaurant.rating) / 2 + _eta(user, dish) / 30, dish.price, dish.id)

    key = {
        "price": lambda d: (d.price, best_first(d)),
        "eta": lambda d: (_eta(user, d), best_first(d)),
        "rating": lambda d: (-d.restaurant.rating, best_first(d)),
    }.get(sort, best_first)
    groups: dict[str, list[Dish]] = defaultdict(list)
    for dish in sorted(found, key=key):  # The first dish of each group also decides the restaurant order.
        groups[dish.restaurant_id].append(dish)
    return SearchResult(
        exact_match=exact,
        note=None if exact else _no_match_note(db, user, f"{cuisine or ''} {query}".strip(), wanted, found, blocked),
        restaurants=[
            RestaurantMatch(
                **_restaurant_out(user, group[0].restaurant).model_dump(),
                dishes=[DishOut(**_dish_fields(user, d)) for d in group[:DISHES_PER_RESTAURANT]],
                matching_dishes=len(group),
            )
            for group in list(groups.values())[: max(1, min(limit, 20))]
        ],
        total_restaurants=len(groups),
        blocked=[Blocked(name=n, reason=r) for n, r in {base_name(d.name): reasons[d.id] for d in blocked}.items()][:5],
        applied={"city": user.city, "diet": user.diet, "avoid": ", ".join(sorted({*user.allergens, *avoid})) or "none"},
    )


def _no_match_note(
    db: Session, user: User, asked: str, wanted: list[str], found: list[Dish], blocked: list[Dish]
) -> str:
    if not wanted:
        return "Nothing fits these filters."
    for r in db.scalars(select(Restaurant).where(Restaurant.city == user.market, Restaurant.is_open.is_(False))):
        if all(w in words(r.name) for w in wanted):
            return f"{r.name} is closed right now."
    if blocked:
        start = f"Every match for '{asked}' is unsafe for this user."
    else:
        start = f"Nothing in {user.city} matches '{asked}' with these filters."
    return f"{start} These safe dishes are offered instead. Tell the user that before adding one." if found else start


def base_name(name: str) -> str:
    """ "Egg Biryani (Large)" and "Egg Biryani (Combo)" are both "Egg Biryani"."""
    return re.sub(r" \((Regular|Large|Special|Combo)\)$", "", name)


def is_meal(name: str, cuisine: str) -> bool:
    """Not a sweet, a drink or a side. For when we choose what to show, not when the user names a dish."""
    side = (r"\b(?:naan|(?:rumali|phulka|mandua|sel|tandoori|bajra) roti|(?<!kothu )parotta|raita"
            r"|(?:lachha|warqi) paratha|(?<!fish )chips|fries|bread|soup|cola|soda|chai"
            r"|coffee|tea|lassi|lemonade|tarik|kahwa|white|sheermal|rice pilaf|sauerkraut|pretzel"
            r"|croissant|pita|dip|injera|biscuit|cornbread|tostones|patacones|plantain|sakinalu|haak saag)\b")
    sweet = (r"\b(?:doi|rasgulla|sandesh|payasam|shrikhand|poli|ghevar|jalebi|baklava|kunafa|tiramisu|cake|churros"
             r"|sticky|ice cream|smoothie|fruit|meetha|tukda|(?:ph|f)irni|pinni|jigarthanda|mysore pak|peda"
             r"|mangalore buns"
             r"|garijalu|zarda|malpua|thekua|khaja|poda|rasabali|pitha|kheer|maska|custard|mithai|mawa bati|halwa"
             r"|delight|loukoumades|brulee|eclair|macarons|strudel|scones|pudding|nata|paczki|cinnamon bun"
             r"|pastry|pisang goreng"
             r"|kaya toast|kachang|halo|flan|watalappan|gajrela|chomchom|basbousa|om ali|puff puff|brigadeiro"
             r"|acai|grilled pineapple|leche"
             r"|alfajores|beignets|shave ice|pavlova|sakkarai pongal|cheesecake)\b")
    return cuisine not in ("Desserts", "Beverages") and not re.search(f"{side}|{sweet}", name.lower())


def get_menu(db: Session, user: User, restaurant_id: str) -> Menu:
    restaurant = db.get(Restaurant, restaurant_id.strip().upper())
    if not restaurant or not _can_see(user, restaurant):
        raise ShopError("RESTAURANT_NOT_FOUND", f"There is no restaurant with id {restaurant_id}.")
    dishes = db.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id).order_by(Dish.id))
    return Menu(
        restaurant=_restaurant_out(user, restaurant),
        dishes=[
            MenuDish(**_dish_fields(user, d), allowed=(reason := unsafe_reason(user, d)) is None, blocked_reason=reason)
            for d in dishes
        ],
    )


def home(db: Session, user: User) -> Home:
    """What the home page shows: every restaurant in the city, nearest first, and well-rated dishes to start from."""
    statement = select(Dish).join(Restaurant).where(Restaurant.city == user.market)
    if not user.extra_menu:
        statement = statement.where(Restaurant.extra.is_(False))
    menus: dict[str, list[Dish]] = defaultdict(list)
    for dish in db.scalars(statement):
        menus[dish.restaurant_id].append(dish)
    cards, best = [], {}
    for menu in menus.values():
        safe = sorted((d for d in menu if not unsafe_reason(user, d)), key=lambda d: (-d.rating, d.id))
        cards.append(HomeRestaurant(
            **_restaurant_out(user, menu[0].restaurant).model_dump(), safe_dishes=len(safe),
            eta_minutes=min(d.prep_minutes for d in menu) + travel_minutes(_distance(user, menu[0].restaurant)),
            from_price=min((d.price for d in safe), default=None),
            dishes=list(dict.fromkeys(base_name(d.name) for d in sorted(
                safe or menu, key=lambda d: not is_meal(d.name, d.restaurant.cuisine))))[:4],
        ))
        for dish in safe if menu[0].restaurant.is_open else []:
            name = base_name(dish.name)
            if name not in best or dish.rating > best[name].rating:
                best[name] = dish
    cards.sort(key=lambda r: (not r.is_open, r.distance_km, r.id))
    # Two from each cuisine at most, so one kind of food doesn't fill the row.
    popular, count = [], defaultdict(int)
    for dish in sorted(best.values(), key=lambda d: (-d.rating, _eta(user, d), d.id)):
        if count[dish.restaurant.cuisine] < 2 and len(popular) < 16 and is_meal(dish.name, dish.restaurant.cuisine):
            count[dish.restaurant.cuisine] += 1
            popular.append(HomeDish(
                **_dish_fields(user, dish), restaurant_id=dish.restaurant_id, restaurant_name=dish.restaurant.name,
                cuisine=dish.restaurant.cuisine,
            ))
    # One picture for each cuisine: a dish this user can eat, from the nearest place that has one.
    pictures: dict[str, str] = {}
    for card in sorted(cards, key=lambda r: not r.safe_dishes):
        pictures.setdefault(card.cuisine, card.dishes[0])
    groups = {c.name: c.group for c in cuisines()}
    return Home(
        restaurants=cards, popular=popular,
        cuisines=[HomeCuisine(name=n, group=groups.get(n, "More"), dish=d) for n, d in sorted(pictures.items())],
    )


# ---------- cart ----------


def _cart_items(db: Session, user: User) -> list[CartItem]:
    return list(db.scalars(select(CartItem).where(CartItem.user_id == user.id).order_by(CartItem.added_at)))


def view_cart(db: Session, user: User) -> Cart:
    items = _cart_items(db, user)
    if not items:
        return Cart(budget=user.budget)
    lines = [
        CartLine(
            dish_id=i.dish_id, name=i.dish.name, veg_type=i.dish.veg_type, spice_level=i.dish.spice_level,
            allergens=sorted(allergens_in(i.dish)), quantity=i.quantity, price=i.dish.price,
            line_total=i.dish.price * i.quantity,
        )
        for i in items
    ]
    total = sum(line.line_total for line in lines)
    restaurant = items[0].dish.restaurant
    return Cart(
        restaurant_id=restaurant.id, restaurant_name=restaurant.name, items=lines, total=total,
        eta_minutes=max(_eta(user, i.dish) for i in items), budget=user.budget, over_budget=total > user.budget,
    )


def _check_can_order(user: User, dish: Dish, also_avoid: list[str] | None = None) -> None:
    """The rules an item must pass when it is added, when it is previewed and when it is ordered."""
    restaurant = dish.restaurant
    if reason := unsafe_reason(user, dish, also_avoid):
        code = "ALLERGEN_BLOCKED" if reason.startswith("contains") else "DIET_BLOCKED"
        raise ShopError(code, f"{dish.name} {reason}, so it can't go in this user's cart.", dish_id=dish.id)
    if not restaurant.is_open:
        raise ShopError("RESTAURANT_CLOSED", f"{restaurant.name} is closed and isn't taking orders.")
    if restaurant.city != user.market:
        place = "somewhere else" if restaurant.city == NEARBY else f"in {restaurant.city}"
        raise ShopError("OUT_OF_AREA", f"{restaurant.name} is {place}, and this user's address is in {user.city}.")


def add_to_cart(
    db: Session, user: User, dish_id: str, quantity: int = 1, *, mode: str = "add", replace_cart: bool = False,
    exclude_allergens: list[str] | None = None,
) -> Cart:
    """Add a dish, or with mode "set" make its quantity exact. Setting 0 removes it."""
    dish = db.get(Dish, dish_id.strip().upper())
    if not dish or not _can_see(user, dish.restaurant):
        raise ShopError("DISH_NOT_FOUND", f"There is no dish with id {dish_id}.")
    if quantity < (0 if mode == "set" else 1):
        raise ShopError("BAD_QUANTITY", "The quantity must be at least 1. To remove a dish, set it to 0.")
    line = db.get(CartItem, (user.id, dish.id))
    if mode == "set" and quantity == 0:
        if line:
            db.delete(line)
            db.flush()
        return view_cart(db, user)

    _check_can_order(user, dish, normalise_allergens(exclude_allergens or []))
    others = [i for i in _cart_items(db, user) if i.dish.restaurant_id != dish.restaurant_id]
    if others and not replace_cart:
        name = others[0].dish.restaurant.name
        raise ShopError(
            "DIFFERENT_RESTAURANT",
            f"The cart already has food from {name}, and one order comes from one restaurant. "
            "Set replace_cart to true to start again with this dish.",
        )
    for other in others:
        db.delete(other)
    new_quantity = quantity + (line.quantity if line and mode == "add" else 0)
    if new_quantity > MAX_QUANTITY:
        raise ShopError("BAD_QUANTITY", f"The most you can order of one dish is {MAX_QUANTITY}.")
    if line:
        line.quantity = new_quantity
    else:
        db.add(CartItem(user_id=user.id, dish_id=dish.id, quantity=new_quantity))
    db.flush()
    db.expire_all()
    return view_cart(db, user)


def clear_cart(db: Session, user: User) -> None:
    db.execute(delete(CartItem).where(CartItem.user_id == user.id))


# ---------- preview and order ----------


def _fingerprint(user: User, cart: Cart) -> str:
    """Changes if the food, the prices, the address or the user's safety rules change."""
    facts = [
        [[i.dish_id, i.quantity, i.price] for i in sorted(cart.items, key=lambda i: i.dish_id)],
        user.address, user.city, user.diet, sorted(user.allergens),
    ]
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()


def _checked_cart(db: Session, user: User) -> Cart:
    items = _cart_items(db, user)
    if not items:
        raise ShopError("CART_EMPTY", "The cart is empty.")
    for item in items:
        _check_can_order(user, item.dish)
    return view_cart(db, user)


def _new_confirmation(db: Session, user: User, cart: Cart, step: int) -> Confirmation:
    confirmation = Confirmation(
        id=f"cnf_{secrets.token_urlsafe(18)}", user_id=user.id, fingerprint=_fingerprint(user, cart),
        total=cart.total, step=step, expires_at=time.time() + settings.confirmation_minutes * 60,
    )
    db.add(confirmation)
    db.flush()
    return confirmation


def preview_order(db: Session, user: User) -> Preview:
    cart = _checked_cart(db, user)
    confirmation = _new_confirmation(db, user, cart, step=1)
    large = cart.total > settings.second_confirmation_above
    notes = ["Show this to the user and wait for a yes before calling place_order."]
    if cart.over_budget:
        notes.append(f"It is over the user's usual budget of ₹{user.budget}, so say so.")
    if large:
        notes.append(f"It is above ₹{settings.second_confirmation_above:,}, so the user must say yes twice.")
    return Preview(
        confirmation_id=confirmation.id, expires_in_seconds=settings.confirmation_minutes * 60, cart=cart,
        deliver_to=f"{user.address}, {user.city}", needs_second_confirmation=large, message=" ".join(notes),
    )


def place_order(db: Session, user: User, confirmation_id: str) -> OrderOut | SecondConfirmation:
    """Turn a confirmed cart into an order.

    Raises unless the confirmation is this user's, unused, unexpired and for exactly this cart. A large
    order's first confirmation buys only a second question, never an order.
    """
    now = time.time()
    confirmation = db.get(Confirmation, confirmation_id.strip())
    if not confirmation or confirmation.user_id != user.id:
        raise ShopError("CONFIRMATION_INVALID", "That confirmation id isn't valid. Call preview_order first.")
    if confirmation.used_at:
        raise ShopError("CONFIRMATION_USED", "That confirmation id was already used. Call preview_order again.")
    if confirmation.expires_at < now:
        raise ShopError("CONFIRMATION_EXPIRED", "That confirmation id has expired. Call preview_order again.")
    cart = _checked_cart(db, user)
    if _fingerprint(user, cart) != confirmation.fingerprint:
        raise ShopError("CART_CHANGED", "The cart or address changed after the preview. Call preview_order again.")

    # Claim it in one statement, so two requests at the same moment can't both order.
    claimed = db.execute(
        update(Confirmation).where(Confirmation.id == confirmation.id, Confirmation.used_at.is_(None))
        .values(used_at=now)
    )
    if claimed.rowcount != 1:
        raise ShopError("CONFIRMATION_USED", "That confirmation id was already used. Call preview_order again.")

    if cart.total > settings.second_confirmation_above and confirmation.step == 1:
        second = _new_confirmation(db, user, cart, step=2)
        return SecondConfirmation(
            confirmation_id=second.id, total=cart.total,
            message=f"Nothing is ordered yet. The total is ₹{cart.total:,}, above "
            f"₹{settings.second_confirmation_above:,}. Ask the user again. If they agree, call place_order with "
            "this new confirmation_id.",
        )

    items = _cart_items(db, user)
    order = Order(
        id=f"TW{secrets.token_hex(4).upper()}", user_id=user.id, restaurant_id=cart.restaurant_id, status="PLACED",
        total=cart.total, address=f"{user.address}, {user.city}", prep_minutes=max(i.dish.prep_minutes for i in items),
        eta_minutes=cart.eta_minutes, placed_at=now,
    )
    db.add(order)
    db.flush()
    db.add_all(
        OrderItem(order_id=order.id, dish_id=i.dish_id, name=i.dish.name, price=i.dish.price, quantity=i.quantity)
        for i in items
    )
    db.add(OrderEvent(order_id=order.id, status="PLACED", at=now))
    clear_cart(db, user)
    db.flush()
    db.expire_all()
    return _order_out(db, db.get(Order, order.id))


# ---------- tracking ----------


def _iso(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")


def _order_out(db: Session, order: Order) -> OrderOut:
    dishes = {d.id: d for d in db.scalars(select(Dish).where(Dish.id.in_([i.dish_id for i in order.items])))}
    left = 0 if order.status in ("DELIVERED", "CANCELLED") else max(
        0, round(order.eta_minutes - minutes_since_placed(order, time.time())))
    return OrderOut(
        order_id=order.id, status=order.status, restaurant_id=order.restaurant_id,
        restaurant_name=order.restaurant.name, total=order.total, deliver_to=order.address,
        placed_at=_iso(order.placed_at), minutes_left=left, can_cancel=order.status in CANCELLABLE,
        items=[
            CartLine(
                dish_id=i.dish_id, name=i.name, veg_type=dishes[i.dish_id].veg_type,
                spice_level=dishes[i.dish_id].spice_level, allergens=sorted(allergens_in(dishes[i.dish_id])),
                quantity=i.quantity, price=i.price, line_total=i.price * i.quantity,
            )
            for i in order.items
        ],
        history=[OrderEventOut(status=e.status, at=_iso(e.at)) for e in order.events],
    )


def _find_order(db: Session, user: User, order_id: str | None) -> Order:
    statement = select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(1)
    if order_id:
        statement = statement.where(Order.id == order_id.strip().upper())
    order = db.scalar(statement)
    if not order:
        raise ShopError("ORDER_NOT_FOUND", f"There is no order {order_id}." if order_id else "There are no orders yet.")
    return advance(db, order)


def track_order(db: Session, user: User, order_id: str | None = None) -> OrderOut:
    return _order_out(db, _find_order(db, user, order_id))


def cancel_order(db: Session, user: User, order_id: str | None = None) -> OrderOut:
    order = _find_order(db, user, order_id)
    if order.status not in CANCELLABLE or not move(db, order, "CANCELLED", time.time()):
        state = order.status.replace("_", " ").lower()
        raise ShopError("TOO_LATE_TO_CANCEL", f"Order {order.id} is {state}, so it can't be cancelled.")
    return _order_out(db, order)


def list_orders(db: Session, user: User) -> list[OrderOut]:
    orders = db.scalars(select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(20))
    return [_order_out(db, advance(db, order)) for order in list(orders)]
