import { type FormEvent, useEffect, useState } from "react";
import { api, type Cart, type Me, type Persona } from "../api";
import { NEW_PROFILE, ProfileFields } from "../ProfileFields";
import { allergenName, DIET_NAMES, Ticket } from "../ui";

// What Genie really answers to the sentence beside it, for a vegetarian in Bengaluru.
const SAMPLE: Cart = {
  restaurant_name: "Sweet Corner 85",
  items: [
    { dish_id: "D2114", name: "Mysore Masala Dosa (Regular)", veg_type: "veg", quantity: 1, price: 272, line_total: 272 },
  ],
  total: 272,
  eta_minutes: 23,
  budget: 400,
  over_budget: false,
};

export function WelcomePage({ onSignedIn }: { onSignedIn: (me: Me) => void }) {
  const [mode, setMode] = useState<"login" | "signup">("signup");
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [profile, setProfile] = useState(NEW_PROFILE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => void api<Persona[]>("/api/demo-profiles").then(setPersonas, () => {}), []);

  async function enter(path: string, body: unknown) {
    setBusy(true);
    try {
      onSignedIn(await api<Me>(path, "POST", body));
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void enter(`/api/auth/${mode}`, mode === "login" ? { email, password } : { email, password, ...profile });
  }

  return (
    <div className="welcome">
      <section className="leaf hero">
        <p className="brand">
          Genie <span>by Twiggy</span>
        </p>
        <h1>Say what you feel like eating. Genie orders it, safely.</h1>
        <p className="quote">“Something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian”</p>
        <Ticket cart={SAMPLE} />
      </section>
      <main className="page">
        <h2>Try it now</h2>
        <p>Start as one of these people. You get your own private copy, with no sign-up.</p>
        <ul className="personas">
          {personas.map((p) => (
            <li key={p.id}>
              <button disabled={busy} onClick={() => enter("/api/auth/demo", { persona: p.id })}>
                <strong>{p.name}</strong>
                <span>
                  {DIET_NAMES[p.diet] === "Everything" ? "Eats everything" : DIET_NAMES[p.diet]}, no{" "}
                  {p.allergens.map(allergenName).join(", ")}, in {p.city}
                </span>
              </button>
            </li>
          ))}
        </ul>
        <h2>{mode === "login" ? "Log in" : "Or make your own profile"}</h2>
        <form className="form" onSubmit={submit}>
          <div className="pair">
            <label>
              Email
              <input type="email" required autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label>
              Password{mode === "signup" && ", 8 characters or more"}
              <input
                type="password"
                required
                minLength={mode === "signup" ? 8 : undefined}
                autoComplete={mode === "signup" ? "new-password" : "current-password"}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
          </div>
          {mode === "signup" && <ProfileFields value={profile} onChange={setProfile} />}
          {error && (
            <p className="error" role="alert">
              {error}
            </p>
          )}
          <button className="primary" disabled={busy}>
            {mode === "login" ? "Log in" : "Create account"}
          </button>
          <button type="button" className="link" onClick={() => { setMode(mode === "login" ? "signup" : "login"); setError(""); }}>
            {mode === "login" ? "I need an account" : "I already have an account"}
          </button>
        </form>
      </main>
    </div>
  );
}
