"""Accounts and tokens.

Passwords are hashed with scrypt. Tokens are random, and only their SHA-256 hash is stored. The web app
keeps its session token in an HttpOnly cookie. MCP clients send theirs as a bearer token.
"""

import base64
import hashlib
import hmac
import os
import secrets
import time
from collections import defaultdict, deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Token, User
from app.places import AREAS

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"{base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def password_matches(password: str, stored: str) -> bool:
    salt, _, digest = (stored or "AAAA$AAAA").partition("$")
    actual = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt), **_SCRYPT)
    return hmac.compare_digest(actual, base64.b64decode(digest))


def find_login(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    # The hash is computed even for an unknown email, so timing doesn't reveal who has an account.
    return user if password_matches(password, user.password_hash if user else "") else None


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User, kind: str) -> str:
    token = f"twg_{secrets.token_urlsafe(32)}"
    db.add(Token(hash=_hash(token), user_id=user.id, kind=kind, expires_at=time.time() + settings.session_days * 86400))
    return token


def user_for_token(db: Session, token: str | None) -> User | None:
    row = db.get(Token, _hash(token)) if token else None
    return db.get(User, row.user_id) if row and row.expires_at > time.time() else None


def revoke_token(db: Session, token: str) -> None:
    if row := db.get(Token, _hash(token)):
        db.delete(row)


def new_guest(
    db: Session, *, diet: str, allergens: list[str], city: str, budget: int, name: str = "Guest",
    area: str | None = None, extra_menu: bool = True,
) -> User:
    """A user nobody can log in as. Used by the automated tests and the demo buttons."""
    area = area or next(iter(AREAS[city]))
    lat, lng = AREAS[city][area]
    user = User(
        email=f"guest-{secrets.token_hex(8)}@twiggy.invalid", name=name, diet=diet, allergens=allergens,
        budget=budget, city=city, address=f"12, {area}", lat=lat, lng=lng, extra_menu=extra_menu,
    )
    db.add(user)
    db.flush()
    return user


class RateLimit:
    """At most `limit` calls a minute for each key. Kept in memory, which is enough for one server."""

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._calls: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now, calls = time.time(), self._calls[key]
        while calls and calls[0] < now - 60:
            calls.popleft()
        if len(calls) >= self.limit:
            return False
        calls.append(now)
        return True
