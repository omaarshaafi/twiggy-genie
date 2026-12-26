import { useEffect, useState } from "react";
import { Link, useParams } from "react-router";
import { api, type Menu } from "../api";
import { DishCard, type Shop, Stars } from "../ui";

export function RestaurantPage({ shop }: { shop: Shop }) {
  const { id } = useParams();
  const [menu, setMenu] = useState<Menu>();
  const [vegOnly, setVegOnly] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => void api<Menu>(`/api/restaurants/${id}/menu`).then(setMenu, (e: Error) => setError(e.message)), [id]);

  if (error) {
    return (
      <div className="home">
        <p className="error" role="alert">
          {error}
        </p>
        <Link to="/">See restaurants near you</Link>
      </div>
    );
  }
  if (!menu) return <p className="loading">Opening the menu</p>;
  const { restaurant: r } = menu;
  // What you can eat comes first.
  const dishes = menu.dishes.filter((d) => !vegOnly || d.veg_type === "veg").sort((a, b) => Number(b.allowed) - Number(a.allowed));
  return (
    <div className="home">
      <Link to="/" className="back">
        All restaurants
      </Link>
      <div className="menu-head">
        <h1>{r.name}</h1>
        <p>
          <Stars rating={r.rating} /> {r.cuisine}, {r.distance_km} km away, open {r.open_hours.replace("-", " to ")}
        </p>
        {!r.is_open && <p className="notice">This restaurant is closed, so it can't take orders now.</p>}
        <div className="chips filters">
          <button aria-pressed={vegOnly} onClick={() => setVegOnly(!vegOnly)}>
            Only vegetarian
          </button>
        </div>
      </div>
      <ul className="dishes">
        {dishes.map((dish) => (
          <DishCard
            key={dish.id}
            dish={{ ...dish, restaurant_id: r.id, restaurant_name: r.name, cuisine: r.cuisine }}
            shop={shop}
            blocked={dish.allowed ? (r.is_open ? undefined : "Closed now") : `Not for you: ${dish.blocked_reason}`}
            hidePlace
          />
        ))}
      </ul>
    </div>
  );
}
