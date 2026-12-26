/** Food pictures, drawn in code from the dish's name, so every dish has one and nothing is downloaded. */
import { memo, type ReactNode } from "react";

/** The same name always gives the same numbers, so a dish looks the same everywhere. */
function dice(text: string) {
  let seed = 2166136261;
  for (const letter of text) seed = Math.imul(seed ^ letter.charCodeAt(0), 16777619);
  return () => {
    seed = Math.imul(seed ^ (seed >>> 15), 2246822507) + 0x6d2b79f5;
    return ((seed ^ (seed >>> 13)) >>> 0) / 4294967296;
  };
}
type Roll = ReturnType<typeof dice>;

const range = (n: number) => Array.from({ length: n }, (_, i) => i);
const LEAF = "#3f8f3a";

/** Scatter small pieces inside a circle. */
function scatter(roll: Roll, count: number, radius: number, draw: (x: number, y: number, angle: number, i: number) => ReactNode) {
  return range(count).map((i) => {
    const turn = i * 2.4 + roll() * 0.8; // The golden angle spreads them evenly.
    const far = radius * Math.sqrt((i + 0.5) / count);
    return draw(60 + Math.cos(turn) * far, 60 + Math.sin(turn) * far, roll() * 180, i);
  });
}

const chunk = (fill: string, w = 13, h = 10) => (x: number, y: number, a: number, i: number) => (
  <g key={`c${i}`} transform={`translate(${x} ${y}) rotate(${a})`}>
    <rect x={-w / 2} y={-h / 2 + 1.5} width={w} height={h} rx={h / 2.6} fill="#000" opacity=".16" />
    <rect x={-w / 2} y={-h / 2} width={w} height={h} rx={h / 2.6} fill={fill} />
    <rect x={-w / 2 + 2} y={-h / 2 + 1.6} width={w * 0.5} height={2} rx="1" fill="#fff" opacity=".35" />
  </g>
);
const herb = (x: number, y: number, a: number, i: number) => (
  <path key={`h${i}`} d="M-4 0Q0-4 4 0 0 4-4 0" fill={LEAF} transform={`translate(${x} ${y}) rotate(${a})`} />
);

const Bowl = ({ rim = "#fff", fill, children }: { rim?: string; fill: string; children?: ReactNode }) => (
  <>
    <circle cx="60" cy="64" r="46" fill="#000" opacity=".12" />
    <circle cx="60" cy="60" r="46" fill={rim} />
    <circle cx="60" cy="60" r="39" fill={fill} />
    <circle cx="60" cy="60" r="39" fill="none" stroke="#000" strokeOpacity=".13" strokeWidth="2.5" />
    {children}
  </>
);
const Plate = ({ children }: { children?: ReactNode }) => (
  <>
    <circle cx="60" cy="64" r="50" fill="#000" opacity=".12" />
    <circle cx="60" cy="60" r="50" fill="#fff" />
    <circle cx="60" cy="60" r="39" fill="none" stroke="#e9ddd4" strokeWidth="2" />
    {children}
  </>
);
const Dip = ({ x, y, fill, r = 11 }: { x: number; y: number; fill: string; r?: number }) => (
  <>
    <circle cx={x} cy={y + 1.5} r={r} fill="#000" opacity=".15" />
    <circle cx={x} cy={y} r={r} fill="#c9ccd1" />
    <circle cx={x} cy={y} r={r - 2.5} fill={fill} />
  </>
);

/** What the main pieces look like. */
function piece(name: string): string {
  if (/paneer|tofu/.test(name)) return "#fff1cf";
  if (/prawn|crab|salmon/.test(name)) return "#ff8f62";
  if (/fish|pomfret|macher|squid/.test(name)) return "#f0c58c";
  if (/mutton|lamb|duck|keema|rogan|laal|kosha|beef|pork|kung/.test(name)) return "#7d3a1d";
  if (/chicken/.test(name)) return /tikka|hyderabadi|chilli/.test(name) ? "#c94f1c" : "#d98236";
  if (/mushroom/.test(name)) return "#d9bfa0";
  if (/chole|rajma|kadala|dal|pappu/.test(name)) return "#c98a35";
  return "#8fbf4d";
}
function gravy(name: string): string {
  if (/palak|green|hara|gongura|cafreal/.test(name)) return "#6d8f2b";
  if (/moilee|stew|malai|curd|alfredo|korma|payasam|raita|yogurt|doi|shrikhand|oats/.test(name)) return "#f3dca6";
  if (/dal tadka|cholar|pappu|dhokli|sambar|pongal|bisi/.test(name)) return "#e0a02c";
  if (/makhani|rajma|kung|xacuti|chettinad|kosha|teriyaki|miso/.test(name)) return "#8c3f1c";
  if (/butter|tikka|paneer/.test(name)) return "#ec7423";
  return "#cf4a1b";
}

