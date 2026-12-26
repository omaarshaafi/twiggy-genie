"""The web server: JSON API, chat stream, MCP endpoint and the built web app."""

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, select

from app import commerce
from app.auth import (
    RateLimit,
    find_login,
    hash_password,
    issue_token,
    new_guest,
    revoke_token,
    user_for_token,
)
from app.awake import stay_awake
from app.config import settings
from app.db import create_and_seed, session
from app.demo import PERSONAS, create_demo_logins
from app.genie import agent
from app.genie.understand import best_heard, menu_words
from app.guardrails import ALLERGENS, DIETS, normalise_allergens, normalise_diet
from app.mcp_server import McpEndpoint, mcp_app
from app.models import ChatMessage, ChatState, User
from app.places import AREAS, CURRENT, find_city, locate
from app.schemas import Cart, Home, Menu, OrderOut, Preview, SearchResult, SecondConfirmation

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
SESSION_COOKIE = "twiggy_session"


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    create_and_seed()
    create_demo_logins()
    async with mcp_app.router.lifespan_context(mcp_app), stay_awake():
        yield


app = FastAPI(title="Twiggy Commerce API", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if not request.url.path.startswith(("/docs", "/openapi")):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'"
        )
    return response


app.add_middleware(McpEndpoint, mcp_app=mcp_app)


@app.exception_handler(commerce.ShopError)
def shop_error(_: Request, error: commerce.ShopError) -> JSONResponse:
    status = 404 if error.code.endswith("NOT_FOUND") else 409
    return JSONResponse({"code": error.code, "detail": error.message, **error.details}, status_code=status)


# ---------- who is asking ----------


def request_token(
    authorization: Annotated[str | None, Header()] = None,
    twiggy_session: Annotated[str | None, Cookie()] = None,
) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return twiggy_session


def current_user(token: Annotated[str | None, Depends(request_token)]) -> User:
    with session() as db:
        user = user_for_token(db, token)
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
RequestToken = Annotated[str, Depends(request_token)]


def limit(calls_per_minute: int) -> Depends:
    limiter = RateLimit(calls_per_minute)

    def check(request: Request) -> None:
        if not limiter.allow(request.client.host if request.client else "unknown"):
            raise HTTPException(429, "Too many requests. Please wait a minute.")

    return Depends(check)


# ---------- accounts ----------


