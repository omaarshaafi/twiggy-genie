/** Small pieces used on more than one page. */
import type { Cart, Order, Status, VegType } from "./api";

export const rupees = (amount: number) => `₹${amount.toLocaleString("en-IN")}`;

export const DIET_NAMES: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  nonveg: "Everything",
};

export const allergenName = (tag: string) => tag.replace("_", " ");

const VEG_LABEL: Record<VegType, string> = { veg: "Vegetarian", egg: "Contains egg", nonveg: "Non-vegetarian" };

/** The mark every food label in India carries. The shape differs too, so it doesn't rely on colour. */
export function VegMark({ type }: { type: VegType }) {
  return (
    <svg className={`vegmark ${type}`} viewBox="0 0 16 16" role="img" aria-label={VEG_LABEL[type]}>
      <rect x="1" y="1" width="14" height="14" rx="2" fill="none" stroke="currentColor" strokeWidth="1.6" />
      {type === "nonveg" ? (
        <path d="M8 4.2 12.2 11.6H3.8z" fill="currentColor" />
      ) : (
        <circle cx="8" cy="8" r="3.4" fill="currentColor" />
      )}
    </svg>
  );
}

const STEPS: [Status, string][] = [
  ["PLACED", "Placed"],
  ["ACCEPTED", "Accepted"],
  ["PREPARING", "Cooking"],
  ["OUT_FOR_DELIVERY", "On the way"],
  ["DELIVERED", "Delivered"],
];

export const isActive = (order: Order) => order.status !== "DELIVERED" && order.status !== "CANCELLED";

export function Progress({ order }: { order: Order }) {
  if (order.status === "CANCELLED") return <p className="cancelled">Cancelled</p>;
  const now = STEPS.findIndex(([status]) => status === order.status);
  return (
    <ol className="progress" aria-label={`Order is ${STEPS[now][1].toLowerCase()}`}>
      {STEPS.map(([status, label], i) => (
        <li key={status} className={i <= now ? "reached" : ""} aria-current={i === now ? "step" : undefined}>
          {label}
        </li>
      ))}
    </ol>
  );
}

/** The kitchen ticket. It shows the cart, and with `onChange` the quantities can be edited. */
export function Ticket({ cart, onChange }: { cart: Cart; onChange?: (dishId: string, quantity: number) => void }) {
  return (
    <section className="ticket" aria-label="Your cart">
      <h2>{cart.restaurant_name}</h2>
      <ul>
        {cart.items.map((line) => (
          <li key={line.dish_id}>
            <VegMark type={line.veg_type} />
            <span className="dish">
              {line.name}
              <small>{rupees(line.price)} each</small>
            </span>
            {onChange ? (
              <span className="stepper">
                <button onClick={() => onChange(line.dish_id, line.quantity - 1)} aria-label={`One less ${line.name}`}>
                  −
                </button>
                <span aria-label={`Quantity ${line.quantity}`}>{line.quantity}</span>
                <button onClick={() => onChange(line.dish_id, line.quantity + 1)} aria-label={`One more ${line.name}`}>
                  +
                </button>
              </span>
            ) : (
              <span className="count">× {line.quantity}</span>
            )}
            <span className="amount">{rupees(line.line_total)}</span>
          </li>
        ))}
      </ul>
      <p className="total">
        <span>Total</span>
        <strong>{rupees(cart.total)}</strong>
      </p>
      <p className="ticket-note">
        About {cart.eta_minutes} minutes to your door.
        {cart.over_budget && <b> Over your usual {rupees(cart.budget)}.</b>}
      </p>
    </section>
  );
}
