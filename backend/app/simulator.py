"""The order-status simulator.

An order's progress depends only on when it was placed, so there is no background job. Whenever an
order is read, every step that has come due is applied, with the time it was due. The result is the
same after a restart, or after the server has been asleep.
"""

import time

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Order, OrderEvent

FINAL = ("DELIVERED", "CANCELLED")
CANCELLABLE = ("PLACED", "ACCEPTED", "PREPARING")


def schedule(order: Order) -> list[tuple[str, float]]:
    """Each later status, with the simulated minutes after placing at which it starts."""
    return [
        ("ACCEPTED", 1), ("PREPARING", 3), ("OUT_FOR_DELIVERY", order.prep_minutes), ("DELIVERED", order.eta_minutes),
    ]


def minutes_since_placed(order: Order, now: float) -> float:
    return (now - order.placed_at) / 60 * settings.simulator_speed


def move(db: Session, order: Order, to: str, at: float) -> bool:
    """Change the status, unless another request changed it first."""
    changed = db.execute(update(Order).where(Order.id == order.id, Order.status == order.status).values(status=to))
    if changed.rowcount != 1:
        return False
    db.add(OrderEvent(order_id=order.id, status=to, at=at))
    db.flush()
    db.refresh(order)
    return True


def advance(db: Session, order: Order, now: float | None = None) -> Order:
    now = now or time.time()
    if order.status in FINAL:
        return order
    done = {event.status for event in order.events}
    for status, minute in schedule(order):
        if status not in done and minutes_since_placed(order, now) >= minute:
            due = order.placed_at + minute * 60 / settings.simulator_speed
            if not move(db, order, status, due):
                break
    db.refresh(order)
    return order
