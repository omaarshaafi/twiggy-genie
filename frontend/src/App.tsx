import { useCallback, useEffect, useState } from "react";
import { Navigate, NavLink, Route, Routes, useLocation } from "react-router";
import { api, type Cart, type Me, type Order } from "./api";
import { ChatPage } from "./pages/Chat";
import { ConnectPage } from "./pages/Connect";
import { OrdersPage } from "./pages/Orders";
import { ProfilePage } from "./pages/Profile";
import { WelcomePage } from "./pages/Welcome";
import { isActive, Progress, rupees, Ticket } from "./ui";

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
  const { pathname } = useLocation();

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

  async function changeQuantity(dishId: string, quantity: number) {
    try {
      setCart(await api<Cart>(`/api/cart/items/${dishId}`, "PUT", { quantity }));
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  async function logOut() {
    await api("/api/auth/logout", "POST").catch(() => {});
    setMe(null);
  }

  const active = orders.filter(isActive);
  const count = cart?.items.reduce((sum, line) => sum + line.quantity, 0) ?? 0;
  return (
    <div className={`shell ${trayOpen ? "tray-open" : ""}`}>
      <header>
        <NavLink to="/" className="brand">
          Genie <span>by Twiggy</span>
        </NavLink>
        <nav aria-label="Main">
          <NavLink to="/" end>
            Chat
          </NavLink>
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
          <Route path="/" element={<ChatPage me={me} orders={orders} setCart={setCart} refresh={refresh} />} />
          <Route path="/orders" element={<OrdersPage orders={orders} refresh={refresh} />} />
          <Route path="/profile" element={<ProfilePage me={me} setMe={setMe} refresh={refresh} />} />
          <Route path="/connect" element={<ConnectPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
      <aside className="leaf" id="tray" aria-label="Cart and live orders">
        {count > 0 && <Ticket cart={cart!} onChange={changeQuantity} />}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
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
