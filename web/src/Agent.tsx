import { useEffect, useRef, useState } from "react";
import type { ReactNode, Ref } from "react";
import gsap from "gsap";
import { held, isStill, useScene } from "./scene";

/** One made-up invoice from upload to decision. 35 × 250 is 8,750; the paper says 9,750. */
const STAGES = [
  ["Receive", "Business Owner", "The owner uploads an invoice and a partnership deed. Both go into private storage and wait for KYCBOT’s own reading worker."],
  ["Protect", "The Reader", "Names, ID numbers and contact details are covered. Officers and AI specialists work from this covered copy."],
  ["Read", "The Reader", "Each value is copied out with the line it came from. This is text recognition, not generative AI: unclear ink is marked, never guessed."],
  ["Check", "Smart Checker — Non-AI", "A fixed rule multiplies 35 by ₹250. The invoice should say ₹8,750. It says ₹9,750, so ₹1,000 needs explaining."],
  ["Explain", "The Investigator and The Case Partner", "One lists the fair explanations and the lines behind them. The other looks at earlier visits by the same business."],
  ["Correct", "Business Owner", "The officer asks for a clearer invoice. The owner replaces that one file, and only that file is read again."],
  ["Decide", "KYC Officer", "The officer reviews the evidence and records a decision with a reason. No AI specialist can take this step."],
] as const;
const N = 30, LAST = STAGES.length - 1;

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
const down = (a: number[], b: number[], f: number) => { const [y, x] = along([a[1], a[0]], [b[1], b[0]], f); return [x, y]; };

