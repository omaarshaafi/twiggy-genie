/** Small pieces used on more than one page. */
import type { ReactNode } from "react";
import type { Cart, Dish, Order, Status, VegType } from "./api";
import { FoodArt } from "./FoodArt";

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

export const Stars = ({ rating }: { rating: number }) => (
  <span className="stars" aria-label={`Rated ${rating}`}>
    ★ {rating.toFixed(1)}
  </span>
);

/** What the shopping pages need from the app: how many of a dish are in the cart, and how to change that. */
export interface Shop {
  quantityOf: (dishId: string) => number;
  setQuantity: (dish: { id: string; name: string }, quantity: number) => void;
}

export function Stepper({ name, quantity, onChange }: { name: string; quantity: number; onChange: (quantity: number) => void }) {
  return (
    <span className="stepper">
      <button onClick={() => onChange(quantity - 1)} aria-label={`One less ${name}`}>
        −
      </button>
      <span aria-label={`Quantity ${quantity}`}>{quantity}</span>
      <button onClick={() => onChange(quantity + 1)} aria-label={`One more ${name}`}>
        +
      </button>
    </span>
  );
}

interface DishCardProps {
  dish: Dish;
  shop: Shop;
  blocked?: string;
  hidePlace?: boolean;
}

export function DishCard({ dish, shop, blocked, hidePlace }: DishCardProps) {
  const quantity = shop.quantityOf(dish.id);
  return (
    <li className={`dish-card ${blocked ? "blocked" : ""}`}>
      <div className="picture">
        <FoodArt name={dish.name} />
        {!blocked &&
          (quantity > 0 ? (
            <Stepper name={dish.name} quantity={quantity} onChange={(n) => shop.setQuantity(dish, n)} />
          ) : (
            <button className="add" onClick={() => shop.setQuantity(dish, 1)} aria-label={`Add ${dish.name}`}>
              Add
            </button>
          ))}
      </div>
      <strong>
        <VegMark type={dish.veg_type} /> {dish.name}
      </strong>
      <span className="facts">
        <b>{rupees(dish.price)}</b> <Stars rating={dish.rating} /> {dish.eta_minutes} minutes
      </span>
      <small>
        {!hidePlace && <>{dish.restaurant_name}. </>}
        {dish.spice_level > 0 ? `Spice ${dish.spice_level} of 5. ` : "Not spicy. "}
        {dish.allergens.length > 0 && `Has ${dish.allergens.map(allergenName).join(", ")}.`}
      </small>
      {blocked && <small className="warn">{blocked}</small>}
    </li>
  );
}

/** The kitchen ticket. It shows the cart, and with `onChange` the quantities can be edited. */
interface TicketProps {
  cart: Cart;
  onChange?: (dishId: string, quantity: number) => void;
  children?: ReactNode;
}

export function Ticket({ cart, onChange, children }: TicketProps) {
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
              <Stepper name={line.name} quantity={line.quantity} onChange={(n) => onChange(line.dish_id, n)} />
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
      {children}
    </section>
  );
}
