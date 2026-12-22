import { useEffect, useRef, useState } from "react";
import type { ReactNode, Ref } from "react";
import gsap from "gsap";
import { held, isStill, useScene } from "./scene";

/** GST-reported sales, ₹ lakh a month, April 2024 to September 2026: data/synthetic_forecasts/seasonal_spike.csv */
const SALES = [35.4, 34.3, 35.8, 36.4, 35.9, 36, 49.2, 48.7, 36.3, 36.7, 37.2, 45.2, 37.9, 39.7, 38.9, 38.8, 39, 39.9, 53.2, 53.9, 40.8, 40.3, 42.3, 50.9, 41.4, 43.6, 43.5, 41.9, 44.1, 62.5];
/** What the built-in baseline forecaster expects for the last six months (its 80% band). */
const RANGE = [[40.6, 43.1], [42.5, 45.1], [41.7, 44.2], [41.6, 44.1], [41.8, 44.3], [42.8, 45.3]];
const N = SALES.length, ODD = N - 1;
const PEAK = (k: number) => [6, 7, 11].includes(k % 12);
const month = (k: number) => new Date(2024, 3 + k, 1).toLocaleDateString("en-IN", { month: "short", year: "numeric" });

const STAGES = [
  ["Understand", "A request arrives for a light-paperwork loan review. The system works out which business it is about, which papers matter and who decides."],
  ["Analyse", "Thirty months of sales become one picture, and every paper is linked back to the same business."],
  ["Reason", "It learns the yearly rhythm, notes the growth, and finds the one month that breaks the pattern. Then it weighs three explanations."],
  ["Plan", "The doubt becomes a short plan: the proof to ask for, the fair question, and the good news worth keeping."],
  ["Execute", "Nothing leaves until a bank officer authorises it. Then the reply, the request for proof and the record follow."],
  ["Report", "The officer gets the outcome with its evidence. The loan decision is still theirs."],
] as const;

type Mark = { x: number; y: number; w: number; h: number; r: number; c: string };
type Dot = { x: number; y: number; r: number };
const BRONZE = "#7A4520", COPPER = "#C46A22", AMBER = "#F2A442", IVORY = "#FFF1DC";
const clamp = (v: number) => Math.max(0, Math.min(1, v));
const ease = (v: number) => { const c = clamp(v); return c * c * (3 - 2 * c); };
const mix = (a: number, b: number, f: number) => a + (b - a) * f;
const curve = (a: number[], b: number[]) => { const m = (a[0] + b[0]) / 2; return `M${a[0]},${a[1]} C${m},${a[1]} ${m},${b[1]} ${b[0]},${b[1]}`; };
const drop = (a: number[], b: number[]) => { const m = (a[1] + b[1]) / 2; return `M${a[0]},${a[1]} C${a[0]},${m} ${b[0]},${m} ${b[0]},${b[1]}`; };
/** A point on curve(a, b), so marks can travel along the drawn pathway. */
const along = (a: number[], b: number[], f: number) => { const m = (a[0] + b[0]) / 2, g = 1 - f; return [g ** 3 * a[0] + 3 * g * g * f * m + 3 * g * f * f * m + f ** 3 * b[0], (g ** 3 + 3 * g * g * f) * a[1] + (3 * g * f * f + f ** 3) * b[1]]; };