/** Where everything sits, for a wide figure or a phone-sized one. */
function layout(phone: boolean) {
  const W = phone ? 380 : 920, H = phone ? 400 : 560, cx = W / 2;
  const box = (x: number, y: number, w: number, h: number) => ({ x: W * x, y: H * y, w: W * w, h: H * h });
  const files = phone ? [box(0.03, 0.2, 0.28, 0.5), box(0.36, 0.2, 0.28, 0.5)] : [box(0.05, 0.2, 0.23, 0.56), box(0.34, 0.2, 0.23, 0.56)];
  const store = [W * (phone ? 0.84 : 0.82), H * 0.45];
  const sheet = phone ? box(0.1, 0.03, 0.8, 0.94) : box(0.2, 0.05, 0.58, 0.9), page = phone ? box(0.02, 0.1, 0.36, 0.8) : box(0.05, 0.1, 0.32, 0.8);
  // Ten written lines, three words each: the invoice as the Reader sees it.
  const word = (b: typeof sheet, k: number) => { const row = Math.floor(k / 3), c = k % 3, w = b.w * [0.2, 0.3, 0.22][c] * (0.75 + ((k * 7) % 5) * 0.06); return { x: b.x + b.w * [0.19, 0.48, 0.8][c], y: b.y + b.h * (0.12 + row * 0.085), w, row, c }; };
  const got = [0.2, 0.5, 0.8].map((y) => [W * (phone ? 0.56 : 0.58), H * y]), rowY = (r: number) => page.y + page.h * (0.12 + r * 0.085);
  const bar = { x: W * 0.05, L: W * (phone ? 0.9 : 0.86), y: [H * 0.36, H * 0.62], h: phone ? 18 : 30 }, unit = (bar.L * 8750) / 9750 / 14, extra = (bar.L * 1000) / 9750 / 2;
  const gap = [bar.x + bar.L - extra, bar.y[1]];
  const doubt = [cx, H * (phone ? 0.36 : 0.32)], whys = [0.17, 0.5, 0.83].map((x) => [W * x, H * 0.7]), sides = [[W * (phone ? 0.2 : 0.12), H * (phone ? 0.12 : 0.24)], [W * (phone ? 0.8 : 0.88), H * (phone ? 0.12 : 0.24)]];
  const ring = [cx, H * (phone ? 0.47 : 0.5)], R = phone ? 88 : 150;
  const gate = [W * (phone ? 0.28 : 0.36), H * 0.5], outs = [0.2, 0.5, 0.8].map((y) => [W * (phone ? 0.52 : 0.62), H * y]);
  const core: Dot[] = [{ x: store[0], y: store[1], r: phone ? 34 : 62 }, { x: sheet.x + sheet.w, y: sheet.y + sheet.h * 0.2, r: phone ? 15 : 30 }, { x: page.x + page.w, y: rowY(5), r: phone ? 9 : 14 }, { x: gap[0], y: gap[1], r: phone ? 28 : 52 }, { x: doubt[0], y: doubt[1], r: phone ? 40 : 66 }, { x: ring[0], y: ring[1], r: phone ? 58 : 96 }, { x: gate[0], y: gate[1], r: phone ? 32 : 54 }];
  const all = Array.from({ length: N }, (_, k) => k);
  const marks: Mark[][] = [
    all.map((k) => { const b = files[k % 2], n = Math.floor(k / 2); return { x: b.x + b.w * (0.12 + 0.38 * (0.62 + ((n * 7) % 5) * 0.09)), y: b.y + b.h * (0.1 + n * 0.058), w: b.w * 0.76 * (0.62 + ((n * 7) % 5) * 0.09), h: phone ? 4 : 6, r: 0, c: n === 0 ? AMBER : k % 2 ? BRONZE : COPPER }; }),
    all.map((k) => { const p = word(sheet, k), hide = p.row === 2 || p.row === 3; return { x: p.x, y: p.y, w: hide ? [p.w, sheet.w * 0.3, 0][p.c] : p.w, h: hide && p.c === 1 ? (phone ? 17 : 26) : phone ? 5 : 8, r: 0, c: hide && p.c === 1 ? AMBER : BRONZE }; }),
    all.map((k) => { const p = word(page, k), hit = p.row >= 4 && p.row <= 6; return { x: p.x, y: p.y, w: p.w, h: hit ? (phone ? 7 : 11) : phone ? 4 : 6, r: 0, c: hit ? AMBER : BRONZE }; }),
    all.map((k) => k < 28 ? { x: bar.x + unit * ((k % 14) + 0.5), y: bar.y[k < 14 ? 0 : 1], w: unit - 2, h: bar.h, r: 0, c: k < 14 ? AMBER : COPPER } : { x: bar.x + unit * 14 + extra * (k - 27.5), y: bar.y[1], w: extra - 2, h: bar.h, r: 0, c: IVORY }),
    all.map((k) => { const g = k % 5, f = 0.16 + (Math.floor(k / 5) / 6) * 0.8, [x, y] = g < 3 ? down([doubt[0], doubt[1] + core[4].r], whys[g], f) : along([sides[g - 3][0], sides[g - 3][1] + (phone ? 28 : 46)], [doubt[0] + (g === 3 ? -1 : 1) * core[4].r, doubt[1]], f); return { x, y, w: phone ? 5 : 8, h: phone ? 5 : 8, r: 45, c: [IVORY, AMBER, COPPER][k % 3] }; }),
    all.map((k) => { const a = (k / N) * 360 - 90, q = (a * Math.PI) / 180; return { x: ring[0] + Math.cos(q) * R, y: ring[1] + Math.sin(q) * R, w: phone ? 14 : 24, h: phone ? 4 : 7, r: a + 90, c: k % 15 < 8 ? AMBER : COPPER }; }),
    all.map((k) => {
      if (k < 12) return { x: mix(W * 0.02, gate[0] - (phone ? 42 : 70), k / 11), y: H / 2, w: phone ? 4 : 11, h: 5, r: 0, c: BRONZE };
      const [x, y] = along([gate[0] + (phone ? 36 : 60), H / 2], outs[k % 3], 0.1 + (Math.floor((k - 12) / 3) / 5) * 0.8); return { x, y, w: phone ? 6 : 9, h: phone ? 6 : 9, r: 0, c: AMBER };
    }),
  ];
  return { W, H, phone, files, store, sheet, page, got, rowY, bar, gap, doubt, whys, sides, ring, R, gate, outs, core, marks };
}
type Layout = ReturnType<typeof layout>;

