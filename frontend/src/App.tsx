import { useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { api, ApiError, type Cart, type Me, type Order, SIGNED_OUT } from "./api";
import { GenieFace } from "./GenieFace";
import { useCurrentLocation } from "./location";
import { ChatPage } from "./pages/Chat";
import { ConnectPage } from "./pages/Connect";
import { HomePage } from "./pages/Home";
import { OrdersPage } from "./pages/Orders";
import { ProfilePage } from "./pages/Profile";
import { RestaurantPage } from "./pages/Restaurant";
import { WelcomePage } from "./pages/Welcome";
import { isActive, Progress, rupees, type Shop, Ticket } from "./ui";

export function App() {
  // undefined while we find out, null when signed out
  const [me, setMe] = useState<Me | null>();
  const [notice, setNotice] = useState("");
  const signedIn = useRef(false);
  signedIn.current = Boolean(me);
  useEffect(() => {
    // Ask again before signing anyone out: the refusal may be a late answer to someone who has since signed in.
    const check = () => {
      if (!signedIn.current) return;
      api<Me>("/api/me").catch((e: Error) => {
        if (!(e instanceof ApiError)) return; // The server can't be reached, which says nothing about the session.
        setNotice("You were signed out, most likely because the server restarted. Start again below.");
        setMe(null);
      });
    };
    window.addEventListener(SIGNED_OUT, check);
    api<Me>("/api/me").then(setMe, () => setMe(null));
    return () => window.removeEventListener(SIGNED_OUT, check);
  }, []);
  if (me === undefined) return <p className="loading">Opening Genie. The first visit in a while can take a minute.</p>;
  if (me === null) return <WelcomePage notice={notice} onSignedIn={(user) => { setNotice(""); setMe(user); }} />;
  return <SignedIn key={me.email} me={me} setMe={setMe} />;
}

/** The cart as it will be once the server agrees. */
function withQuantity(cart: Cart, dishId: string, quantity: number): Cart {
  const items = cart.items
    .map((line) => (line.dish_id === dishId ? { ...line, quantity, line_total: line.price * quantity } : line))
    .filter((line) => line.quantity > 0);
  return { ...cart, items, total: items.reduce((sum, line) => sum + line.line_total, 0) };
}

function SignedIn({ me, setMe }: { me: Me; setMe: (me: Me | null) => void }) {
  const [cart, setCart] = useState<Cart | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);
  const [trayOpen, setTrayOpen] = useState(false);
  const [error, setError] = useState("");
  // A dish from a second restaurant, waiting for the user to say whether to start a new cart.
  const [clash, setClash] = useState<{ id: string; name: string; quantity: number } | null>(null);
  const { pathname } = useLocation();
  const go = useNavigate();

  const refresh = useCallback(async () => {
    const [newCart, newOrders] = await Promise.all([api<Cart>("/api/cart"), api<Order[]>("/api/orders")]);
    setCart(newCart);
    setOrders(newOrders);
  }, []);
  useEffect(() => void refresh().catch((e: Error) => setError(e.message)), [refresh]);
  useEffect(() => setTrayOpen(false), [pathname]);

  // Follow an order while it is on its way.
  const moving = orders.some(isActive);
  useEffect(() => {
    if (!moving) return;
    const timer = setInterval(() => api<Order[]>("/api/orders").then(setOrders, () => {}), 5000);
    return () => clearInterval(timer);
  }, [moving]);

  const moved = useCallback(async (user: Me) => {
    setMe(user);
    await refresh();
  }, [setMe, refresh]);
  const location = useCurrentLocation(me, moved);

  // Quick taps are sent one after another, in order. The screen changes at once, and the last answer settles it.
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const latest = useRef(0);
  function changeQuantity(dishId: string, quantity: number, name = "", replaceCart = false) {
    const mine = ++latest.current;
    setCart((now) => now && withQuantity(now, dishId, quantity));
    queue.current = queue.current.then(async () => {
      try {
        const saved = await api<Cart>(`/api/cart/items/${dishId}`, "PUT", { quantity, replace_cart: replaceCart });
        if (mine === latest.current) setCart(saved);
        setError("");
        setClash(null);
      } catch (e) {
        if (e instanceof ApiError && e.code === "DIFFERENT_RESTAURANT") setClash({ id: dishId, name, quantity });
        else setError((e as Error).message);
        await refresh().catch(() => {}); // Show what the server really has.
      }
    });
  }
  const shop: Shop = {
    quantityOf: (id) => cart?.items.find((line) => line.dish_id === id)?.quantity ?? 0,
    setQuantity: (dish, quantity) => changeQuantity(dish.id, quantity, dish.name),
  };

  async function logOut() {
    await api("/api/auth/logout", "POST").catch(() => {});
    setMe(null);
  }

  const active = orders.filter(isActive);
  const count = cart?.items.reduce((sum, line) => sum + line.quantity, 0) ?? 0;
  const chatting = pathname === "/genie";
  const hasTray = chatting || count > 0 || active.length > 0;
  return (
    <div className={`shell ${trayOpen ? "tray-open" : ""} ${hasTray ? "has-tray" : ""}`}>
      <header>
        <Link to="/" className="brand">
          Twiggy <span>Genie</span>
        </Link>
        <Link to="/profile" className="address">
          <small>Delivering to</small>
          {me.address}, {me.city}
        </Link>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Home
          </NavLink>
          <NavLink to="/genie">Genie</NavLink>
          <NavLink to="/orders">Orders</NavLink>
          <NavLink to="/profile">Profile</NavLink>
          <NavLink to="/connect">Connect</NavLink>
          <button className="link" onClick={logOut}>
            Log out
          </button>
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<HomePage key={`${me.address} ${me.city}`} me={me} shop={shop} location={location} />} />
          <Route path="/restaurant/:id" element={<RestaurantPage shop={shop} />} />
          <Route path="/genie" element={<ChatPage me={me} orders={orders} setCart={setCart} refresh={refresh} />} />
          <Route path="/orders" element={<OrdersPage orders={orders} refresh={refresh} />} />
          <Route path="/profile" element={<ProfilePage me={me} setMe={setMe} refresh={refresh} location={location} />} />
          <Route path="/connect" element={<ConnectPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <aside id="tray" aria-label="Cart and live orders">
        {count > 0 && (
          <Ticket cart={cart!} onChange={changeQuantity}>
            <button className="primary" onClick={() => go("/genie", { state: { say: "checkout" } })}>
              Check and order
            </button>
          </Ticket>
        )}
        {active.map((order) => (
          <section key={order.order_id} className="tracking" aria-live="polite">
            <h2>{order.restaurant_name}</h2>
            <p>
              Order {order.order_id}, about {order.minutes_left} minutes left
            </p>
            <Progress order={order} />
          </section>
        ))}
        {count === 0 && active.length === 0 && (
          <p className="empty">Your cart is empty. Tell Genie what you feel like eating and the ticket prints here.</p>
        )}
      </aside>
      {!chatting && (
        <Link to="/genie" className="genie-button" aria-label="Chat with Genie">
          <GenieFace />
        </Link>
      )}
      {(clash || error) && (
        <div className="toast" role="alert">
          {clash ? (
            <>
              <p>
                Your cart has food from {cart?.restaurant_name}, and one order comes from one restaurant. Start a new cart with {clash.name}?
              </p>
              <button className="primary" onClick={() => changeQuantity(clash.id, clash.quantity, clash.name, true)}>
                Start a new cart
              </button>
              <button onClick={() => setClash(null)}>Keep my cart</button>
            </>
          ) : (
            <>
              <p>{error}</p>
              <button onClick={() => setError("")}>Close</button>
            </>
          )}
        </div>
      )}
      {(count > 0 || active.length > 0 || trayOpen) && (
        <button className="tray-toggle" onClick={() => setTrayOpen(!trayOpen)} aria-expanded={trayOpen} aria-controls="tray">
          {trayOpen
            ? "Close"
            : count > 0
              ? `Cart: ${count} item${count === 1 ? "" : "s"}, ${rupees(cart!.total)}`
              : `Order on its way, ${active[0].minutes_left} minutes left`}
        </button>
      )}
    </div>
  );
}