/** Where everything sits, for a wide figure or a phone-sized one. */
function layout(phone: boolean) {
  const W = phone ? 380 : 920, H = phone ? 400 : 560, cx = W / 2;
  const colX = (k: number) => mix(W * 0.06, W * (phone ? 0.94 : 0.92), k / (N - 1));
  const base = H * 0.58, bar = (v: number) => (v / 62.5) * H * 0.46, lineY = (v: number) => mix(H * 0.42, H * 0.1, (v - 32) / 30.5);
  const odd = [colX(ODD), lineY(SALES[ODD])];
  const hub = [cx, H * 0.79], recs = [0.1, 0.3, 0.7, 0.9].map((x) => [W * x, H * 0.79]);
  const whys = [0.17, 0.5, 0.83].map((x) => [W * x, H * 0.69]);
  const from = [W * 0.08, H * 0.5], steps = [0.17, 0.5, 0.83].map((y) => [W * (phone ? 0.34 : 0.5), H * y]);
  const gate = [W * (phone ? 0.3 : 0.38), H * 0.5], outs = [0.2, 0.5, 0.8].map((y) => [W * (phone ? 0.55 : 0.66), H * y]);
  const ring = phone ? [cx, H * 0.29] : [W * 0.3, H * 0.5], R = phone ? 92 : 178;
  const chips = phone ? [[78, 62], [302, 62], [78, 338], [302, 338]] : [[150, 110], [770, 110], [150, 450], [770, 450]];
  const orbit = phone ? [76, 104] : [118, 164];

  const marks: Mark[][] = [
    SALES.map((_, k) => { const a = (k / N) * Math.PI * 4 + (k % 2 ? 0.2 : 0), q = orbit[k % 2]; return { x: cx + Math.cos(a) * q, y: H / 2 + Math.sin(a) * q, w: 7, h: 7, r: 0, c: k % 3 ? COPPER : AMBER }; }),
    SALES.map((v, k) => ({ x: colX(k), y: base - bar(v) / 2, w: phone ? 7 : 16, h: bar(v), r: 0, c: PEAK(k) ? COPPER : k === ODD ? AMBER : BRONZE })),
    SALES.map((v, k) => ({ x: colX(k), y: lineY(v), w: k === ODD ? 15 : PEAK(k) ? 9 : 6, h: k === ODD ? 15 : PEAK(k) ? 9 : 6, r: 0, c: k === ODD ? IVORY : PEAK(k) ? AMBER : COPPER })),
    SALES.map((_, k) => { const [x, y] = along(from, steps[k % 3], 0.14 + (Math.floor(k / 3) / 9) * 0.8); return { x, y, w: phone ? 5 : 8, h: phone ? 5 : 8, r: 45, c: [IVORY, AMBER, COPPER][k % 3] }; }),
    SALES.map((_, k) => {
      if (k < 12) return { x: mix(W * 0.03, gate[0] - (phone ? 40 : 66), k / 11), y: H / 2, w: phone ? 4 : 11, h: 5, r: 0, c: BRONZE };
      const [x, y] = along([gate[0] + (phone ? 34 : 56), H / 2], outs[k % 3], 0.1 + (Math.floor((k - 12) / 3) / 5) * 0.8); return { x, y, w: phone ? 6 : 9, h: phone ? 6 : 9, r: 0, c: AMBER };
    }),
    SALES.map((_, k) => { const a = (k / N) * 360 - 90, q = (a * Math.PI) / 180; return { x: ring[0] + Math.cos(q) * R, y: ring[1] + Math.sin(q) * R, w: k === ODD ? (phone ? 24 : 44) : phone ? 15 : 28, h: phone ? 5 : 8, r: a, c: k === ODD ? IVORY : k >= ODD - 5 ? AMBER : BRONZE }; }),
  ];
  const core: Dot[] = [{ x: cx, y: H / 2, r: phone ? 34 : 52 }, { x: hub[0], y: hub[1], r: phone ? 17 : 24 }, { x: odd[0], y: odd[1], r: phone ? 15 : 22 }, { x: from[0], y: from[1], r: phone ? 17 : 26 }, { x: gate[0], y: gate[1], r: phone ? 30 : 50 }, { x: ring[0], y: ring[1], r: phone ? 68 : 134 }];
  const band = `M${RANGE.map(([, hi], i) => `${colX(24 + i)},${lineY(hi)}`).join("L")}L${[...RANGE].reverse().map(([lo], i) => `${colX(ODD - i)},${lineY(lo)}`).join("L")}Z`;
  const trend = `M${SALES.map((v, k) => `${colX(k)},${lineY(v)}`).join("L")}`;
  return { W, H, phone, colX, base, marks, core, chips, hub, recs, whys, odd, from, steps, gate, outs, ring, R, band, trend, lineY };
}
type Layout = ReturnType<typeof layout>;