/** Draws the figure at any point between stages: t = 0 is Receive, t = LAST is Decide. */
function paint(svg: SVGSVGElement, g: Layout, t: number) {
  const i = Math.min(LAST - 1, Math.floor(t)), f = t - i;
  svg.querySelectorAll<SVGRectElement>(".a-mark").forEach((el, k) => {
    // Marks leave one after another and swing slightly, so the shape flows instead of jumping.
    const a = g.marks[i][k], b = g.marks[i + 1][k], p = ease(f * 1.5 - (k / N) * 0.5), arc = Math.sin(p * Math.PI) * (k % 2 ? 1 : -1) * g.H * 0.07;
    const w = mix(a.w, b.w, p), h = mix(a.h, b.h, p);
    const now = { x: -w / 2, y: -h / 2, width: w, height: h, rx: Math.min(w, h, 6) / 2, fill: gsap.utils.interpolate(a.c, b.c, p), transform: `translate(${mix(a.x, b.x, p) + arc} ${mix(a.y, b.y, p) + arc}) rotate(${mix(a.r, b.r, p)})` };
    for (const [name, v] of Object.entries(now)) el.setAttribute(name, String(v));
  });
  const p = ease(f), a = g.core[i], b = g.core[i + 1];
  svg.querySelector(".a-core")!.setAttribute("transform", `translate(${mix(a.x, b.x, p)} ${mix(a.y, b.y, p)}) scale(${mix(a.r, b.r, p) / 50})`);
  svg.querySelectorAll<SVGGElement>(".a-stage").forEach((el) => {
    const j = Number(el.dataset.stage), see = ease(1.35 - Math.abs(t - j) * 3);
    el.style.opacity = String(see); el.style.visibility = see ? "visible" : "hidden";
    el.setAttribute("transform", `translate(${(j - t) * g.W * 0.07} 0)`);
    el.style.setProperty("--draw", String(1 - ease((t - j + 0.42) / 0.42)));
  });
}

/** A drawn connection with a pulse running along it. */
const Link = ({ d }: { d: string }) => <><path className="a-link" d={d} pathLength={1} /><path className="a-pulse" d={d} pathLength={1} /></>;
/** Two-line label: a small kind above the thing itself. */
const Tag = ({ at, kind, children, anchor = "middle", big }: { at: number[]; kind: string; children: ReactNode; anchor?: "start" | "middle" | "end"; big?: boolean }) => <text x={at[0]} y={at[1]} textAnchor={anchor}><tspan className="a-kind">{kind}</tspan><tspan x={at[0]} dy="1.45em" className={big ? "a-num" : undefined}>{children}</tspan></text>;
const Paper = ({ b }: { b: { x: number; y: number; w: number; h: number } }) => <rect className="a-paper" x={b.x} y={b.y} width={b.w} height={b.h} rx="5" />;