class Profile(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    diet: str
    allergens: list[str] = Field(default=[], max_length=20)
    budget: int = Field(default=500, ge=50, le=100_000)
    city: str
    area: str
    street: str = Field(default="", max_length=120)
    keep_location: bool = Field(default=False, description="Stay at the current location, and ignore city and area")

    _diet = field_validator("diet")(normalise_diet)
    _allergens = field_validator("allergens")(normalise_allergens)

    @field_validator("city")
    @classmethod
    def _city(cls, value: str) -> str:
        if not (city := find_city(value)):
            raise ValueError(f"city must be one of {', '.join(AREAS)}")
        return city

    def save_to(self, user: User) -> None:
        if self.area not in AREAS[self.city]:
            raise HTTPException(422, f"{self.area} is not an area of {self.city}.")
        user.name, user.diet, user.allergens, user.budget = self.name.strip(), self.diet, self.allergens, self.budget
        street = self.street.replace(CURRENT, "").strip(" ,")
        if self.keep_location and user.address and CURRENT in user.address:
            place = user.address[user.address.index(CURRENT):]
        else:
            place = self.area
            user.city, (user.lat, user.lng) = self.city, AREAS[self.city][self.area]
        user.address = ", ".join(part for part in (street, place) if part)


class SignUp(Profile):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class LogIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class Me(BaseModel):
    name: str
    email: str
    diet: str
    allergens: list[str]
    budget: int
    city: str
    address: str
    current_location: bool = Field(description="True when the address came from the device's location")


def _me(user: User) -> Me:
    return Me(**{name: getattr(user, name) for name in Me.model_fields if name != "current_location"},
              current_location=CURRENT in user.address)


def _start_session(db, user: User, response: Response) -> Me:
    response.set_cookie(
        SESSION_COOKIE, issue_token(db, user, "session"), max_age=settings.session_days * 86400,
        httponly=True, samesite="lax", secure=settings.secure_cookies,
    )
    return _me(user)


@app.post("/api/auth/signup", status_code=201, dependencies=[limit(20)])
def sign_up(body: SignUp, response: Response) -> Me:
    email = body.email.strip().lower()
    with session() as db:
        if db.scalar(select(User.id).where(User.email == email)):
            raise HTTPException(409, "There is already an account with this email. Log in instead.")
        user = User(email=email, password_hash=hash_password(body.password))
        body.save_to(user)
        db.add(user)
        db.flush()
        return _start_session(db, user, response)


@app.post("/api/auth/login", dependencies=[limit(20)])
def log_in(body: LogIn, response: Response) -> Me:
    with session() as db:
        user = find_login(db, body.email, body.password)
        if not user:
            raise HTTPException(401, "That email and password don't match.")
        return _start_session(db, user, response)


class DemoRequest(BaseModel):
    persona: str


@app.get("/api/demo-profiles")
def demo_profiles() -> list[dict]:
    return PERSONAS


@app.post("/api/auth/demo", status_code=201, dependencies=[limit(30)])
def try_demo(body: DemoRequest, response: Response) -> Me:
    """A fresh private user with a ready-made profile, so visitors never share a cart."""
    persona = next((p for p in PERSONAS if p["id"] == body.persona), None)
    if not persona:
        raise HTTPException(404, "There is no such demo profile.")
    with session() as db:
        user = new_guest(db, **{k: persona[k] for k in ("name", "diet", "allergens", "city", "budget")})
        return _start_session(db, user, response)


@app.post("/api/auth/logout", status_code=204)
def log_out(response: Response, token: RequestToken) -> None:
    if token:
        with session() as db:
            revoke_token(db, token)
    response.delete_cookie(SESSION_COOKIE)


@app.get("/api/me")
def me(user: CurrentUser) -> Me:
    return _me(user)


@app.put("/api/me")
def update_me(body: Profile, user: CurrentUser) -> Me:
    with session() as db:
        stored = db.get(User, user.id)
        body.save_to(stored)
        # The cart may now be unsafe or in another city, so it starts again.
        if (stored.diet, stored.allergens, stored.market) != (user.diet, user.allergens, user.market):
            commerce.clear_cart(db, stored)
        return _me(stored)


class Location(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


@app.put("/api/me/location")
def use_current_location(body: Location, user: CurrentUser) -> Me:
    """Deliver to where the user is now. Worked out here, so no map service ever sees the position."""
    spot = locate(body.lat, body.lng)
    with session() as db:
        stored = db.get(User, user.id)
        stored.city, stored.address, stored.lat, stored.lng = spot.city, spot.address, spot.lat, spot.lng
        if stored.market != user.market:
            commerce.clear_cart(db, stored)  # Those restaurants can't deliver here.
        return _me(stored)


@app.post("/api/mcp-token", status_code=201, dependencies=[limit(20)])
def create_mcp_token(user: CurrentUser) -> dict[str, str]:
    with session() as db:
        return {"token": issue_token(db, user, "mcp")}


class EvalProfile(BaseModel):
    diet: str = "nonveg"
    allergens: list[str] = []
    city: str = "Bengaluru"
    budget: int = Field(default=500, ge=0)

    _diet = field_validator("diet")(normalise_diet)
    _allergens = field_validator("allergens")(normalise_allergens)

    @field_validator("city")
    @classmethod
    def _city(cls, value: str) -> str:
        if not (city := find_city(value)):
            raise ValueError(f"city must be one of {', '.join(AREAS)}")
        return city


@app.post("/api/eval/token", dependencies=[limit(300)])
def eval_token(body: EvalProfile) -> dict[str, str]:
    """A fresh user with this profile, and a bearer token for the MCP server. For automated tests.

    This user sees only the restaurants that came with the brief, so results can be checked against that data.
    """
    with session() as db:
        return {"token": issue_token(db, new_guest(db, **body.model_dump(), extra_menu=False), "mcp")}


# ---------- shop ----------


@app.get("/api/options")
def options() -> dict:
    return {"diets": DIETS, "allergens": ALLERGENS, "cities": {city: list(areas) for city, areas in AREAS.items()},
            "accounts_last": settings.accounts_last}


@app.get("/api/home")
def home(user: CurrentUser) -> Home:
    with session() as db:
        return commerce.home(db, user)


@app.get("/api/restaurants")
def restaurants(
    user: CurrentUser, q: str = "", cuisine: str | None = None, veg_only: bool = False, max_price: int | None = None,
    min_rating: float | None = None, max_eta_minutes: int | None = None, open_only: bool = False, limit: int = 20,
) -> SearchResult:
    def search(text: str) -> SearchResult:
        return commerce.search_restaurants(
            db, user, query=text, cuisine=cuisine, veg_only=veg_only, max_price=max_price, min_rating=min_rating,
            max_eta_minutes=max_eta_minutes, open_only=open_only, limit=limit,
        )

    with session() as db:
        found = search(q)
        # "Hyderbadi biriyani" or "coke": try again in the words the menus use.
        if not found.exact_match and (menu := menu_words(q)) != q.lower():
            again = search(menu)
            return again if again.exact_match else found
        return found


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user: CurrentUser) -> Menu:
    with session() as db:
        return commerce.get_menu(db, user, restaurant_id)


@app.get("/api/cart")
def cart(user: CurrentUser) -> Cart:
    with session() as db:
        return commerce.view_cart(db, user)


class CartChange(BaseModel):
    quantity: int = Field(ge=0, le=commerce.MAX_QUANTITY)
    replace_cart: bool = False


@app.put("/api/cart/items/{dish_id}")
def change_cart(dish_id: str, body: CartChange, user: CurrentUser) -> Cart:
    with session() as db:
        return commerce.add_to_cart(db, user, dish_id, body.quantity, mode="set", replace_cart=body.replace_cart)


@app.delete("/api/cart")
def empty_cart(user: CurrentUser) -> Cart:
    with session() as db:
        commerce.clear_cart(db, user)
        return commerce.view_cart(db, user)


@app.post("/api/orders/preview")
def preview(user: CurrentUser) -> Preview:
    with session() as db:
        return commerce.preview_order(db, user)


class PlaceOrder(BaseModel):
    confirmation_id: str = Field(max_length=100)


@app.post("/api/orders", status_code=201)
def place(body: PlaceOrder, user: CurrentUser, response: Response) -> OrderOut | SecondConfirmation:
    with session() as db:
        result = commerce.place_order(db, user, body.confirmation_id)
    if isinstance(result, SecondConfirmation):
        response.status_code = 202  # Understood, but nothing is ordered yet.
    return result


@app.get("/api/orders")
def orders(user: CurrentUser) -> list[OrderOut]:
    with session() as db:
        return commerce.list_orders(db, user)


@app.get("/api/orders/{order_id}")
def order(order_id: str, user: CurrentUser) -> OrderOut:
    with session() as db:
        return commerce.track_order(db, user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: str, user: CurrentUser) -> OrderOut:
    with session() as db:
        return commerce.cancel_order(db, user, order_id)


# ---------- chat ----------


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=600)
    guesses: list[Annotated[str, Field(max_length=600)]] = Field(
        default=[], max_length=5, description="For speech: everything the browser thinks was said, likeliest first"
    )