/** Draws the figure at any point between stages: t = 0 is Understand, t = 5 is Report. */
function paint(svg: SVGSVGElement, g: Layout, t: number) {
  const i = Math.min(4, Math.floor(t)), f = t - i;
  svg.querySelectorAll<SVGRectElement>(".a-mark").forEach((el, k) => {
    // Marks leave one after another and swing slightly, so the shape flows instead of jumping.
    const a = g.marks[i][k], b = g.marks[i + 1][k], p = ease(f * 1.5 - (k / N) * 0.5), arc = Math.sin(p * Math.PI) * (k % 2 ? 1 : -1) * g.H * 0.07;
    const w = mix(a.w, b.w, p), h = mix(a.h, b.h, p);
    const now = { x: -w / 2, y: -h / 2, width: w, height: h, rx: Math.min(w, h, 8) / 2, fill: gsap.utils.interpolate(a.c, b.c, p), transform: `translate(${mix(a.x, b.x, p) + arc} ${mix(a.y, b.y, p) + arc}) rotate(${mix(a.r, b.r, p)})` };
    for (const [name, v] of Object.entries(now)) el.setAttribute(name, String(v));
  });
  const p = ease(f), a = g.core[i], b = g.core[i + 1];
  svg.querySelector(".a-core")!.setAttribute("transform", `translate(${mix(a.x, b.x, p)} ${mix(a.y, b.y, p)}) scale(${mix(a.r, b.r, p) / 50})`);
  svg.querySelectorAll<SVGGElement>(".a-stage").forEach((el, j) => {
    const see = ease(1.35 - Math.abs(t - j) * 3);
    el.style.opacity = String(see); el.style.visibility = see ? "visible" : "hidden";
    el.setAttribute("transform", `translate(${(j - t) * g.W * 0.07} 0)`);
    el.style.setProperty("--draw", String(1 - ease((t - j + 0.42) / 0.42)));
  });
}

/** A drawn connection with a pulse running along it. */
const Link = ({ d }: { d: string }) => <><path className="a-link" d={d} pathLength={1} /><path className="a-pulse" d={d} pathLength={1} /></>;
/** Two-line label: a small kind above the thing itself. */
const Tag = ({ at, kind, children, anchor = "middle" }: { at: number[]; kind: string; children: ReactNode; anchor?: "start" | "middle" }) => <text x={at[0]} y={at[1]} textAnchor={anchor}><tspan className="a-kind">{kind}</tspan><tspan x={at[0]} dy="1.45em">{children}</tspan></text>;