function Figure({ g, at, svg }: { g: Layout; at?: number; svg?: Ref<SVGSVGElement> }) {
  const own = useRef<SVGSVGElement>(null);
  useEffect(() => { if (at !== undefined && own.current) paint(own.current, g, at); }, [at, g]);
  const { W, H, phone, files, store, sheet, page, got, rowY, bar, gap, doubt, whys, sides, ring, R, gate, outs, core } = g, low = phone ? 22 : 34;
  const back = (n: number, el: ReactNode) => <g className="a-stage" data-stage={n}>{el}</g>;
  return (
    <svg ref={at === undefined ? svg : own} viewBox={`0 0 ${W} ${H}`} className={phone ? "a-fig phone" : "a-fig"} aria-hidden="true">
      {/* Papers sit behind the marks, which are the writing on them. */}
      {back(0, files.map((b, i) => <Paper key={i} b={b} />))}{back(1, <Paper b={sheet} />)}{back(2, <Paper b={page} />)}
      <g className="a-core"><circle className="halo" r="50" /><circle className="ring" r="50" /><circle className="spin" r="62" /></g>
      {Array.from({ length: N }, (_, k) => <rect className="a-mark" key={k} />)}
      {back(0, <>
        {files.map((b, i) => <Tag key={i} at={[b.x, b.y - (phone ? 26 : 38)]} anchor="start" kind={`File ${i + 1}`}>{["Invoice", phone ? "Deed" : "Partnership deed"][i]}</Tag>)}
        <Link d={curve([files[1].x + files[1].w, store[1]], [store[0] - core[0].r, store[1]])} /><Link d={`M${files[0].x + files[0].w / 2},${files[0].y + files[0].h} C${files[0].x + files[0].w / 2},${H} ${store[0]},${H} ${store[0]},${store[1] + core[0].r}`} />
        <Tag at={[store[0], store[1] - (phone ? 6 : 8)]} kind="Private">storage</Tag>
      </>)}
      {back(1, ["Owner name covered", "PAN covered"].map((t, i) => <text key={t} className="a-kind" x={sheet.x + sheet.w * 0.67} y={sheet.y + sheet.h * (0.12 + (i + 2) * 0.085) + 5}>{phone ? ["Name covered", t][i] : t}</text>))}
      {back(2, got.map((p, i) => <g key={i}><Link d={curve([page.x + page.w, rowY(4 + i)], [p[0] - 14, p[1]])} /><Tag anchor="start" big at={[p[0], p[1] - (phone ? 6 : 10)]} kind={["Quantity, line 5", "Unit rate, line 6", "Written total, line 7"][i]}>{["35", "₹250", "₹9,750"][i]}</Tag></g>))}
      {back(3, <>
        <text x={bar.x} y={bar.y[0] - bar.h}><tspan className="a-kind">35 × ₹250 should be </tspan><tspan className="a-num">₹8,750</tspan></text>
        <text x={bar.x} y={bar.y[1] - bar.h}><tspan className="a-kind">The invoice says </tspan><tspan className="a-num">₹9,750</tspan></text>
        <text x={W * 0.95} y={gap[1] + core[3].r + (phone ? 26 : 38)} textAnchor="end" className="a-num">₹1,000 apart</text>
      </>)}
      {back(4, <>
        <text x={doubt[0]} y={doubt[1] + 6} textAnchor="middle" className="a-num">₹1,000</text>
        {sides.map((p, i) => <g key={i}><Link d={curve([p[0], p[1] + (phone ? 28 : 46)], [doubt[0] + (i ? 1 : -1) * core[4].r, doubt[1]])} /><Tag at={[p[0], p[1] - 6]} kind={["Case Partner", "Evidence"][i]}>{["Earlier visits", "Lines 5, 6 and 7"][i]}</Tag></g>)}
        {whys.map((w, i) => <g key={i}><Link d={drop([doubt[0], doubt[1] + core[4].r], [w[0], w[1] - 10])} /><circle className={i ? "a-node" : "a-node hot"} cx={w[0]} cy={w[1]} r={phone ? 6 : 9} /><Tag at={[w[0], w[1] + low]} kind={i ? "Everyday" : "Worrying"}>{["Total raised", "Digit misread", "Charge unlisted"][i]}</Tag></g>)}
      </>)}
      {back(5, <>
        <Tag at={[ring[0], ring[1] - (phone ? 6 : 10)]} kind="Version 2" big>₹8,750</Tag>
        <Tag at={[ring[0], ring[1] - R - (phone ? 32 : 48)]} kind="Officer">Asks for a clearer copy</Tag><Tag at={[ring[0], ring[1] + R + (phone ? 24 : 34)]} kind="Reader">Reads this file only</Tag>
        <Tag anchor="start" at={[ring[0] + R + (phone ? 14 : 28), ring[1] - 8]} kind="Owner">{phone ? "Sends it" : "Sends a new invoice"}</Tag><Tag anchor="end" at={[ring[0] - R - (phone ? 14 : 28), ring[1] - 8]} kind={phone ? "Checker" : "Smart Checker"}>{phone ? "Adds up" : "35 × ₹250 adds up"}</Tag>
      </>)}
      {back(6, <>
        <path className="a-lock" d="M-15,1 L-4,12 L17,-11" transform={`translate(${gate[0]} ${gate[1]}) scale(${core[6].r / 42})`} pathLength={1} />
        <Tag at={[gate[0], gate[1] + core[6].r + (phone ? 24 : 32)]} kind="KYC Officer">Decides</Tag>
        {outs.map((o, i) => <g key={i}><Link d={curve([gate[0] + core[6].r, gate[1]], o)} /><circle className="a-node hot" cx={o[0]} cy={o[1]} r={phone ? 7 : 11} /><Tag anchor="start" at={[o[0] + low * 0.8, o[1] - 6]} kind={["Owner", "Case", "Audit history"][i]}>{["Told what was decided", "Reason recorded", "Entry added"][i]}</Tag></g>)}
      </>)}
    </svg>
  );
}

