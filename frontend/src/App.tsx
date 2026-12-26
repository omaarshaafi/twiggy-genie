import { useCallback, useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes, useLocation, useNavigate } from "react-router";
import { api, ApiError, type Cart, type Me, type Order } from "./api";
import { GenieFace } from "./GenieFace";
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
  useEffect(() => {
    api<Me>("/api/me").then(setMe, () => setMe(null));
  }, []);
  if (me === undefined) return <p className="loading">Opening Genie. The first visit in a while can take a minute.</p>;
  if (me === null) return <WelcomePage onSignedIn={setMe} />;
  return <SignedIn key={me.email} me={me} setMe={setMe} />;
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

  async function changeQuantity(dishId: string, quantity: number, name = "", replaceCart = false) {
    try {
      setCart(await api<Cart>(`/api/cart/items/${dishId}`, "PUT", { quantity, replace_cart: replaceCart }));
      setError("");
      setClash(null);
    } catch (e) {
      if (e instanceof ApiError && e.code === "DIFFERENT_RESTAURANT") setClash({ id: dishId, name, quantity });
      else setError((e as Error).message);
    }
  }
  const shop: Shop = {
    quantityOf: (id) => cart?.items.find((line) => line.dish_id === id)?.quantity ?? 0,
    setQuantity: (dish, quantity) => void changeQuantity(dish.id, quantity, dish.name),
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
          <Route path="/" element={<HomePage me={me} shop={shop} />} />
          <Route path="/restaurant/:id" element={<RestaurantPage shop={shop} />} />
          <Route path="/genie" element={<ChatPage me={me} orders={orders} setCart={setCart} refresh={refresh} />} />
          <Route path="/orders" element={<OrdersPage orders={orders} refresh={refresh} />} />
          <Route path="/profile" element={<ProfilePage me={me} setMe={setMe} refresh={refresh} />} />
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