function Figure({ g, at, svg, onMonth, read }: { g: Layout; at?: number; svg?: Ref<SVGSVGElement>; onMonth?: (k: number) => void; read: number }) {
  const own = useRef<SVGSVGElement>(null);
  useEffect(() => { if (at !== undefined && own.current) paint(own.current, g, at); }, [at, g]);
  const { W, H, phone, chips, hub, recs, whys, odd, from, steps, gate, outs, ring, core } = g, cx = W / 2, low = phone ? 24 : 34;
  const chip = [["The request", "Loan review"], ["The business", "One shop"], ["The papers", "GST, PAN, licence"], ["The limit", "An officer decides"]];
  const outcome = [["One open question", "September 2026, waiting for proof"], ["Growth noted", "Up 14.5% on the year before"], ["History sealed", "Who did what, and when"]];
  return (
    <svg ref={at === undefined ? svg : own} viewBox={`0 0 ${W} ${H}`} className={phone ? "a-fig phone" : "a-fig"} aria-hidden="true"
      onPointerMove={onMonth && ((e) => { const r = e.currentTarget.getBoundingClientRect(), x = ((e.clientX - r.left) / r.width) * W; onMonth(Math.max(0, Math.min(ODD, Math.round(((x - g.colX(0)) / (g.colX(ODD) - g.colX(0))) * ODD)))); })} onPointerLeave={onMonth && (() => onMonth(ODD))}>
      <g className="a-core"><circle className="halo" r="50" /><circle className="ring" r="50" /><circle className="spin" r="62" /></g>
      <g className="a-stage">
        {chips.map((c, i) => <g key={i}><Link d={curve([c[0], c[1] + (c[1] < H / 2 ? low : -low)], [cx + (c[0] < cx ? -1 : 1) * core[0].r, H / 2])} /><Tag at={[c[0], c[1] - 8]} kind={chip[i][0]}>{chip[i][1]}</Tag></g>)}
      </g>
      <g className="a-stage">
        <text x={g.colX(0) - 6} y={H * 0.05} textAnchor="start"><tspan className="a-kind">Sales, month by month</tspan><tspan x={g.colX(0) - 6} dy="1.35em" className="a-num">{month(read)}: ₹{SALES[read].toFixed(1)} lakh</tspan></text>
        <rect className="a-pick" x={g.colX(read) - 1} y={H * 0.13} width="2" height={g.base - H * 0.13} />
        {[0, 12, 24].map((k) => <text key={k} className="a-kind" x={g.colX(k)} y={g.base + 20}>{month(k)}</text>)}
        <Link d={drop([cx, g.base + 28], [cx, hub[1] - core[1].r])} />
        {recs.map((r, i) => <g key={i}><Link d={`M${r[0] + (i < 2 ? 10 : -10)},${r[1]} H${cx + (i < 2 ? -1 : 1) * core[1].r}`} /><circle className="a-node" cx={r[0]} cy={r[1]} r={phone ? 6 : 9} /><text x={r[0]} y={r[1] + 32} textAnchor="middle">{["GST", "PAN", "Udyam", "Licence"][i]}</text></g>)}
        <text x={cx} y={hub[1] + core[1].r + 24} textAnchor="middle">One business</text>
      </g>
      <g className="a-stage">
        <path className="a-band" d={g.band} /><path className="a-trend" d={g.trend} pathLength={1} />
        <text x={g.colX(6)} y={g.lineY(49.2) - 18} textAnchor="middle" className="a-kind">Peaks every year</text>
        <text x={odd[0] - core[2].r - 10} y={odd[1] - 2} textAnchor="end"><tspan className="a-num">₹62.5 lakh</tspan><tspan x={odd[0] - core[2].r - 10} dy="1.4em" className="a-kind">expected 42.8 to 45.3</tspan></text>
        {whys.map((w, i) => <g key={i}><Link d={drop([odd[0], odd[1] + core[2].r], [w[0], w[1] - 10])} /><circle className={i ? "a-node" : "a-node hot"} cx={w[0]} cy={w[1]} r={phone ? 6 : 9} /><Tag at={[w[0], w[1] + low]} kind={i ? "Everyday" : "Worrying"}>{["Overstated sales", "Festival peak", "One bulk order"][i]}</Tag></g>)}
      </g>
      <g className="a-stage">
        <text x={from[0] - (phone ? 16 : 26)} y={from[1] + core[3].r + 24} className="a-kind">1 question</text>
        {steps.map((s, i) => <g key={i}><Link d={curve([from[0] + core[3].r, from[1]], s)} /><circle className={i ? "a-node" : "a-node hot"} cx={s[0]} cy={s[1]} r={phone ? 7 : 11} /><Tag anchor="start" at={[s[0] + low * 0.8, s[1] - 6]} kind={["First, get the proof", "Then, ask fairly", "Keep the good news"][i]}>{(phone ? ["September bank statement", "Festival, or a bulk order?", "14.5% growth in a year"] : ["September return and bank statement", "Was it a festival peak, or a bulk order?", "Sales up 14.5% on the year before"])[i]}</Tag></g>)}
      </g>
      <g className="a-stage">
        <path className="a-lock" d="M-15,1 L-4,12 L17,-11" transform={`translate(${gate[0]} ${gate[1]}) scale(${core[4].r / 42})`} pathLength={1} />
        <Tag at={[gate[0], gate[1] + core[4].r + 30]} kind="Officer">Authorised</Tag>
        {outs.map((o, i) => <g key={i}><Link d={curve([gate[0] + core[4].r, gate[1]], o)} /><circle className="a-node hot" cx={o[0]} cy={o[1]} r={phone ? 7 : 11} /><Tag anchor="start" at={[o[0] + low * 0.8, o[1] - 6]} kind={["Owner", "Proof", "Record"][i]}>{["Reply sent", "Statement requested", "History sealed"][i]}</Tag></g>)}
      </g>
      <g className="a-stage">
        <text x={ring[0]} y={ring[1]} textAnchor="middle"><tspan className="a-big">5 of 6</tspan><tspan x={ring[0]} dy="1.9em">{phone ? "as expected" : "months as expected"}</tspan></text>
        {outcome.map(([a, b], i) => { const x = phone ? W * 0.12 : W * 0.62, y = phone ? H * 0.68 + i * 46 : H * 0.27 + i * 118; return <g key={a}><circle className={i ? "a-node" : "a-node hot"} cx={x} cy={y} r={phone ? 6 : 9} />{i < 2 && <Link d={`M${x},${y + 14} V${y + (phone ? 32 : 104)}`} />}<text x={x + low * 0.8} y={y + 4}><tspan className="a-num">{a}</tspan><tspan x={x + low * 0.8} dy="1.45em" className="a-kind">{b}</tspan></text></g>; })}
      </g>
      {SALES.map((_, k) => <rect className="a-mark" key={k} />)}
    </svg>
  );
}

