/** Genie. The mouth moves while it speaks and the lamp glows while it listens, so you can see whose turn it is. */
export type Mood = "idle" | "listening" | "thinking" | "speaking";

export function GenieFace({ mood = "idle" }: { mood?: Mood }) {
  return (
    <svg className={`genie ${mood}`} viewBox="0 0 160 190" aria-hidden="true">
      <g className="rings" fill="none" stroke="#f15700" strokeWidth="3">
        <circle cx="80" cy="72" r="66" />
        <circle cx="80" cy="72" r="66" />
      </g>
      <g className="floating">
        <path d="M46 108q-6 30 24 38 22 6 12 20-8 9-20 4 30 14 40-8 5-14 8-24 8-14 4-30z" fill="#1c8f88" />
        <path d="M34 104q46-26 92 0-2 26-46 28-44-2-46-28" fill="#12756f" />
        <path d="M58 97l22 24 22-24q-22-9-44 0" fill="#ffd24a" />
        <circle cx="80" cy="70" r="37" fill="#2cb0a6" />
        <ellipse cx="42" cy="74" rx="6" ry="9" fill="#2cb0a6" />
        <ellipse cx="118" cy="74" rx="6" ry="9" fill="#2cb0a6" />
        <circle cx="41" cy="85" r="4" fill="#ffd24a" />
        <circle cx="119" cy="85" r="4" fill="#ffd24a" />
        <path d="M40 54q-4-38 40-40 44 2 40 40-40-16-80 0" fill="#ffd24a" />
        <path d="M43 40q34-18 74 2M48 28q30-12 62 4" fill="none" stroke="#ee9f1b" strokeWidth="4" strokeLinecap="round" />
        <circle cx="80" cy="42" r="8" fill="#f15700" />
        <circle cx="77.500" cy="39.500" r="2.500" fill="#fff" opacity=".7" />
        <g className="eyes" fill="#12302e">
          <circle cx="66" cy="69" r="5.500" />
          <circle cx="94" cy="69" r="5.500" />
          <circle cx="68" cy="67" r="1.800" fill="#fff" />
          <circle cx="96" cy="67" r="1.800" fill="#fff" />
        </g>
        <path d="M58 58q8-5 15 0M87 58q8-5 15 0" fill="none" stroke="#12302e" strokeWidth="3" strokeLinecap="round" />
        <circle cx="56" cy="81" r="5" fill="#ff8f62" opacity=".6" />
        <circle cx="104" cy="81" r="5" fill="#ff8f62" opacity=".6" />
        <path className="mouth" d="M67 83q13 15 26 0z" fill="#7a1d12" />
      </g>
    </svg>
  );
}
