/** The first page after signing in: search, cuisines, dishes to start from, and every restaurant nearby. */
import { type FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, type Dish, type Home, type HomeRestaurant, type Me, type SearchResult } from "../api";
import { FoodArt } from "../FoodArt";
import { GenieFace } from "../GenieFace";
import { DishCard, type Shop, Stars } from "../ui";

/** The dish drawn for each cuisine. A cuisine that isn't here is drawn from its own name. */
const FACE: Record<string, string> = {
  Biryani: "Chicken Biryani", "North Indian": "Butter Chicken Tikka Masala", "South Indian": "Masala Dosa", Chinese: "Chicken Hakka Noodles",
  "Street Food": "Pani Puri", Italian: "Farmhouse Pizza", American: "Chicken Burger", Momos: "Steamed Momos", Desserts: "Gulab Jamun",
  Beverages: "Mango Lassi", Kebabs: "Chicken Tikka", Seafood: "Prawn Curry", Healthy: "Quinoa Salad", Japanese: "Salmon Sushi",
  Korean: "Bibimbap Egg", Thai: "Thai Green Curry", Mexican: "Bean Tacos", Arabian: "Chicken Shawarma", Continental: "Grilled Cheese Sandwich",
  Andhra: "Andhra Veg Meals", Kerala: "Appam Idli", Bengali: "Macher Fish Curry", Gujarati: "Khaman Dhokla", Rajasthani: "Pyaaz Kachori",
  Maharashtrian: "Misal Pav", Goan: "Goan Prawn Curry",
};
const FIRST = ["Biryani", "Italian", "South Indian", "Chinese", "American", "North Indian", "Momos", "Desserts", "Street Food", "Kebabs", "Beverages"];
const order = (cuisine: string) => (FIRST.indexOf(cuisine) + 1 || 99);

const FILTERS: Record<string, (r: HomeRestaurant) => boolean> = {
  "Rated 4.3 or more": (r) => r.rating >= 4.3,
  "Under 30 minutes": (r) => r.eta_minutes < 30,
  "Something under ₹100": (r) => r.from_price !== null && r.from_price < 100,
  "Open now": (r) => r.is_open,
};

