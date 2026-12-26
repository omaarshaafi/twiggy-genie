/** The device's current location. The browser asks the user first, and only our own server receives it. */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Me } from "./api";

const PROBLEMS: Record<number, string> = {
  1: "Location is blocked for this site. Allow it from the icon beside the web address, or choose your area in your profile.",
  2: "Your device couldn't find where it is. Turn on location and try again, or choose your area in your profile.",
  3: "Finding your location took too long. Try again, or choose your area in your profile.",
};

function position(): Promise<GeolocationPosition> {
  return new Promise((resolve, reject) => {
    if (!("geolocation" in navigator)) return reject(new Error("This browser can't share a location. Choose your area in your profile."));
    navigator.geolocation.getCurrentPosition(
      resolve,
      (problem) => reject(new Error(PROBLEMS[problem.code] ?? PROBLEMS[2])),
      { timeout: 12000, maximumAge: 60000 }, // A minute-old position is fine, and answers at once.
    );
  });
}

export function useCurrentLocation(me: Me, onMoved: (me: Me) => Promise<void>) {
  const [finding, setFinding] = useState(false);
  const [problem, setProblem] = useState("");

  const find = useCallback(async (quietly = false) => {
    setFinding(true);
    setProblem("");
    try {
      const { coords } = await position();
      await onMoved(await api<Me>("/api/me/location", "PUT", { lat: coords.latitude, lng: coords.longitude }));
    } catch (e) {
      if (!quietly) setProblem((e as Error).message);
    } finally {
      setFinding(false);
    }
  }, [onMoved]);

  // Someone who already delivers to their current location has it checked once each time they open the app.
  const checked = useRef(false);
  useEffect(() => {
    if (checked.current || !me.current_location) return;
    checked.current = true;
    navigator.permissions?.query({ name: "geolocation" }).then(
      ({ state }) => {
        if (state === "granted") void find(true);
      },
      () => {}, // Older browsers can't say, so wait for a tap.
    );
  }, [me.current_location, find]);

  return { finding, problem, find: () => void find() };
}