/** One figure, six shapes: scrolling carries thirty months of sales from a request to a report. */
function Workflow({ phone }: { phone: boolean }) {
  const [g] = useState(() => layout(phone)), [still] = useState(isStill);
  const [on, setOn] = useState(0), [read, setRead] = useState(ODD);
  const svg = useRef<SVGSVGElement>(null), jump = useRef<(i: number) => void>(() => {});
  const ref = useScene((el) => {
    const dial = { v: 0 }, words = gsap.utils.toArray<HTMLElement>(".a-verb span"), says = gsap.utils.toArray<HTMLElement>(".a-say p");
    const draw = () => {
      paint(svg.current!, g, dial.v); setOn(Math.round(dial.v));
      words.forEach((w, i) => gsap.set(w, { yPercent: (i - dial.v) * 115, opacity: 1 - Math.min(1, Math.abs(i - dial.v)) }));
      says.forEach((p, i) => { const d = i - dial.v; gsap.set(p, { y: d * 60, autoAlpha: clamp(1 - Math.abs(d) * 2.6) }); });
      gsap.set(".a-fill", { scaleX: dial.v / 5 });
    };
    draw();
    const tl = gsap.timeline({ scrollTrigger: held(el) }), stops = [0];
    // Each stage rests long enough to be read, then turns into the next.
    STAGES.slice(1).forEach((_, i) => { tl.to(dial, { v: i + 1, duration: 1, ease: "power1.inOut", onUpdate: draw }, `+=${i ? 0.7 : 0.35}`); stops.push(tl.duration() + 0.3); });
    tl.to({}, { duration: 0.7 });
    jump.current = (i) => { const s = tl.scrollTrigger!; window.scrollTo({ top: s.start + (stops[i] / tl.duration()) * (s.end - s.start) + 1, behavior: "smooth" }); };
    if (window.matchMedia("(pointer: fine)").matches) {
      const x = gsap.quickTo(".a-fig", "x", { duration: 0.8 }), y = gsap.quickTo(".a-fig", "y", { duration: 0.8 });
      const move = (e: PointerEvent) => { x((0.5 - e.clientX / window.innerWidth) * 26); y((0.5 - e.clientY / window.innerHeight) * 18); };
      el.addEventListener("pointermove", move);
    }
  });
  return (
    <section className="k-agent" id="workflow" data-tone="dark" ref={ref} aria-label="How FinAI works a request">
      <div className="k-stick"><div className="k-panel">
        <h2>How FinAI works a request</h2>
        {still ? (
          <ol className="a-still">{STAGES.map(([t, d], i) => <li key={t}><h3>{t}</h3><p>{d}</p><Figure g={g} at={i} read={ODD} /></li>)}</ol>
        ) : (
          <>
            <div className="a-copy">
              <div className="a-verb" aria-hidden="true">{STAGES.map(([t]) => <span key={t}>{t}</span>)}</div>
              <div className="a-say" aria-hidden="true">{STAGES.map(([t, d]) => <p key={t}>{d}</p>)}</div>
            </div>
            <Figure g={g} svg={svg} read={read} onMonth={on === 1 ? setRead : undefined} />
            <ol className="a-rail"><li className="a-line" aria-hidden="true"><span className="a-fill" /></li>{STAGES.map(([t, d], i) => (
              <li key={t}><button type="button" className={i <= on ? "done" : ""} aria-current={on === i ? "step" : undefined} aria-label={`${t}. ${d}`} onClick={() => jump.current(i)}><i aria-hidden="true" /><span>{t}</span></button></li>
            ))}</ol>
          </>
        )}
        <p className="a-note">Demo case with made-up sales. The expected range comes from the built-in forecast.</p>
      </div></div>
    </section>
  );
}

export default function Agent() {
  const [phone, setPhone] = useState(() => window.matchMedia("(max-width: 899px)").matches);
  useEffect(() => { const m = window.matchMedia("(max-width: 899px)"), f = () => setPhone(m.matches); m.addEventListener("change", f); return () => m.removeEventListener("change", f); }, []);
  return <Workflow key={String(phone)} phone={phone} />; // a new layout needs a fresh scene
}
