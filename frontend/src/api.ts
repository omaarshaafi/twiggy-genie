/** Everything the web app asks the server for. */

export type VegType = "veg" | "egg" | "nonveg";
export type Status = "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";

export interface Me {
  name: string;
  email: string;
  diet: string;
  allergens: string[];
  budget: number;
  city: string;
  address: string;
  current_location: boolean;
}

export interface CartLine {
  dish_id: string;
  name: string;
  veg_type: VegType;
  quantity: number;
  price: number;
  line_total: number;
}

export interface Cart {
  restaurant_name: string | null;
  items: CartLine[];
  total: number;
  eta_minutes: number | null;
  budget: number;
  over_budget: boolean;
}

export interface Order {
  order_id: string;
  status: Status;
  restaurant_name: string;
  items: CartLine[];
  total: number;
  deliver_to: string;
  placed_at: string;
  minutes_left: number;
  can_cancel: boolean;
}

interface DishFacts {
  id: string;
  name: string;
  price: number;
  veg_type: VegType;
  spice_level: number;
  allergens: string[];
  rating: number;
  eta_minutes: number;
}

export interface Dish extends DishFacts {
  restaurant_id: string;
  restaurant_name: string;
  cuisine: string;
}

export interface Restaurant {
  id: string;
  name: string;
  cuisine: string;
  rating: number;
  is_open: boolean;
  open_hours: string;
  distance_km: number;
}

export interface HomeRestaurant extends Restaurant {
  eta_minutes: number;
  from_price: number | null;
  dishes: string[];
  safe_dishes: number;
}

export interface HomeCuisine {
  name: string;
  group: "India" | "World" | "More";
  dish: string;
}

export interface Home {
  cuisines: HomeCuisine[];
  restaurants: HomeRestaurant[];
  popular: Dish[];
}

export interface Menu {
  restaurant: Restaurant;
  dishes: (DishFacts & { allowed: boolean; blocked_reason: string | null })[];
}

export interface SearchResult {
  exact_match: boolean;
  restaurants: (Restaurant & { dishes: DishFacts[] })[];
  blocked: { name: string; reason: string }[];
}

export interface DishOption {
  id: string;
  name: string;
  restaurant: string;
  price: number;
  veg_type: VegType;
  spice_level: number;
  rating: number;
  eta_minutes: number;
}

export interface Preview {
  cart: Cart;
  deliver_to: string;
  second: boolean;
  large: boolean;
}

export interface Step {
  id: number;
  tool: string;
  args: Record<string, unknown>;
  status: "running" | "ok" | "refused";
  result: string;
}

export interface Stats {
  brain: string;
  ms: number;
  tool_calls: number;
}

export interface Message {
  role: "user" | "genie";
  text: string;
  trace?: Step[];
  options?: DishOption[];
  choices?: string[];
  preview?: Preview;
  order?: Order;
  stats?: Stats;
}

export interface Options {
  diets: string[];
  allergens: string[];
  cities: Record<string, string[]>;
  /** False on a free host, where accounts go when the server restarts. */
  accounts_last: boolean;
}

export interface Persona {
  id: string;
  name: string;
  diet: string;
  allergens: string[];
  city: string;
  try: string;
}

export interface ProfileForm {
  name: string;
  diet: string;
  allergens: string[];
  budget: number;
  city: string;
  area: string;
  street: string;
  keep_location?: boolean;
}

/** FastAPI sends a sentence for our own errors, and a list for fields that fail validation. */
function readError(body: { detail?: unknown }): string {
  if (typeof body.detail === "string") return body.detail;
  if (Array.isArray(body.detail)) {
    return body.detail.map((d) => `${String(d.loc?.at(-1) ?? "").replace("_", " ")}: ${d.msg}`).join(". ");
  }
  return "The server couldn't do that. Try again.";
}

/** `code` is the server's name for the problem, such as DIFFERENT_RESTAURANT. */
export class ApiError extends Error {
  constructor(message: string, readonly code?: string) {
    super(message);
  }
}

/** Fired when the server refuses a request because it doesn't know this visitor. */
export const SIGNED_OUT = "twiggy-signed-out";

async function request(path: string, method: string, body?: unknown): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    if (response.status === 401 && path !== "/api/me" && !path.startsWith("/api/auth/")) window.dispatchEvent(new Event(SIGNED_OUT));
    if (response.status >= 500) throw new Error("The server is waking up or busy. Try again in a few seconds.");
    throw new ApiError(readError(problem), problem.code);
  }
  return response;
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const response = await request(path, method, body);
  return response.status === 204 ? (undefined as T) : response.json();
}

export type ChatEvent =
  | { type: "heard"; heard: string }
  | { type: "text"; text: string }
  | { type: "tool"; step: Step }
  | { type: "options"; options: DishOption[] }
  | { type: "choices"; choices: string[] }
  | { type: "preview"; preview: Preview }
  | { type: "order"; order: Order }
  | { type: "stats"; stats: Stats }
  | { type: "cart"; cart: Cart | null }
  | { type: "done" };

/** Send one message to Genie and hand over each event as it arrives. `guesses` is for speech: see voice.ts. */
export async function chat(message: string, guesses: string[], onEvent: (event: ChatEvent) => void): Promise<void> {
  const response = await request("/api/chat", "POST", {
    message: message.slice(0, 600),
    guesses: guesses.map((guess) => guess.slice(0, 600)),
  });
  const reader = response.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) return;
    buffer += value;
    const parts = buffer.split("\n\n");
    buffer = parts.pop()!; // The last part may be half an event.
    for (const part of parts) onEvent(JSON.parse(part.slice("data: ".length)));
  }
}