@app.get("/api/chat")
def chat_history(user: CurrentUser) -> dict:
    with session() as db:
        rows = db.scalars(select(ChatMessage).where(ChatMessage.user_id == user.id).order_by(ChatMessage.id))
        messages = [{"role": m.role, "text": m.text, **m.extras} for m in rows]
    return {"messages": messages, "brain": agent.brain_name()}


@app.delete("/api/chat", status_code=204)
def new_chat(user: CurrentUser) -> None:
    with session() as db:
        db.execute(delete(ChatMessage).where(ChatMessage.user_id == user.id))
        db.execute(delete(ChatState).where(ChatState.user_id == user.id))


chat_limit = RateLimit(30)  # For each user, not each address, so people sharing a network don't block each other.


@app.post("/api/chat")
async def chat(body: ChatRequest, user: CurrentUser, token: RequestToken) -> StreamingResponse:
    """One message to Genie. The answer is a stream of server-sent events, one for each step."""
    if not chat_limit.allow(str(user.id)):
        raise HTTPException(429, "That's a lot of messages. Please wait a minute.")

    text = body.message.strip()
    if any(g.strip() for g in body.guesses):
        text = best_heard(body.guesses)

    async def stream() -> AsyncIterator[str]:
        if text != body.message.strip():
            yield f"data: {json.dumps({'type': 'heard', 'heard': text}, ensure_ascii=False)}\n\n"
        async for event in agent.respond(user, token, text):
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


# ---------- health and web app ----------


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "brain": agent.brain_name()}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
def unknown_api(path: str) -> None:
    raise HTTPException(404, f"There is no /api/{path}.")


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str) -> FileResponse:
    root = settings.static_dir.resolve()
    file = (root / path).resolve()
    if path and file.is_file() and file.is_relative_to(root):
        # Built files carry a hash in their name, so they can be cached for ever.
        cache = "public, max-age=31536000, immutable" if Path(path).parts[0] == "assets" else "no-cache"
        return FileResponse(file, headers={"Cache-Control": cache})
    if path.startswith("assets/"):
        raise HTTPException(404, "There is no such file.")
    if not (root / "index.html").is_file():
        raise HTTPException(404, "The web app isn't built. Run npm run build in frontend/.")
    return FileResponse(root / "index.html", headers={"Cache-Control": "no-cache"})
