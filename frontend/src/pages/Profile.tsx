import { type FormEvent, useState } from "react";
import { api, type Me, type ProfileForm } from "../api";
import { ProfileFields } from "../ProfileFields";

interface Props {
  me: Me;
  setMe: (me: Me) => void;
  refresh: () => Promise<void>;
}

export function ProfilePage({ me, setMe, refresh }: Props) {
  const parts = me.address.split(", "); // The area is always last.
  const [form, setForm] = useState<ProfileForm>({ ...me, area: parts.at(-1)!, street: parts.slice(0, -1).join(", ") });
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