type Draw = (name: string, roll: Roll) => ReactNode;
const egg = (x: number, y: number, a: number, i: number) => (
  <g key={`e${i}`} transform={`translate(${x} ${y}) rotate(${a})`}>
    <ellipse rx="10" ry="8" fill="#fff" />
    <circle r="4.4" fill="#f7b21c" />
  </g>
);

const curry: Draw = (name, roll) => (
  <Bowl rim="#b8622c" fill={gravy(name)}>
    <path d="M32 52q12-14 28-8t30-4" fill="none" stroke="#fff" strokeOpacity=".45" strokeWidth="3" strokeLinecap="round" />
    {/egg/.test(name) ? scatter(roll, 3, 22, egg) : scatter(roll, /dal|pappu|sambar/.test(name) ? 4 : 7, 29, chunk(piece(name)))}
    {scatter(roll, 5, 30, herb)}
  </Bowl>
);
const rice: Draw = (name, roll) => {
  const biryani = /biryani|mandi|pulao|paella|plov|jollof|jambalaya|polo /.test(name);
  const base = biryani ? "#f4cf7a" : /schezwan|kimchi|bisi/.test(name) ? "#e58a3e" : /lemon|pulihora|pineapple/.test(name) ? "#f7d64f" : "#f8ecd2";
  const grains = biryani ? ["#fff6dc", "#f7a928", "#fbe3a0"] : ["#fff", "#fff6dc", "#efd9a6"];
  return (
    <Bowl rim={biryani ? ["#a9562a", "#4a3a3f", "#c4c9cf", "#c98a2b"][Math.floor(roll() * 4)] : "#fff"} fill={base}>
      {scatter(roll, 90, 36, (x, y, a, i) => (
        <rect key={i} x={x - 3.4} y={y - 1.1} width="6.8" height="2.2" rx="1.1" fill={grains[i % 3]} transform={`rotate(${a} ${x} ${y})`} />
      ))}
      {/egg/.test(name) && !/chicken/.test(name) ? scatter(roll, 3, 20, egg) : !/plain|jeera|curd/.test(name) && scatter(roll, biryani ? 5 : 7, 25, chunk(piece(name), biryani ? 16 : 9, biryani ? 12 : 7))}
      {scatter(roll, 6, 31, herb)}
    </Bowl>
  );
};
const noodles: Draw = (name, roll) => {
  const colour = /pasta|alfredo/.test(name) ? "#f6dfa0" : /schezwan|chilli|tteok/.test(name) ? "#e2873a" : "#edb95a";
  const soup = /ramen|thukpa|pho$|laksa|khow suey|thenthuk/.test(name);
  return (
    <Bowl rim={soup ? "#2f2a33" : "#fff"} fill={soup ? "#c9763a" : colour}>
      {range(9).map((i) => {
        const y = 32 + i * 7;
        const w = Math.sqrt(Math.max(60, 1250 - (y - 60) ** 2));
        return (
          <path key={i} d={`M${60 - w} ${y}q${w / 2} ${roll() * 18 - 9} ${w} 0t${w} 0`} fill="none" stroke={i % 2 ? "#fbe3a4" : colour} strokeWidth="4.5" strokeLinecap="round" />
        );
      })}
      {/chicken|prawn|tofu/.test(name) && scatter(roll, 5, 26, chunk(piece(name), 13, 8))}
      {scatter(roll, 6, 30, (x, y, a, i) => <rect key={i} x={x} y={y} width="10" height="3" rx="1.5" fill={["#e4502b", LEAF, "#f28c28"][i % 3]} transform={`rotate(${a} ${x} ${y})`} />)}
      {soup && egg(76, 46, 20, 99)}
    </Bowl>
  );
};
const dosa: Draw = (name) => (
  <Plate>
    <Dip x={40} y={36} fill="#f7f3e6" />
    <Dip x={64} y={29} fill="#d9471f" />
    <Dip x={86} y={40} fill="#e0a02c" />
    <g transform="rotate(-12 60 70)">
      <rect x="12" y="60" width="96" height="25" rx="12" fill="#000" opacity=".14" />
      <rect x="12" y="57" width="96" height="25" rx="12" fill={/ragi|pesarattu/.test(name) ? "#b8a13f" : "#e39a35"} />
      <path d="M20 63h80M18 70h84" stroke="#f8cf7c" strokeWidth="4" strokeLinecap="round" />
      <path d="M18 77h82" stroke="#b86a1c" strokeWidth="2.5" strokeLinecap="round" opacity=".6" />
    </g>
  </Plate>
);
const idli: Draw = (name) => (
  <Plate>
    {[[44, 48], [74, 48], [59, 73]].map(([x, y]) => (
      <g key={x}>
        <ellipse cx={x} cy={y + 2} rx="17" ry="15" fill="#000" opacity=".12" />
        <ellipse cx={x} cy={y} rx="17" ry="15" fill={/vada/.test(name) ? "#c9782b" : /podi/.test(name) ? "#e58f4e" : "#fffdf6"} stroke="#e5d8c0" strokeWidth="1.5" />
        {/vada/.test(name) ? <circle cx={x} cy={y} r="4.5" fill="#fff" /> : <ellipse cx={x - 4} cy={y - 5} rx="6" ry="3" fill="#fff" />}
      </g>
    ))}
    <Dip x={91} y={76} fill="#e0a02c" />
    <Dip x={29} y={77} fill="#dff0c8" />
  </Plate>
);
const bread: Draw = (name, roll) => (
  <Plate>
    {range(2).map((i) => (
      <g key={i} transform={`rotate(${i * 38 - 20} 60 60)`}>
        <ellipse cx="60" cy={59 + i * 2} rx="36" ry={/naan|bhature|kulche/.test(name) ? 26 : 34} fill="#000" opacity=".12" />
        <ellipse cx="60" cy={57 + i * 2} rx="36" ry={/naan|bhature|kulche/.test(name) ? 26 : 34} fill={/bajra/.test(name) ? "#b79a72" : "#f2cf91"} />
      </g>
    ))}
    {scatter(roll, 12, 26, (x, y, a, i) => <ellipse key={i} cx={x} cy={y} rx={3 + (a % 4)} ry="2.6" fill="#a9612a" opacity=".6" />)}
    {/garlic|methi|onion|pyaaz/.test(name) && scatter(roll, 8, 26, herb)}
  </Plate>
);
const roll_: Draw = (name) => (
  <Plate>
    {[-15, 13].map((dy, i) => (
      <g key={dy} transform={`translate(0 ${dy}) rotate(-24 60 60)`}>
        <rect x="16" y="51" width="86" height="23" rx="11" fill="#000" opacity=".14" />
        <rect x="16" y="48" width="86" height="23" rx="11" fill="#edbd72" />
        <path d="M30 52h40" stroke="#fbe0ac" strokeWidth="4" strokeLinecap="round" />
        <rect x="16" y="48" width="36" height="23" rx="9" fill={i ? "#f15700" : "#fff"} opacity=".92" />
        <ellipse cx="97" cy="59.500" rx="7" ry="11" fill={piece(name)} />
        <path d="M94 53l6 4M93 61l7 5" stroke={LEAF} strokeWidth="3" strokeLinecap="round" />
      </g>
    ))}
  </Plate>
);
const burger: Draw = (name) => (
  <>
    <ellipse cx="60" cy="103" rx="42" ry="6" fill="#000" opacity=".14" />
    <path d="M22 84h76v5q0 12-14 12H36q-14 0-14-12z" fill="#e59b43" />
    <rect x="19" y="72" width="82" height="13" rx="6.500" fill={/veg|aloo|paneer/.test(name) ? "#c98634" : "#7b3d1c"} />
    <path d="M20 68h80l-14 11-10-8-14 10-12-9-14 8z" fill="#ffc62e" />
    <path d="M17 66q7-7 14 0t14 0 14 0 14 0 14 0 14 0v5H17z" fill="#6bb23c" />
    <rect x="22" y="57" width="76" height="7" rx="3.500" fill="#e2452b" />
    <path d="M20 57q0-36 40-36t40 36z" fill="#eda64c" />
    <path d="M31 44q6-14 24-16" fill="none" stroke="#fbd08a" strokeWidth="4" strokeLinecap="round" />
    {[[48, 36], [62, 30], [75, 38], [60, 44], [84, 48], [40, 48]].map(([x, y]) => <ellipse key={x} cx={x} cy={y} rx="2.800" ry="1.800" fill="#fff3d6" />)}
  </>
);
const pizza: Draw = (name, roll) => {
  const topping = /pepperoni/.test(name) ? "#c2321a" : /margherita/.test(name) ? "#e4502b" : piece(name);
  return (
    <>
      <circle cx="60" cy="64" r="49" fill="#000" opacity=".14" />
      <circle cx="60" cy="60" r="49" fill="#d98f3f" />
      <circle cx="60" cy="60" r="42" fill="#d6431f" />
      <circle cx="60" cy="60" r="39.500" fill="#ffd667" />
      {scatter(roll, 9, 31, (x, y, _, i) => (
        <g key={i}>
          <circle cx={x} cy={y} r="6.500" fill={topping} />
          <circle cx={x - 1.5} cy={y - 2} r="2" fill="#fff" opacity=".35" />
        </g>
      ))}
      {scatter(roll, 9, 35, herb)}
      <path d="M60 11v98M17.500 35.500l85 49M17.500 84.500l85-49" stroke="#b56d26" strokeWidth="1.800" opacity=".6" />
    </>
  );
};
const momos: Draw = (name) => (
  <>
    <circle cx="60" cy="64" r="50" fill="#000" opacity=".12" />
    <circle cx="60" cy="60" r="50" fill="#c08a4a" />
    <circle cx="60" cy="60" r="43" fill="#e6bd80" />
    {[[60, 37], [83, 52], [75, 79], [45, 79], [37, 52]].map(([x, y]) => (
      <g key={`${x}`}>
        <circle cx={x} cy={y + 2} r="13" fill="#000" opacity=".12" />
        <circle cx={x} cy={y} r="13" fill={/fried|gyoza/.test(name) ? "#e0a04a" : /chilli|tandoori/.test(name) ? "#dc5a2c" : "#fff8ea"} />
        <path d={`M${x} ${y}m-9-4q6 1 9 4m2-11q-1 6-2 11m10-3q-6 0-10 3m5 9q-2-5-5-9m-8 7q4-2 8-7`} fill="none" stroke="#000" strokeOpacity=".22" strokeWidth="1.600" />
      </g>
    ))}
    <Dip x={60} y={60} fill="#d6351a" r={10} />
  </>
);
const sushi: Draw = (name) => (
  <>
    <rect x="10" y="29" width="100" height="70" rx="8" fill="#000" opacity=".12" />
    <rect x="10" y="25" width="100" height="70" rx="8" fill="#38323b" />
    {range(6).map((i) => {
      const [x, y] = [31 + (i % 3) * 29, 45 + Math.floor(i / 3) * 29];
      return (
        <g key={i}>
          <circle cx={x} cy={y} r="12.500" fill="#17241c" />
          <circle cx={x} cy={y} r="10" fill="#fff" />
          <circle cx={x} cy={y} r="5" fill={/salmon|prawn|fish/.test(name) ? "#ff8357" : i % 2 ? "#a5cf5a" : "#f28c28"} />
        </g>
      );
    })}
  </>
);
const taco: Draw = (name, roll) => (
  <>
    <ellipse cx="60" cy="101" rx="46" ry="6" fill="#000" opacity=".13" />
    {[-15, 13].map((dx) => (
      <g key={dx} transform={`translate(${dx} ${dx / 5})`}>
        {range(6).map((i) => <circle key={i} cx={34 + i * 10} cy={52 - Math.sin((i + 0.5) / 2) * 13 + roll() * 4} r="8.500" fill={[LEAF, "#e4452b", piece(name), "#ffd24a"][i % 4]} />)}
        <path d="M22 96q0-46 38-46t38 46z" fill="#f0b64c" />
        <path d="M31 88q2-30 28-31" fill="none" stroke="#fbd98d" strokeWidth="4" strokeLinecap="round" />
      </g>
    ))}
  </>
);
const sandwich: Draw = (name) => (
  <Plate>
    {[0, 1].map((i) => (
      <g key={i} transform={`translate(${i * 25 - 12} ${i * 12 - 6})`}>
        <path d="M26 76l34-44 34 44z" fill="#000" opacity=".12" transform="translate(0 3)" />
        <path d="M26 76l34-44 34 44z" fill="#edbd72" stroke="#b8752e" strokeWidth="3" strokeLinejoin="round" />
        <path d="M38 71l22-28 22 28z" fill={/avocado/.test(name) ? "#a5cf5a" : "#fbe3b4"} />
        <path d="M27 77h66" stroke={/cheese|bread/.test(name) ? "#ffc62e" : "#6bb23c"} strokeWidth="5" strokeLinecap="round" />
      </g>
    ))}
  </Plate>
);
const fries: Draw = (name) => (
  <>
    <ellipse cx="60" cy="106" rx="32" ry="5" fill="#000" opacity=".14" />
    {range(9).map((i) => <rect key={i} x={33 + i * 6} y={22 + ((i * 7) % 5) * 5} width="7" height="54" rx="2" fill={i % 2 ? "#ffd262" : "#f7b733"} transform={`rotate(${(i - 4) * 4} 60 100)`} />)}
    <path d="M30 56q30 14 60 0l-7 48H37z" fill="#d63a17" />
    <path d="M36 74q24 9 48 0" fill="none" stroke="#fff" strokeWidth="5" opacity=".85" />
    {/cheese/.test(name) && <path d="M34 46q8 14 13 2 5 18 13 1 6 16 14 0 5 9 12-3l-4-13H38z" fill="#ffab1f" />}
  </>
);
const kebab: Draw = (name, roll) => (
  <Plate>
    {[-19, 0, 19].map((dy) => (
      <g key={dy} transform={`translate(0 ${dy}) rotate(-14 60 60)`}>
        <path d="M8 60h104" stroke="#9a8f86" strokeWidth="2.500" />
        {range(4).map((i) => (
          <rect key={i} x={22 + i * 19} y="52" width="17" height="16" rx="5" fill={/malai|reshmi/.test(name) ? "#f3dcae" : /hara/.test(name) ? "#7c9c3a" : /paneer/.test(name) ? "#f2b061" : /mutton|seekh|galouti/.test(name) ? "#7b3d1c" : "#d4551f"} />
        ))}
        {range(3).map((i) => <rect key={i} x={38 + i * 19} y="50" width="4" height="20" rx="2" fill={i % 2 ? LEAF : "#c0396b"} />)}
      </g>
    ))}
    {scatter(roll, 4, 34, herb)}
  </Plate>
);
const fried: Draw = (name, roll) => (
  <Plate>
    {scatter(roll, 7, 25, chunk(/65|chilli|korean|wings|dragon|manchurian|tandoori|recheado/.test(name) ? "#c93b17" : /dhokla|khandvi|handvo/.test(name) ? "#f6cf3f" : /gobi|vankaya/.test(name) ? "#8a4a5d" : "#d98a34", 22, 16))}
    {scatter(roll, 5, 32, herb)}
    <Dip x={92} y={88} fill={/dhokla|vada|kachori|samosa|pakora/.test(name) ? "#5f9a35" : "#d6351a"} />
  </Plate>
);
const samosa: Draw = (name) => (
  <Plate>
    {[[44, 52, -14], [74, 54, 18], [58, 78, 0]].map(([x, y, a]) => (
      <g key={x} transform={`translate(${x} ${y}) rotate(${a})`}>
        <path d="M0-19l20 32q-20 7-40 0z" fill="#000" opacity=".14" transform="translate(0 3)" />
        <path d="M0-19l20 32q-20 7-40 0z" fill="#dc9640" stroke="#b06a22" strokeWidth="2" strokeLinejoin="round" />
        <path d="M-2-11l-9 17" stroke="#f6c67d" strokeWidth="3" strokeLinecap="round" />
      </g>
    ))}
    <Dip x={92} y={80} fill={/kachori/.test(name) ? "#8c3f1c" : "#5f9a35"} />
  </Plate>
);
const puri: Draw = (name, roll) => (
  <Plate>
    {[[60, 34], [84, 50], [76, 78], [44, 78], [36, 50], [60, 58]].map(([x, y], i) => (
      <g key={i}>
        <circle cx={x} cy={y + 2} r="12.500" fill="#000" opacity=".13" />
        <circle cx={x} cy={y} r="12.500" fill="#e9a94c" />
        <circle cx={x} cy={y} r="7.500" fill={/dahi/.test(name) ? "#fff" : /sev|bhel/.test(name) ? "#f6d25c" : "#7a9b3a"} />
        <circle cx={x + 2} cy={y - 1} r="2.500" fill="#b23118" />
      </g>
    ))}
    {scatter(roll, 7, 38, herb)}
  </Plate>
);
const salad: Draw = (name, roll) => (
  <Bowl rim="#e9dfcf" fill="#8fbf4d">
    {scatter(roll, 13, 34, (x, y, a, i) => <path key={i} d="M-11 0Q0-11 11 0 0 11-11 0" fill={["#5fa03a", "#a7d062", "#77b244"][i % 3]} transform={`translate(${x} ${y}) rotate(${a})`} />)}
    {scatter(roll, 6, 27, (x, y, _, i) => <circle key={i} cx={x} cy={y} r="5.500" fill={["#e4452b", "#f5e8c4", "#f28c28"][i % 3]} />)}
    {/chicken|paneer|egg/.test(name) && scatter(roll, 4, 20, chunk(piece(name), 15, 8))}
  </Bowl>
);
const fruit: Draw = (_, roll) => (
  <Bowl rim="#fff" fill="#fff1d6">
    {scatter(roll, 15, 32, (x, y, _a, i) => (
      <g key={i}>
        <circle cx={x} cy={y} r="8" fill={["#e4334b", "#ffb020", "#7dbb42", "#5b3f8f", "#ff7a45"][i % 5]} />
        <circle cx={x - 2} cy={y - 2.500} r="2" fill="#fff" opacity=".5" />
      </g>
    ))}
  </Bowl>
);
const thali: Draw = () => (
  <>
    <circle cx="60" cy="64" r="51" fill="#000" opacity=".12" />
    <circle cx="60" cy="60" r="51" fill="#d5d9de" />
    <circle cx="60" cy="60" r="46" fill="#eef0f2" />
    {["#ec7423", "#6d8f2b", "#e0a02c", "#fff", "#8c3f1c"].map((fill, i) => {
      const turn = Math.PI + (i * Math.PI) / 4;
      return <Dip key={fill} x={60 + Math.cos(turn) * 32} y={57 + Math.sin(turn) * 32} fill={fill} r={12} />;
    })}
    <ellipse cx="45" cy="78" rx="21" ry="15" fill="#f2cf91" />
    <path d="M34 74h9M46 81h9M42 87h5" stroke="#a9612a" strokeWidth="3" strokeLinecap="round" opacity=".6" />
    <ellipse cx="80" cy="77" rx="15" ry="12" fill="#fffaf0" stroke="#e5d8c0" />
    <circle cx="60" cy="57" r="6.500" fill="#e8741f" />
  </>
);
const sweet: Draw = (name, roll) => {
  const ball = /jamun/.test(name) ? "#7d3414" : /rasgulla|rasmalai|sandesh/.test(name) ? "#fff8e6" : /ladoo|jalebi|halwa/.test(name) ? "#f08a1d" : "#f0dcb0";
  if (/jalebi|churros/.test(name)) {
    return (
      <Plate>
        {[[45, 50], [76, 52], [60, 78]].map(([x, y]) => (
          <path key={x} d={`M${x} ${y}a4 4 0 1 1 6 4 10 10 0 1 1 5-10 15 15 0 1 1-25 8`} fill="none" stroke="#ef7d12" strokeWidth="5" strokeLinecap="round" />
        ))}
      </Plate>
    );
  }
  if (/katli|baklava|poli|kunafa|chikki|sandesh|ghevar/.test(name)) {
    return (
      <Plate>
        {[[60, 38], [39, 60], [81, 60], [60, 82]].map(([x, y], i) => (
          <g key={i}>
            <path d={`M${x} ${y - 15}l18 15-18 15-18-15z`} fill={/katli|sandesh/.test(name) ? "#f3ead8" : /chikki/.test(name) ? "#a8601f" : "#dc9b3a"} stroke="#00000022" strokeWidth="2" />
            <circle cx={x} cy={y} r="4" fill="#7dbb42" />
          </g>
        ))}
      </Plate>
    );
  }
  return (
    <Bowl rim="#fff" fill={/jamun/.test(name) ? "#c97a2b" : "#fbeec6"}>
      {[[48, 47], [74, 52], [56, 74]].map(([x, y]) => (
        <g key={x}>
          <circle cx={x} cy={y + 2} r="14" fill="#000" opacity=".15" />
          <circle cx={x} cy={y} r="14" fill={ball} />
          <ellipse cx={x - 4} cy={y - 6} rx="5" ry="3" fill="#fff" opacity=".5" />
        </g>
      ))}
      {scatter(roll, 8, 32, (x, y, a, i) => <rect key={i} x={x} y={y} width="6" height="2.500" rx="1" fill={i % 2 ? "#7dbb42" : "#d85d2a"} transform={`rotate(${a} ${x} ${y})`} />)}
    </Bowl>
  );
};
const cake: Draw = (name) => {
  const [sponge, icing] = /velvet/.test(name) ? ["#a81e2c", "#fff6ee"] : /cheesecake|tiramisu|bebinca/.test(name) ? ["#f3dba4", /blueberry/.test(name) ? "#5a4596" : "#7a4a26"] : ["#5b2d16", "#7f4322"];
  return (
    <>
      <ellipse cx="60" cy="99" rx="50" ry="9" fill="#000" opacity=".1" />
      <ellipse cx="60" cy="95" rx="50" ry="9" fill="#fff" />
      <path d="M22 56l74-14v38L22 92z" fill={sponge} />
      <path d="M22 70l74-13v7L22 78z" fill={icing} />
      <path d="M22 56l34-26q34-2 40 12v5l-74 15z" fill={icing} />
      <circle cx="66" cy="33" r="7.500" fill="#e02d3c" />
      <circle cx="63.500" cy="30.500" r="2" fill="#fff" opacity=".6" />
    </>
  );
};
const waffle: Draw = () => (
  <Plate>
    <rect x="29" y="29" width="62" height="62" rx="12" fill="#dc9640" />
    {range(9).map((i) => <rect key={i} x={35 + (i % 3) * 18} y={35 + Math.floor(i / 3) * 18} width="14" height="14" rx="3" fill="#b06a22" />)}
    <path d="M33 44q14 12 26-2t28 6q-4 16-16 12t-22 12q-14-4-16-28" fill="#5b2d16" />
    <circle cx="60" cy="52" r="7" fill="#e02d3c" />
  </Plate>
);
const icecream: Draw = (name) => {
  const fill = /mango|kesar/.test(name) ? "#ffb52b" : /matcha|pista/.test(name) ? "#a5c267" : "#fff4dc";
  return (
    <>
      <ellipse cx="60" cy="108" rx="24" ry="4" fill="#000" opacity=".14" />
      <circle cx="42" cy="46" r="18" fill={fill} />
      <circle cx="78" cy="46" r="18" fill={fill} />
      <circle cx="60" cy="33" r="19" fill={fill} />
      <ellipse cx="53" cy="24" rx="7" ry="4" fill="#fff" opacity=".6" />
      <path d="M46 20q10 12 28 6" fill="none" stroke="#7a3d1c" strokeWidth="4" strokeLinecap="round" />
      <path d="M22 56h76q-3 32-28 34v10h12v7H38v-7h12V90q-25-2-28-34z" fill="#fff" stroke="#e4d3c4" strokeWidth="2" />
      <path d="M31 63q3 18 17 21" fill="none" stroke="#f3d6c0" strokeWidth="4" strokeLinecap="round" />
    </>
  );
};
const drink: Draw = (name) => {
  if (/chai|coffee$|cappuccino|tea$|tarik|kahwa|flat white/.test(name) && !/cold/.test(name)) {
    return (
      <>
        <ellipse cx="58" cy="98" rx="44" ry="8" fill="#000" opacity=".1" />
        <ellipse cx="58" cy="94" rx="44" ry="8" fill="#fff" />
        <path d="M88 58q18-2 16 12t-22 12" fill="none" stroke="#fff" strokeWidth="7" />
        <path d="M24 50h68q0 42-34 42T24 50z" fill="#fff" />
        <ellipse cx="58" cy="50" rx="34" ry="9" fill="#f4e6d8" />
        <ellipse cx="58" cy="51" rx="29" ry="6.500" fill={/chai|tea|tarik|kahwa/.test(name) ? "#c98142" : "#7a4523"} />
        <path d="M46 34q-6-7 0-13t0-13M66 34q-6-7 0-13t0-13" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" />
      </>
    );
  }
  const fill = /mango|orange/.test(name) ? "#ffa31f" : /rose|strawberry|watermelon/.test(name) ? "#f4667d" : /cola|coffee/.test(name) ? "#6b3417" : /mojito|lime/.test(name) ? "#c8e58a" : /coconut|buttermilk/.test(name) ? "#f7f4e8" : "#ffc85a";
  return (
    <>
      <ellipse cx="60" cy="108" rx="24" ry="4" fill="#000" opacity=".14" />
      <path d="M72 6l-9 40" stroke="#d63a17" strokeWidth="5" strokeLinecap="round" />
      <path d="M34 24h52l-6 84H40z" fill="#fff" opacity=".75" />
      <path d="M36.500 40h47l-5 64H42z" fill={fill} />
      <rect x="46" y="46" width="13" height="13" rx="3" fill="#fff" opacity=".45" transform="rotate(14 52 52)" />
      <rect x="62" y="56" width="12" height="12" rx="3" fill="#fff" opacity=".4" transform="rotate(-12 68 62)" />
      <circle cx="84" cy="27" r="11" fill={/mojito|lime|coconut/.test(name) ? "#8cc34a" : "#ffb020"} />
      <circle cx="84" cy="27" r="7.500" fill="#fff3c4" />
    </>
  );
};
const omelette: Draw = (_, roll) => (
  <Plate>
    <path d="M24 62q2-28 36-28t36 28-36 26-36-26" fill="#ffd04a" />
    <path d="M27 66q33 14 66 0" fill="none" stroke="#e39a1c" strokeWidth="4" strokeLinecap="round" />
    {scatter(roll, 9, 25, herb)}
  </Plate>
);

