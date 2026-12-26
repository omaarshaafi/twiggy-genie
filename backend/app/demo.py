"""Ready-made profiles for visitors, and four fixed logins for reviewers."""

from sqlalchemy import select

from app.auth import hash_password, new_guest
from app.db import session
from app.models import User

PERSONAS = [
    {
        "id": "all", "name": "Riya", "diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500,
        "try": "chicken biryani for two",
    },
    {
        "id": "veg", "name": "Asha", "diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 400,
        "try": "something spicy under 300 that arrives in 30 minutes",
    },
    {
        "id": "jain", "name": "Mehul", "diet": "jain", "allergens": ["gluten"], "city": "Mumbai", "budget": 500,
        "try": "get me a light jain lunch",
    },
    {
        "id": "nonveg", "name": "Kabir", "diet": "nonveg", "allergens": ["shellfish"], "city": "Chennai",
        "budget": 600, "try": "I want prawn curry",
    },
]

# Public on purpose. These accounts hold nothing but demo food orders, and the README lists them.
DEMO_PASSWORD = "twiggy-demo"


def create_demo_logins() -> None:
    with session() as db:
        for persona in PERSONAS:
            email = f"{persona['name'].lower()}@twiggy.example"
            if not db.scalar(select(User.id).where(User.email == email)):
                user = new_guest(db, **{k: persona[k] for k in ("name", "diet", "allergens", "city", "budget")})
                user.email, user.password_hash = email, hash_password(DEMO_PASSWORD)