export function HomePage({ me, shop }: { me: Me; shop: Shop }) {
  const [home, setHome] = useState<Home>();
  const [error, setError] = useState("");
  const [params, setParams] = useSearchParams();
  const query = params.get("q") ?? "";
  const cuisine = params.get("cuisine") ?? "";
  const [draft, setDraft] = useState(query);
  const [on, setOn] = useState<string[]>([]);
  const list = useRef<HTMLElement>(null);
  const go = useNavigate();
  useEffect(() => void api<Home>("/api/home").then(setHome, (e: Error) => setError(e.message)), []);
  useEffect(() => setDraft(query), [query]);

  const cuisines = useMemo(
    () => [...new Set(home?.restaurants.map((r) => r.cuisine))].sort((a, b) => order(a) - order(b) || a.localeCompare(b)),
    [home],
  );
  const shown = home?.restaurants.filter((r) => (!cuisine || r.cuisine === cuisine) && on.every((name) => FILTERS[name](r)));

  function search(event: FormEvent) {
    event.preventDefault();
    setParams(draft.trim() ? { q: draft.trim() } : {});
  }
  function choose(name: string) {
    setParams(name === cuisine ? {} : { cuisine: name }, { preventScrollReset: true });
    list.current?.scrollIntoView({ block: "start", behavior: "smooth" });
  }

  return (
    <div className="home">
      <section className="banner">
        <div>
          <h1>Hungry, {me.name}? Order it, or just say it.</h1>
          <form onSubmit={search} role="search">
            <input
              type="search"
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder="Chicken biryani, pizza, momos"
              aria-label="Search dishes, cuisines and restaurants"
              maxLength={100}
            />
            <button className="dark">Search</button>
          </form>
        </div>
        <button className="talk" onClick={() => go("/genie", { state: { listen: true } })}>
          <GenieFace />
          <span>Talk to Genie</span>
        </button>
      </section>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {query ? (
        <Results query={query} shop={shop} />
      ) : (
        <>
          <section aria-labelledby="cuisines">
            <h2 id="cuisines">What's on your mind?</h2>
            <ul className="cuisines">
              {cuisines.map((name) => (
                <li key={name}>
                  <button onClick={() => choose(name)} aria-pressed={name === cuisine}>
                    <FoodArt name={FACE[name] ?? name} />
                    {name}
                  </button>
                </li>
              ))}
            </ul>
          </section>
          {!cuisine && home && home.popular.length > 0 && (
            <section aria-labelledby="popular">
              <h2 id="popular">Top-rated dishes you can eat</h2>
              <ul className="dishes row">
                {home.popular.map((dish) => (
                  <DishCard key={dish.id} dish={dish} shop={shop} />
                ))}
              </ul>
            </section>
          )}
          <section aria-labelledby="nearby" ref={list}>
            <h2 id="nearby">
              {cuisine ? `${cuisine} near you` : "Restaurants near you"}
            </h2>
            <div className="chips filters">
              {cuisine && (
                <button onClick={() => setParams({})} aria-label={`Stop showing only ${cuisine}`}>
                  {cuisine} ✕
                </button>
              )}
              {Object.keys(FILTERS).map((name) => (
                <button key={name} aria-pressed={on.includes(name)} onClick={() => setOn(on.includes(name) ? on.filter((f) => f !== name) : [...on, name])}>
                  {name}
                </button>
              ))}
            </div>
            {!home && !error && <p className="muted">Finding restaurants near {me.address}</p>}
            {shown?.length === 0 && <p>No restaurant fits all of that. Take a filter off.</p>}
            <ul className="places">
              {shown?.map((r) => (
                <li key={r.id}>
                  <RestaurantCard restaurant={r} />
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}

function RestaurantCard({ restaurant: r }: { restaurant: HomeRestaurant }) {
  return (
    <Link to={`/restaurant/${r.id}`} className={`place ${r.is_open ? "" : "closed"}`}>
      <span className="pictures">
        {r.dishes.slice(0, 2).map((name) => (
          <FoodArt key={name} name={name} />
        ))}
        {r.from_price !== null && <b>From ₹{r.from_price}</b>}
      </span>
      <strong>{r.name}</strong>
      <span className="facts">
        <Stars rating={r.rating} /> {r.is_open ? `${r.eta_minutes} minutes` : "Closed now"}, {r.distance_km} km
      </span>
      <small>
        {r.cuisine}: {r.dishes.slice(0, 3).join(", ")}
      </small>
      {r.safe_dishes === 0 && <small className="warn">Nothing here fits your diet and allergies</small>}
    </Link>
  );
}

function leftOut(blocked: SearchResult["blocked"]): string {
  const reasons = [...new Set(blocked.map((b) => b.reason))];
  return reasons.map((why) => `${blocked.filter((b) => b.reason === why).map((b) => b.name).join(", ")} (each ${why})`).join("; ");
}

function Results({ query, shop }: { query: string; shop: Shop }) {
  const [found, setFound] = useState<SearchResult>();
  const [error, setError] = useState("");
  const go = useNavigate();
  useEffect(() => {
    let current = true; // A slow answer to an older search must not replace a newer one.
    setFound(undefined);
    setError("");
    api<SearchResult>(`/api/restaurants?q=${encodeURIComponent(query)}`).then(
      (result) => current && setFound(result),
      (e: Error) => current && setError(e.message),
    );
    return () => void (current = false);
  }, [query]);
  if (error) return <p className="error" role="alert">{error}</p>;
  if (!found) return <p className="muted">Searching</p>;
  // Each restaurant's best match first, then each one's second, so one place doesn't fill the page.
  const dishes: Dish[] = [0, 1, 2].flatMap((place) =>
    found.restaurants.filter((r) => r.dishes[place]).map((r) => ({
      ...r.dishes[place], restaurant_id: r.id, restaurant_name: r.name, cuisine: r.cuisine,
    })),
  );
  return (
    <section aria-labelledby="results">
      <h2 id="results">{found.exact_match ? `“${query}” near you` : `Nothing safe and open matches “${query}”`}</h2>
      {found.blocked.length > 0 && (
        <p className="notice">
          Left out for you: {leftOut(found.blocked)}. If that's wrong,{" "}
          <Link to="/profile">change your food profile</Link>.
        </p>
      )}
      {!found.exact_match && dishes.length > 0 && <p>These come closest.</p>}
      <p>
        <button onClick={() => go("/genie", { state: { say: query } })}>Ask Genie to choose</button>
      </p>
      <ul className="dishes">
        {dishes.map((dish) => (
          <DishCard key={dish.id} dish={dish} shop={shop} />
        ))}
      </ul>
    </section>
  );
}
