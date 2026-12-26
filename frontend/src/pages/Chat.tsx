import { type FormEvent, useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { api, type Cart, chat, type DishOption, type Me, type Message, type Order, type Preview, type Step } from "../api";
import { FoodArt } from "../FoodArt";
import { GenieFace, type Mood } from "../GenieFace";
import { Progress, rupees, VegMark } from "../ui";
import { canListen, canSpeak, useVoice } from "../voice";

const EXAMPLES = [
  "Something spicy under ₹300 that arrives in 30 minutes",
  "Get me a light lunch",
  "Biryani for two",
  "Pizza and garlic bread",
];

/** Another page can open this one with something to say, or with the microphone on. */
type Opening = { say?: string; listen?: boolean } | null;

/** What Genie says aloud. On screen the options are cards, so they are read out here. */
function aloudText(reply: Message): string {
  const options = reply.options?.map((o, i) => `${i + 1}: ${o.name}, ${rupees(o.price)}.`) ?? [];
  return [reply.text, ...options, reply.choices && !reply.preview ? `You could say: ${reply.choices.join(", or ")}.` : ""].join(" ");
}

interface Props {
  me: Me;
  orders: Order[];
  setCart: (cart: Cart) => void;
  refresh: () => Promise<void>;
}

export function ChatPage({ me, orders, setCart, refresh }: Props) {
  const [messages, setMessages] = useState<Message[]>();
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const voice = useVoice((guesses) => void send(guesses[0], guesses));
  const opening = useLocation().state as Opening;
  const go = useNavigate();

  useEffect(() => {
    api<{ messages: Message[] }>("/api/chat").then(
      (history) => setMessages(history.messages),
      (e: Error) => setError(e.message),
    );
  }, []);
  useEffect(() => {
    end.current?.scrollIntoView({ block: "end" }); // Newer browsers return a promise, which React must not receive.
  }, [messages, busy]);

  useEffect(() => {
    if (!messages || !opening) return;
    go(".", { replace: true, state: null }); // Used once, so going back doesn't say it again.
    if (opening.say) void send(opening.say);
    else if (opening.listen) voice.listen();
  }, [messages, opening]);

  /** `guesses` is given only for speech: everything the browser thinks was said. */
  async function send(text: string, guesses: string[] = []) {
    if (!text.trim() || busy) return;
    const bySpeaking = guesses.length > 0;
    voice.hush();
    setBusy(true);
    setError("");
    setDraft("");
    const reply: Message = { role: "genie", text: "", trace: [] };
    const show = () => setMessages((all) => [...all!.slice(0, -1), { ...reply }]);
    setMessages((all) => [...(all ?? []), { role: "user", text }, reply]);
    try {
      await chat(text, guesses, (event) => {
        if (event.type === "done") return;
        if (event.type === "heard") {
          setMessages((all) => [...all!.slice(0, -2), { role: "user", text: event.heard }, reply]);
          return;
        }
        if (event.type === "cart") {
          if (event.cart) setCart(event.cart);
          return;
        }
        if (event.type === "tool") {
          reply.trace = [...reply.trace!.filter((s) => s.id !== event.step.id), event.step];
        } else {
          const { type: _, ...data } = event;
          Object.assign(reply, data);
        }
        show();
      });
      await refresh().catch(() => {}); // The message was handled, so a failed refresh is not its failure.
    } catch (e) {
      setError((e as Error).message);
      if (!reply.text) setMessages((all) => all!.slice(0, -2));
      setDraft(text);
      return;
    } finally {
      setBusy(false);
      if (!bySpeaking) input.current?.focus();
    }
    // After a spoken message, listen for the answer too, so a whole order can be made by talking. This comes last,
    // because words heard while the message above is still being handled would be lost.
    if (voice.aloud) voice.speak(aloudText(reply), bySpeaking && !reply.order ? voice.listenForAnswer : undefined);
  }

  async function startAgain() {
    try {
      await api("/api/chat", "DELETE");
      setMessages([]);
    } catch (e) {
      setError((e as Error).message);
    }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    void send(draft);
  }

  const mood: Mood = voice.listening ? "listening" : busy ? "thinking" : voice.speaking ? "speaking" : "idle";
  return (
    <div className="chat">
      <div className="messages" role="log" aria-label="Chat with Genie">
        {messages?.length === 0 && (
          <div className="opening">
            <GenieFace mood={mood} />
            <h1>What do you feel like eating, {me.name}?</h1>
            <p>
              {canListen ? "Tap the microphone and say it, or type it." : "Say it however you like."} Genie already keeps to your diet
              {me.allergens.length > 0 && " and allergies"}, and never orders before you say yes.
            </p>
            <div className="chips">
              {EXAMPLES.map((text) => (
                <button key={text} onClick={() => send(text)}>
                  {text}
                </button>
              ))}
            </div>
          </div>
        )}
        {messages?.map((message, i) =>
          message.role === "user" ? (
            <p key={i} className="said">
              {message.text}
            </p>
          ) : (
            <Reply
              key={i}
              message={message}
              // The saved message holds the order as it was then. Show how it is now.
              order={orders.find((o) => o.order_id === message.order?.order_id) ?? message.order}
              live={i === messages.length - 1 && !busy}
              send={send}
            />
          ),
        )}
        {messages && messages.length > 0 && !busy && (
          <button className="link again" onClick={startAgain}>
            Clear this chat
          </button>
        )}
        <div ref={end} />
      </div>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      {voice.problem && (
        <p className="error" role="alert">
          {voice.problem}
        </p>
      )}
      <div className="voice">
        {messages && messages.length > 0 && <GenieFace mood={mood} />}
        <p role="status">
          {voice.listening ? "Listening. Say what you'd like." : voice.speaking ? "Genie is speaking." : ""}
          {!canListen && "This browser can't listen, so please type. Chrome and Edge can."}
        </p>
        {voice.speaking && (
          <button type="button" className="link" onClick={voice.hush}>
            Stop speaking
          </button>
        )}
        {canSpeak && (
          <button type="button" className="link" onClick={voice.toggleAloud} aria-pressed={voice.aloud}>
            {voice.aloud ? "Spoken answers: on" : "Spoken answers: off"}
          </button>
        )}
      </div>
      <form onSubmit={submit}>
        {canListen && (
          <button
            type="button"
            className={`mic ${voice.listening ? "on" : ""}`}
            disabled={busy}
            onClick={voice.listening ? voice.stopListening : voice.listen}
            aria-label={voice.listening ? "Stop listening" : "Speak to Genie"}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
              <rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor" />
              <path d="M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3" />
            </svg>
          </button>
        )}
        <input
          ref={input}
          value={voice.listening ? voice.hearing : draft}
          readOnly={voice.listening}
          onChange={(e) => setDraft(e.target.value)}
          placeholder="Masala dosa for two, not too spicy"
          aria-label="Message to Genie"
          maxLength={600}
          autoFocus
        />
        <button className="primary" disabled={busy || !draft.trim()}>
          {busy ? "Working" : "Send"}
        </button>
      </form>
    </div>
  );
}

interface ReplyProps {
  message: Message;
  order?: Order;
  live: boolean;
  send: (text: string) => void;
}

function Reply({ message, order, live, send }: ReplyProps) {
  return (
    <div className="reply">
      {message.trace && message.trace.length > 0 && <Trace message={message} />}
      {message.text ? <p>{message.text}</p> : <p className="thinking">Genie is working on it</p>}
      {message.options && <DishOptions options={message.options} live={live} send={send} />}
      {message.preview && <OrderPreview preview={message.preview} live={live} send={send} />}
      {order && <Progress order={order} />}
      {live && message.choices && !message.preview && (
        <div className="chips">
          {message.choices.map((text) => (
            <button key={text} onClick={() => send(text)}>
              {text}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

const TOOL_WORDS: Record<string, string> = {
  search_restaurants: "Searched",
  get_menu: "Read the menu",
  add_to_cart: "Changed the cart",
  view_cart: "Checked the cart",
  preview_order: "Prepared a preview",
  place_order: "Placed the order",
  track_order: "Checked the order",
  cancel_order: "Cancelled the order",
};

/** Turn tool arguments into words a hungry person understands. */
function describe({ tool, args }: Step): string {
  if (tool !== "search_restaurants") return "";
  const parts = [
    args.query && `“${args.query}”`,
    args.max_price && (args.max_price as number) < 100000 && `up to ${rupees(args.max_price as number)}`,
    args.max_eta_minutes && `within ${args.max_eta_minutes} minutes`,
    args.min_spice && `spice ${args.min_spice} or more`,
    args.max_spice !== undefined && `spice ${args.max_spice} or less`,
    args.jain_only ? "Jain" : args.veg_only && "vegetarian",
    args.exclude_allergens && `without ${(args.exclude_allergens as string[]).join(", ").replaceAll("_", " ")}`,
  ];
  return parts.filter(Boolean).join(", ");
}

function Trace({ message }: { message: Message }) {
  const { trace, stats } = message;
  return (
    <div className="trace">
      <ul aria-label="What Genie did">
        {trace!.map((step) => (
          <li key={step.id} className={step.status}>
            <code>{step.tool}</code>
            <span>
              {step.status === "refused" ? "Refused" : TOOL_WORDS[step.tool]} {describe(step)}
              {step.result && <em>{step.result}</em>}
            </span>
          </li>
        ))}
      </ul>
      {stats && (
        <p>
          {stats.tool_calls} tool call{stats.tool_calls === 1 ? "" : "s"} in {stats.ms} ms, read by{" "}
          {stats.brain === "rules" ? "Genie's built-in rules" : stats.brain}
        </p>
      )}
    </div>
  );
}

function DishOptions({ options, live, send }: { options: DishOption[]; live: boolean; send: (text: string) => void }) {
  return (
    <ul className="options">
      {options.map((dish) => (
        <li key={dish.id}>
          <button disabled={!live} onClick={() => send(`${dish.name} from ${dish.restaurant}`)}>
            <FoodArt name={dish.name} />
            <span className="dish">
              <span>
                <VegMark type={dish.veg_type} /> {dish.name}
              </span>
              <small>
                {dish.restaurant}, rated {dish.rating}, spice {dish.spice_level} of 5, {dish.eta_minutes} minutes
              </small>
            </span>
            <strong>{rupees(dish.price)}</strong>
          </button>
        </li>
      ))}
    </ul>
  );
}

function OrderPreview({ preview, live, send }: { preview: Preview; live: boolean; send: (text: string) => void }) {
  const { cart } = preview;
  return (
    <div className="preview">
      <ul>
        {cart.items.map((line) => (
          <li key={line.dish_id}>
            <VegMark type={line.veg_type} />
            <span>
              {line.quantity} × {line.name}
            </span>
            <span>{rupees(line.line_total)}</span>
          </li>
        ))}
      </ul>
      <p>
        <strong>{rupees(cart.total)}</strong> from {cart.restaurant_name} to {preview.deliver_to}
      </p>
      {live && (
        <div className="decide">
          <button className="primary" onClick={() => send("Yes")}>
            {preview.second ? `Yes, spend ${rupees(cart.total)}` : "Yes, order it"}
          </button>
          <button onClick={() => send("No")}>Not yet</button>
        </div>
      )}
    </div>
  );
}
