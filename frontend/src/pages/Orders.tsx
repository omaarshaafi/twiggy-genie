import { useState } from "react";
import { Link } from "react-router";
import { api, type Order } from "../api";
import { Progress, rupees, VegMark } from "../ui";

export function OrdersPage({ orders, refresh }: { orders: Order[]; refresh: () => Promise<void> }) {
  const [error, setError] = useState("");

  async function cancel(id: string) {
    try {
      await api(`/api/orders/${id}/cancel`, "POST");
      setError("");
    } catch (e) {
      setError((e as Error).message);
    }
    await refresh();
  }

  return (
    <div className="page">
      <h1>Your orders</h1>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {orders.length === 0 && (
        <p>
          Nothing yet. <Link to="/genie">Ask Genie for something to eat.</Link>
        </p>
      )}
      {orders.map((order) => (
        <article key={order.order_id} className="order">
          <h2>{order.restaurant_name}</h2>
          <p className="muted">
            {order.order_id}, placed {new Date(order.placed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}
          </p>
          <Progress order={order} />
          <ul className="lines">
            {order.items.map((line) => (
              <li key={line.dish_id}>
                <VegMark type={line.veg_type} />
                <span>
                  {line.quantity} × {line.name}
                </span>
                <span>{rupees(line.line_total)}</span>
              </li>
            ))}
          </ul>
          <p>
            <strong>{rupees(order.total)}</strong> to {order.deliver_to}
          </p>
          {order.can_cancel && <button onClick={() => cancel(order.order_id)}>Cancel order</button>}
        </article>
      ))}
      {orders.length > 0 && (
        <p className="muted">Deliveries are simulated and run six times faster than real life. No food or money moves.</p>
      )}
    </div>
  );
}