/** The first match wins, so the more exact words come first. */
const KINDS: [RegExp, Draw, string][] = [
  [/thali|meals|churma|platter|bandeja|nasi lemak/, thali, "#ffe3c2"],
  [/burger|bun maska/, burger, "#ffe0b5"],
  [/pizza|pide$|lahmacun|flammkuchen|khachapuri|langos/, pizza, "#ffd9c4"],
  [/momos|gyoza|dumpling|mantu|manti|ashak|khinkali|pelmeni|pierogi|kopytka|buuz|tingmo/, momos, "#ffe1cf"],
  [/sushi|kimbap|vine leaves|gravlax/, sushi, "#e4eedd"],
  [/ice cream|kulfi|shave ice|halo halo|kachang/, icecream, "#ffd8dc"],
  [/waffle/, waffle, "#ffe6c0"],
  [/potato pancakes|cabbage rolls|tea leaf/, salad, "#e3f0d0"],
  [/cake|brownie|tiramisu|pudding$|moussaka|poda$|pavlova|cornbread/, cake, "#ffd9da"],
  [/chai|coffee|cappuccino|lassi|buttermilk|soda|mojito|water$|juice|milkshake|cola$|tea$|lemonade|tarik|kahwa|flat white|jigarthanda/, drink, "#ffe2b8"],
  [/jamun|rasmalai|rasgulla|ladoo|katli|halwa|jalebi|churros|baklava|kunafa|sandesh|poli$|chikki|ghevar|payasam|shrikhand|doi$|sticky|meetha|tukda|phirni|firni|pinni|mysore pak|peda|garijalu|zarda|malpua|thekua|khaja$|rasabali|pitha|kheer|mithai|mawa bati|delight|brulee|macarons|chomchom|basbousa|om ali|brigadeiro|con leche|flan$|watalappan|gajrela|alfajores|loukoumades|puff puff|beignets|paczki|nata$|custard|eclair|cinnamon bun|sakkarai/, sweet, "#ffdfd2"],
  [/fruit|smoothie|acai|pineapple$|plantain/, fruit, "#ffe6d9"],
  [/taco|nachos|quesadilla|guacamole|empanadas|arepas|patty|curry puff/, taco, "#ffe7b0"],
  [/fries|banana chips|fish chips|bravas/, fries, "#ffe3b0"],
  [/roll|wrap|burrito$|shawarma$|hot dog|corn dog|churro|gyros|doner|banh mi|lumpia|bratwurst|currywurst|boerewors|choripan|strudel|crepe|blini|croquettes|souvlaki/, roll_, "#ffe5c8"],
  [/sandwich|toast|garlic bread|croque|rarebit|smorrebrod|croissant|pastry|scones|po boy|seyal bread|bunny chow|halloumi|con tomate|sheermal|pan de|quiche|pie$|hawawshi/, sandwich, "#ffe9c4"],
  [/vada pav|pav bhaji|misal/, curry, "#ffdfc0"],
  [/dosa|uttapam|pathrode|sarva pindi/, dosa, "#dff0cf"],
  [/idli|medu vada|maddur vada|dahi vada|dahi bara|appam|puttu|hoppers|paniyaram|newari bara|moi moi|litti|bafla|siddu|ragi mudde/, idli, "#dff0cf"],
  [/omelette|egg scramble|bhurji|shakshuka|par eedu|breakfast/, omelette, "#fff0c0"],
  [/biryani|rice|pulao|khichdi|mandi$|bibimbap|pongal|bisi|poha|upma|risotto|paella|jambalaya|plov|polo |polao|khichuri|jollof|bath$|chawal|nasi goreng|bhata|kasha|koshari|couscous|chaufa|pilaf|con pollo/, rice, "#ffe2bd"],
  [/noodles|pasta|ramen|thukpa|pad thai|lasagna|tteokbokki|pho$|laksa|khow suey|mie goreng|mee goreng|kway teow|thenthuk|laphing|spaetzle|bun cha|stroganoff/, noodles, "#ffe0c4"],
  [/salad|buddha|quinoa|bowl|hummus|falafel|ceviche|sauerkraut|greens|singju|tabbouleh/, salad, "#e3f0d0"],
  [/pani puri|sev puri|bhel|dahi puri|chaat|fuchka/, puri, "#ffecc2"],
  [/samosa|kachori|samsa|sambusa|spanakopita|pirozhki|lukhmi|pastilla|shapale|khuushuur|patties|biscuit/, samosa, "#ffe8c6"],
  [/kebab|tikka$|malai tikka|al faham|cafreal|steak|satay|sekuwa|shashlik|suya|skewers|pahadi chicken|inasal|lamb chops|churrasco/, kebab, "#ffdcc6"],
  [/naan|roti|parotta|paratha|bhature|kulch|thepla|thalipeeth|bhakar|puri$|bread|koki|babru|bolani|injera|pita|pakwan|canai|pretzel/, bread, "#ffe9cd"],
  [/fry|fried|wings|manchurian|chilli|65|dhokla|khandvi|handvo|pakora|tempura|fingers|chips|dabeli|potato|bucket|dragon|roast|tandoori|kung pao|vada|fafda|peppers|spring|schnitzel|cordon|kiev|milanesa|coxinha|akara|pisang|fritters|bhaja|tostones|patacones|baje|buns|kees|aloo tuk|sakinalu|cheese bites|farcha|meatballs|adobo|peri peri|jerk|squid|bara$/, fried, "#ffe0bd"],
];

export const FoodArt = memo(function FoodArt({ name }: { name: string }) {
  const plain = name.toLowerCase().replace(/ \(.*\)/, "");
  const [, draw, ground] = KINDS.find(([pattern]) => pattern.test(plain)) ?? [null, curry, "#ffddc4"];
  return (
    <span className="art" style={{ background: ground }} aria-hidden="true">
      <svg viewBox="0 0 120 120">{draw(plain, dice(plain))}</svg>
    </span>
  );
});
