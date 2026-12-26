"""What the tools and the web API return. MCP output schemas are generated from these."""

from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class DishOut(BaseModel):
    id: str
    name: str
    price: int = Field(description="Rupees")
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(description="0 is not spicy, 5 is hottest")
    allergens: list[str]
    rating: float
    eta_minutes: int = Field(description="Cooking time plus travel to the user's address")


class MenuDish(DishOut):
    allowed: bool = Field(description="False if this user's diet or allergies rule it out. It cannot be added.")
    blocked_reason: str | None = None


class RestaurantOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    rating: float
    price_band: int
    is_open: bool
    open_hours: str
    distance_km: float


class RestaurantMatch(RestaurantOut):
    dishes: list[DishOut] = Field(description="Best matching dishes that are safe for this user")
    matching_dishes: int = Field(description="How many safe dishes match here in total")


class Blocked(BaseModel):
    name: str
    reason: str


class SearchResult(BaseModel):
    exact_match: bool = Field(description="False if nothing matched the words and these are only the closest dishes")
    note: str | None = Field(None, description="Why there was no exact match")
    restaurants: list[RestaurantMatch]
    total_restaurants: int
    blocked: list[Blocked] = Field(description="Dishes that matched the words but are unsafe for this user")
    applied: dict[str, str] = Field(description="The user's own rules, applied to every search")


class Menu(BaseModel):
    restaurant: RestaurantOut
    dishes: list[MenuDish]


class HomeRestaurant(RestaurantOut):
    """A card on the home page. The numbers count only dishes that are safe for this user."""

    eta_minutes: int
    from_price: int | None
    dishes: list[str]
    safe_dishes: int


class HomeDish(DishOut):
    restaurant_id: str
    restaurant_name: str
    cuisine: str


class HomeCuisine(BaseModel):
    name: str
    group: str = Field(description="India, World or More")
    dish: str = Field(description="A dish to draw beside the name")


class Home(BaseModel):
    cuisines: list[HomeCuisine]
    restaurants: list[HomeRestaurant]
    popular: list[HomeDish]


class CartLine(BaseModel):
    dish_id: str
    name: str
    veg_type: str
    spice_level: int
    allergens: list[str]
    quantity: int
    price: int
    line_total: int


class Cart(BaseModel):
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    items: list[CartLine] = []
    total: int = 0
    eta_minutes: int | None = None
    budget: int
    over_budget: bool = False


class Preview(BaseModel):
    confirmation_id: str = Field(description="Pass this to place_order, only after the user has said yes to this cart")
    expires_in_seconds: int
    cart: Cart
    deliver_to: str
    needs_second_confirmation: bool = Field(
        description="True above Rs 2,000. The first place_order call then returns a new id and asks once more."
    )
    message: str


class SecondConfirmation(BaseModel):
    """What place_order returns the first time for a large order. Nothing has been ordered."""

    code: Literal["SECOND_CONFIRMATION_NEEDED"] = "SECOND_CONFIRMATION_NEEDED"
    confirmation_id: str
    total: int
    message: str


class OrderEventOut(BaseModel):
    status: Status
    at: str


class OrderOut(BaseModel):
    order_id: str
    status: Status
    restaurant_id: str
    restaurant_name: str
    items: list[CartLine]
    total: int
    deliver_to: str
    placed_at: str
    minutes_left: int = Field(description="Simulated minutes until delivery")
    can_cancel: bool
    history: list[OrderEventOut]
