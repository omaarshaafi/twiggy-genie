"""Database engine, sessions and seeding."""

import json
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from threading import Lock

from sqlalchemy import create_engine, event, func, insert, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import BACKEND, settings
from app.extra_menu import extra_menu
from app.models import Base, Dish, Restaurant

_sqlite = settings.database_url.startswith("sqlite")
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    connect_args={"check_same_thread": False, "timeout": 15} if _sqlite else {},
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

# SQLite makes waiting requests sleep and try again, so on a busy day an unlucky one gives up with an error.
# Waiting here instead wakes the next request at once. Postgres needs no queue.
_queue = Lock() if _sqlite else nullcontext()

if _sqlite:

    @event.listens_for(engine, "connect")
    def _sqlite_setup(connection, _record) -> None:
        connection.isolation_level = None  # Lets the event below start transactions itself.
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")

    @event.listens_for(engine, "begin")
    def _sqlite_begin(connection) -> None:
        # Take the write lock first. Two requests then queue, instead of one failing halfway.
        connection.exec_driver_sql("BEGIN IMMEDIATE")


@contextmanager
def session() -> Iterator[Session]:
    """One unit of work: commits at the end, rolls back on any error."""
    with _queue, SessionLocal() as db, db.begin():
        yield db


def create_and_seed() -> None:
    Base.metadata.create_all(engine)
    with session() as db:
        if db.scalar(select(func.count()).select_from(Dish)):
            return
        for model, file in ((Restaurant, "restaurants.json"), (Dish, "dishes.json")):
            rows = json.loads((BACKEND / "data" / file).read_text("utf-8"))
            db.execute(insert(model), rows)
        for model, rows in zip((Restaurant, Dish), extra_menu(), strict=True):
            db.execute(insert(model), rows)
