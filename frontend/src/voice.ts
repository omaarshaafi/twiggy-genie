/**
 * Talking to Genie. The browser does both halves, through the Web Speech API: it turns speech into text for the
 * chat box, and reads Genie's answers aloud. The server only ever sees text, so a spoken "yes" goes through
 * exactly the same checks as a typed one.
 */
import { useCallback, useEffect, useRef, useState } from "react";

interface Recognition {
  lang: string;
  interimResults: boolean;
  onresult: (event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void;
  onerror: (event: { error: string }) => void;
  onend: () => void;
  start(): void;
  stop(): void;
  abort(): void;
}
type WithRecognition = { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
const SpeechToText = (window as WithRecognition).SpeechRecognition ?? (window as WithRecognition).webkitSpeechRecognition;

export const canListen = Boolean(SpeechToText);
export const canSpeak = "speechSynthesis" in window;

const PROBLEMS: Record<string, string> = {
  "not-allowed": "The microphone is blocked. Allow it from the icon beside the web address, then try again.",
  "service-not-allowed": "This browser doesn't allow speech recognition. Try Chrome or Edge, or type instead.",
  "audio-capture": "No microphone was found. Connect one, or type instead.",
  network: "The browser's speech service can't be reached. Type instead, or try Chrome.",
  "no-speech": "I didn't hear anything. Tap the microphone and try again.",
};

/** Text as it should be said: "₹1,200" is "1200 rupees", and order codes are left out. */
function spoken(text: string): string {
  return text.replace(/ TW[0-9A-F]{6,}/g, "").replace(/₹\s?([\d,]+)/g, (_, amount: string) => `${amount.replaceAll(",", "")} rupees`).replace(/[()"“”]/g, " ");
}

function pickVoice(): SpeechSynthesisVoice | undefined {
  const voices = speechSynthesis.getVoices();
  return voices.find((v) => v.lang.replace("_", "-") === "en-IN") ?? voices.find((v) => v.lang.startsWith("en"));
}

export function useVoice(onHeard: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [hearing, setHearing] = useState(""); // The words so far, while the user is still talking.
  const [problem, setProblem] = useState("");
  const [aloud, setAloud] = useState(() => localStorage.getItem("genie-aloud") !== "no");
  const recognition = useRef<Recognition | null>(null);
  const turn = useRef(0); // Goes up when speech is stopped, so an old answer can't carry on.
  const heard = useRef(onHeard);
  heard.current = onHeard;

  const hush = useCallback(() => {
    turn.current += 1;
    if (canSpeak) speechSynthesis.cancel();
    setSpeaking(false);
  }, []);

  const listen = useCallback(() => {
    if (!SpeechToText || recognition.current) return;
    hush(); // Otherwise Genie would hear itself.
    setProblem("");
    setHearing("");
    const now = new SpeechToText();
    recognition.current = now;
    now.lang = "en-IN";
    now.interimResults = true;
    let text = "";
    let done = false;
    now.onresult = ({ results }) => {
      text = Array.from(results, (r) => r[0].transcript).join(" ").trim();
      done = results[results.length - 1].isFinal;
      setHearing(text);
    };
    now.onerror = ({ error }) => {
      text = "";
      if (error !== "aborted") setProblem(PROBLEMS[error] ?? "I couldn't hear that. Try again, or type instead.");
    };
    now.onend = () => {
      recognition.current = null;
      setListening(false);
      setHearing("");
      if (text && done) heard.current(text);
    };
    try {
      now.start();
      setListening(true);
    } catch {
      recognition.current = null;
      setProblem("The microphone is busy. Try again in a moment.");
    }
  }, [hush]);

  const stopListening = useCallback(() => recognition.current?.stop(), []);

  /** Read an answer aloud. `after` runs when it finishes, but not if it was cut off. */
  const speak = useCallback((text: string, after?: () => void) => {
    if (!canSpeak) return after?.();
    hush();
    const mine = turn.current;
    // One sentence at a time, because Chrome cuts long speeches short.
    const sentences = spoken(text).match(/[^.?!]+(?:\.(?=\d)[^.?!]+)*[.?!]*/g)?.map((s) => s.trim()).filter(Boolean) ?? [];
    const next = (i: number) => {
      if (mine !== turn.current) return;
      if (i === sentences.length) {
        setSpeaking(false);
        return after?.();
      }
      const part = new SpeechSynthesisUtterance(sentences[i]);
      part.lang = "en-IN";
      part.voice = pickVoice() ?? null;
      part.rate = 1.05;
      part.onend = () => next(i + 1);
      part.onerror = () => mine === turn.current && setSpeaking(false);
      speechSynthesis.speak(part);
    };
    setSpeaking(sentences.length > 0);
    next(0);
  }, [hush]);

  const toggleAloud = useCallback(() => {
    localStorage.setItem("genie-aloud", aloud ? "no" : "yes");
    setAloud(!aloud);
    hush();
  }, [aloud, hush]);

  // Leaving the page ends both, so the microphone never stays on.
  useEffect(() => () => {
    recognition.current?.abort();
    hush();
  }, [hush]);

  return { listening, speaking, hearing, problem, aloud, listen, stopListening, speak, hush, toggleAloud };
}
