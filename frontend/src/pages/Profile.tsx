import { type FormEvent, useEffect, useState } from "react";
import { api, type Me, type ProfileForm } from "../api";
import type { useCurrentLocation } from "../location";
import { NEW_PROFILE, ProfileFields } from "../ProfileFields";

interface Props {
  me: Me;
  setMe: (me: Me) => void;
  refresh: () => Promise<void>;
  location: ReturnType<typeof useCurrentLocation>;
}

const HERE = "Current location";

/** The address is "street, area", or "street, Current location, area". */
function toForm(me: Me): ProfileForm {
  const { name, diet, allergens, budget } = me;
  if (me.current_location) {
    const street = me.address.slice(0, me.address.indexOf(HERE)).replace(/, $/, "");
    return { name, diet, allergens, budget, street, city: NEW_PROFILE.city, area: NEW_PROFILE.area, keep_location: true };
  }
  const parts = me.address.split(", ");
  return { name, diet, allergens, budget, city: me.city, area: parts.at(-1)!, street: parts.slice(0, -1).join(", ") };
}

export function ProfilePage({ me, setMe, refresh, location }: Props) {
  const [form, setForm] = useState(() => toForm(me));
  useEffect(() => setForm(toForm(me)), [me]); // Saving, or finding the current location, changes it.
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  async function save(event: FormEvent) {
    event.preventDefault();
    try {
      setMe(await api<Me>("/api/me", "PUT", form));
      await refresh();
      setNote("Saved.");
      setError("");
    } catch (e) {
      setNote("");
      setError((e as Error).message);
    }
  }

  return (
    <div className="page">
      <h1>Your food profile</h1>
      <p>
        Genie and every connected assistant must keep to this. A dish that breaks it can't enter your cart. Changing your diet,
        allergies or city empties the cart.
      </p>
      <p>
        <button onClick={location.find} disabled={location.finding}>
          {location.finding ? "Finding you" : me.current_location ? "Update my current location" : "Use my current location"}
        </button>
      </p>
      {location.problem && (
        <p className="error" role="alert">
          {location.problem}
        </p>
      )}
      <form className="form" onSubmit={save}>
        <ProfileFields value={form} onChange={(value) => { setForm(value); setNote(""); }} />
        <button className="primary">Save profile</button>
        {note && <p role="status">{note}</p>}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </form>
    </div>
  );
}
