/** The food profile. Sign-up and the profile page share it. */
import { useEffect, useState } from "react";
import { api, type Options, type ProfileForm } from "./api";
import { allergenName, DIET_NAMES } from "./ui";

export const NEW_PROFILE: ProfileForm = {
  name: "", diet: "veg", allergens: [], budget: 500, city: "Bengaluru", area: "MG Road", street: "",
};

export function ProfileFields({ value, onChange }: { value: ProfileForm; onChange: (value: ProfileForm) => void }) {
  const [options, setOptions] = useState<Options>();
  useEffect(() => void api<Options>("/api/options").then(setOptions, () => {}), []);
  const set = (change: Partial<ProfileForm>) => onChange({ ...value, ...change });
  if (!options) return <p>Loading the form</p>;

  function toggle(tag: string) {
    const has = value.allergens.includes(tag);
    set({ allergens: has ? value.allergens.filter((a) => a !== tag) : [...value.allergens, tag] });
  }

  return (
    <>
      <label>
        Your name
        <input required maxLength={80} autoComplete="given-name" value={value.name} onChange={(e) => set({ name: e.target.value })} />
      </label>
      <fieldset>
        <legend>What do you eat?</legend>
        <div className="toggles">
          {options.diets.map((diet) => (
            <label key={diet}>
              <input type="radio" name="diet" checked={value.diet === diet} onChange={() => set({ diet })} />
              {DIET_NAMES[diet]}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend>Any allergies?</legend>
        <div className="toggles">
          {options.allergens.map((tag) => (
            <label key={tag}>
              <input type="checkbox" checked={value.allergens.includes(tag)} onChange={() => toggle(tag)} />
              {allergenName(tag)}
            </label>
          ))}
        </div>
      </fieldset>
      {value.keep_location ? (
        <p>
          Delivering to your current location.{" "}
          <button type="button" className="link" onClick={() => set({ keep_location: false })}>
            Choose a city and area instead
          </button>
        </p>
      ) : (
      <div className="pair">
        <label>
          City
          <select value={value.city} onChange={(e) => set({ city: e.target.value, area: options.cities[e.target.value][0] })}>
            {Object.keys(options.cities).map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
        </label>
        <label>
          Area
          <select value={value.area} onChange={(e) => set({ area: e.target.value })}>
            {options.cities[value.city].map((area) => (
              <option key={area}>{area}</option>
            ))}
          </select>
        </label>
      </div>
      )}
      <div className="pair">
        <label>
          House and street
          <input maxLength={120} autoComplete="street-address" value={value.street} onChange={(e) => set({ street: e.target.value })} />
        </label>
        <label>
          Usual budget for an order, in ₹
          <input type="number" min={50} max={100000} required value={value.budget || ""} onChange={(e) => set({ budget: Number(e.target.value) })} />
        </label>
      </div>
    </>
  );
}