/** One figure, seven shapes: scrolling carries a single invoice from upload to a person's decision. */
function Workflow({ phone }: { phone: boolean }) {
  const [g] = useState(() => layout(phone)), [still] = useState(isStill);
  const [on, setOn] = useState(0);
  const svg = useRef<SVGSVGElement>(null), jump = useRef<(i: number) => void>(() => {});
  const ref = useScene((el) => {
    const dial = { v: 0 }, words = gsap.utils.toArray<HTMLElement>(".a-verb span"), says = gsap.utils.toArray<HTMLElement>(".a-say p");
    const draw = () => {
      paint(svg.current!, g, dial.v); setOn(Math.round(dial.v));
      words.forEach((w, i) => gsap.set(w, { yPercent: (i - dial.v) * 115, opacity: 1 - Math.min(1, Math.abs(i - dial.v)) }));
      says.forEach((p, i) => { const d = i - dial.v; gsap.set(p, { y: d * 60, autoAlpha: clamp(1 - Math.abs(d) * 2.6) }); });
      gsap.set(".a-fill", { scaleX: dial.v / LAST });
    };
    draw();
    const tl = gsap.timeline({ scrollTrigger: held(el) }), stops = [0];
    // Each stage rests long enough to be read, then turns into the next.
    STAGES.slice(1).forEach((_, i) => { tl.to(dial, { v: i + 1, duration: 1, ease: "power1.inOut", onUpdate: draw }, `+=${i ? 0.7 : 0.35}`); stops.push(tl.duration() + 0.3); });
    tl.to({}, { duration: 0.7 });
    jump.current = (i) => { const s = tl.scrollTrigger!; window.scrollTo({ top: s.start + (stops[i] / tl.duration()) * (s.end - s.start) + 1, behavior: "smooth" }); };
    if (window.matchMedia("(pointer: fine)").matches) {
      const x = gsap.quickTo(".a-fig", "x", { duration: 0.8 }), y = gsap.quickTo(".a-fig", "y", { duration: 0.8 });
      el.addEventListener("pointermove", (e: PointerEvent) => { x((0.5 - e.clientX / window.innerWidth) * 26); y((0.5 - e.clientY / window.innerHeight) * 18); });
    }
  });
  return (
    <section className="k-agent" id="workflow" data-tone="dark" ref={ref} aria-label="One invoice, from upload to decision">
      <div className="k-stick"><div className="k-panel">
        <h2>One invoice, from upload to decision</h2>
        {still ? (
          <ol className="a-still">{STAGES.map(([t, w, d], i) => <li key={t}><h3>{t}</h3><p><b>{w}</b>{d}</p><Figure g={g} at={i} /></li>)}</ol>
        ) : (
          <>
            <div className="a-copy">
              <div className="a-verb" aria-hidden="true">{STAGES.map(([t]) => <span key={t}>{t}</span>)}</div>
              <div className="a-say" aria-hidden="true">{STAGES.map(([t, w, d]) => <p key={t}><b>{w}</b>{d}</p>)}</div>
            </div>
            <Figure g={g} svg={svg} />
            <ol className="a-rail"><li className="a-line" aria-hidden="true"><span className="a-fill" /></li>{STAGES.map(([t, w, d], i) => (
              <li key={t}><button type="button" className={i <= on ? "done" : ""} aria-current={on === i ? "step" : undefined} aria-label={`${t}. ${w}. ${d}`} onClick={() => jump.current(i)}><i aria-hidden="true" /><span>{t}</span></button></li>
            ))}</ol>
          </>
        )}
        <p className="a-note">Illustrative demonstration with a made-up invoice. Not a live case.</p>
      </div></div>
    </section>
  );
}

export default function Agent() {
  const [phone, setPhone] = useState(() => window.matchMedia("(max-width: 899px)").matches);
  useEffect(() => { const m = window.matchMedia("(max-width: 899px)"), f = () => setPhone(m.matches); m.addEventListener("change", f); return () => m.removeEventListener("change", f); }, []);
  return <Workflow key={String(phone)} phone={phone} />; // a new layout needs a fresh scene
}
