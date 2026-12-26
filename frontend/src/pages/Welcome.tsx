import { type FormEvent, useEffect, useState } from "react";
import { api, type Me, type Options, type Persona } from "../api";
import { NEW_PROFILE, ProfileFields } from "../ProfileFields";
import { FoodArt } from "../FoodArt";
import { GenieFace } from "../GenieFace";
import { allergenName, DIET_NAMES } from "../ui";

export function WelcomePage({ notice, onSignedIn }: { notice: string; onSignedIn: (me: Me) => void }) {
  const [mode, setMode] = useState<"login" | "signup">("signup");
  const [personas, setPersonas] = useState<Persona[]>([]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [profile, setProfile] = useState(NEW_PROFILE);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [failed, setFailed] = useState<"demo" | "form">("form"); // Where to show the error
  const [accountsLast, setAccountsLast] = useState(true);
  useEffect(() => {
    api<Persona[]>("/api/demo-profiles").then(setPersonas, () => {});
    api<Options>("/api/options").then((options) => setAccountsLast(options.accounts_last), () => {});
  }, []);

  async function enter(path: string, body: unknown) {
    setBusy(true);
    setError("");
    try {
      onSignedIn(await api<Me>(path, "POST", body));
    } catch (e) {
      setError((e as Error).message);
      setFailed(path.endsWith("/demo") ? "demo" : "form");
      setBusy(false);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void enter(`/api/auth/${mode}`, mode === "login" ? { email, password } : { email, password, ...profile });
  }

  return (
    <div className="welcome">
      <section className="hero">
        <p className="brand">
          Twiggy <span>Genie</span>
        </p>
        <h1>Say what you feel like eating. Genie orders it.</h1>
        <p className="quote">“Something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian”</p>
        <GenieFace />
        <div className="spread">
          {["Chicken Biryani", "Masala Dosa", "Farmhouse Pizza", "Gulab Jamun"].map((name) => (
            <FoodArt key={name} name={name} />
          ))}
        </div>
      </section>
      <main className="page">
        {notice && <p className="notice" role="status">{notice}</p>}
        <h2>Try it now</h2>
        <p>Start as one of these people. You get your own private copy, with no sign-up.</p>
        <ul className="personas">
          {personas.map((p) => (
            <li key={p.id}>
              <button disabled={busy} onClick={() => enter("/api/auth/demo", { persona: p.id })}>
                <strong>{p.name}</strong>
                <span>
                  {DIET_NAMES[p.diet] === "Everything" ? "Eats everything" : DIET_NAMES[p.diet]}
                  {p.allergens.length > 0 && `, no ${p.allergens.map(allergenName).join(", ")}`}, in {p.city}
                </span>
              </button>
            </li>
          ))}
        </ul>
        {error && failed === "demo" && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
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
          {!accountsLast && (
            <p className="muted">
              This demo runs on a free server that forgets accounts when it restarts. If yours is gone, make it again, or start as one
              of the people above.
            </p>
          )}
          {error && failed === "form" && (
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
