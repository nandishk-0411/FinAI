import { Component, Suspense, lazy, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import { ArrowRight, ArrowUpRight, Landmark, Store, UserCog } from "lucide-react";
import type { Role } from "./api";
import { reduced } from "./anim";
import shopkeeper from "./assets/shopkeeper.jpg";
import salon from "./assets/salon.jpg";

const Hero3D = lazy(() => import("./Hero3D"));
gsap.registerPlugin(ScrollTrigger);

export type Go = (mode: "in" | "up", role: Role) => void;

const PORTALS = [
  { role: "owner", label: "Business Owner", Icon: Store },
  { role: "officer", label: "Officer", Icon: Landmark },
  { role: "manager", label: "Manager", Icon: UserCog },
] as const;
const LINKS = [["product", "Product"], ["banking", "Business Banking"], ["solutions", "Solutions"], ["about", "About"]] as const;

// Buttons, not #anchors: the app's router owns the URL hash.
const to = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: reduced() ? "auto" : "smooth" });
const Jump = ({ id, children }: { id: string; children: ReactNode }) => <button type="button" className="f-link" onClick={() => to(id)}>{children}</button>;
const inr = (n: number) => "₹" + n.toLocaleString("en-IN");
/** A figure that counts up to its new value instead of jumping. */
function Money({ n }: { n: number }) {
  const [v, setV] = useState(reduced() ? n : 0);
  const from = useRef(v);
  useEffect(() => {
    if (reduced()) { setV(n); return; }
    const a = from.current, t0 = performance.now();
    let raf = requestAnimationFrame(function step(t) {
      const k = Math.min(1, Math.max(0, (t - t0) / 700));
      from.current = Math.round(a + (n - a) * (1 - (1 - k) ** 3)); setV(from.current);
      if (k < 1) raf = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(raf);
  }, [n]);
  return <>{inr(v)}</>;
}

const TICKER = ["Intelligent insights", "Account management", "Smart transactions", "Financial analytics", "Cash-flow visibility", "Business intelligence"];
const Ticker = () => (
  <div className="f-ticker" aria-hidden="true"><div>{[...TICKER, ...TICKER].map((t, i) => <span key={i}>{t}<i /></span>)}</div></div>
);

/** Pointer light across the page, and a gentle 3D tilt on anything marked data-tilt. */
function usePointerMotion(root: React.RefObject<HTMLDivElement | null>) {
  useEffect(() => {
    const el = root.current;
    if (!el || reduced() || window.matchMedia("(pointer: coarse)").matches) return;
    let last: HTMLElement | null = null;
    const move = (e: PointerEvent) => {
      el.style.setProperty("--mx", `${e.clientX}px`); el.style.setProperty("--my", `${e.clientY}px`);
      const t = (e.target as HTMLElement).closest<HTMLElement>("[data-tilt]");
      if (last && last !== t) last.style.transform = "";
      last = t;
      if (!t) return;
      const r = t.getBoundingClientRect();
      t.style.transform = `perspective(900px) rotateY(${((e.clientX - r.left) / r.width - 0.5) * 7}deg) rotateX(${(0.5 - (e.clientY - r.top) / r.height) * 7}deg)`;
    };
    el.addEventListener("pointermove", move);
    return () => el.removeEventListener("pointermove", move);
  }, [root]);
}

const Note = () => <p className="f-note">Illustrative preview with made-up figures.</p>;

function webglOk(): boolean {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch { return false; }
}
class Guard extends Component<{ fallback: ReactNode; children: ReactNode }, { bad: boolean }> {
  state = { bad: false };
  static getDerivedStateFromError() { return { bad: true }; }
  render() { return this.state.bad ? this.props.fallback : this.props.children; }
}

function Nav({ go }: { go: Go }) {
  const [open, setOpen] = useState(false);
  const [solid, setSolid] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const on = () => setSolid(window.scrollY > 24);
    on(); window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  useEffect(() => {
    if (!open) return;
    const off = (e: Event) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", off); document.addEventListener("keydown", off);
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", off); };
  }, [open]);
  return (
    <header className={`f-top ${solid ? "solid" : ""}`}>
      <button type="button" className="f-logo" onClick={() => to("top")} aria-label="KYCBOT home"><i aria-hidden="true" />KYCBOT</button>
      <nav className="f-links" aria-label="Page sections">{LINKS.map(([id, l]) => <Jump key={id} id={id}>{l}</Jump>)}</nav>
      <div className="f-actions" ref={box}>
        <button type="button" className="f-link" aria-expanded={open} aria-controls="portals" onClick={() => setOpen(!open)}>Login</button>
        <button type="button" className="f-btn sm" onClick={() => go("up", "owner")}>Get Started</button>
        {open && (
          <nav className="f-portals" id="portals" aria-label="Sign in to a portal">
            {PORTALS.map(({ role, label, Icon }) => (
              <button key={role} type="button" onClick={() => go("in", role)} aria-label={`${label} portal sign in`}>
                <Icon size={17} aria-hidden="true" />{label}<ArrowUpRight size={15} aria-hidden="true" />
              </button>
            ))}
          </nav>
        )}
      </div>
    </header>
  );
}

function Hero({ go }: { go: Go }) {
  const [gl] = useState(webglOk);
  const [show, setShow] = useState(false);
  useEffect(() => { const t = setTimeout(() => setShow(true), 50); return () => clearTimeout(t); }, []); // load three after first paint
  const fallback = <div className="f-orb" />;
  return (
    <section className="f-hero" id="top" aria-label="Welcome">
      <div className="f-hero-object" role="img" aria-label="A faceted amber core linked into a network of financial connections">
        {gl && show ? <Guard fallback={fallback}><Suspense fallback={fallback}><Hero3D still={reduced()} /></Suspense></Guard> : fallback}
      </div>
      <div className="f-hero-copy">
        <h1>
          {["Business banking,", "intelligently reimagined."].map((line) => <span className="f-line" key={line}><span>{line}</span></span>)}
        </h1>
        <p>Powerful financial tools, intelligent insights and seamless banking experiences designed around the people building businesses.</p>
        <div className="f-cta">
          <button type="button" className="f-btn" onClick={() => go("up", "owner")}>Get Started <ArrowRight size={17} aria-hidden="true" /></button>
          <button type="button" className="f-btn ghost" onClick={() => to("about")}>Explore KYCBOT</button>
        </div>
      </div>
    </section>
  );
}

function People() {
  const words = "Behind every account is someone who opened the shutters this morning. KYCBOT does the paperwork arithmetic, so a person can spend the time on the person.".split(" ");
  return (
    <section className="f-people" id="about" aria-label="About KYCBOT">
      <figure className="f-photo" data-tilt><img src={shopkeeper} alt="A shop owner smiling as a customer pays at the counter" loading="lazy" /></figure>
      <div className="f-people-copy">
        <p className="f-words">{words.map((w, i) => <span key={i}>{w} </span>)}</p>
        <p className="f-people-foot" data-reveal>Software reads, checks and explains. A bank officer decides. That line does not move.</p>
      </div>
    </section>
  );
}

const INSIGHTS = [
  { t: "Invoice INV-113", n: "The written total is ₹1,000 above quantity × rate.", a: "Ask for the printed tax invoice." },
  { t: "Trade licence", n: "Expires in 41 days.", a: "Renew before the next review." },
  { t: "Monthly sales", n: "October sits well above the expected range.", a: "A festival order book would explain it." },
];
const ACCOUNTS = [["Current account", 1284500], ["GST reserve", 312000], ["Payroll", 468200]] as const;
const TXNS = [
  { who: "Sharma Steel Supply", tag: "Supplier", amt: -86400 },
  { who: "Lakeshore Retail", tag: "Customer", amt: 142000 },
  { who: "GST payment", tag: "Tax", amt: -38250 },
  { who: "Orchard Café", tag: "Customer", amt: 26800 },
  { who: "Fabric House", tag: "Supplier", amt: -54000 },
];

function Product() {
  const [ins, setIns] = useState(0);
  const [hidden, setHidden] = useState<string[]>([]);
  const [tag, setTag] = useState("All");
  const total = ACCOUNTS.filter(([n]) => !hidden.includes(n)).reduce((s, [, v]) => s + v, 0);
  return (
    <section className="f-product" id="product" aria-label="Product">
      <header data-reveal><h2>Intelligence you can<br />point to.</h2><p>Every insight names the line it came from and the next thing to do.</p></header>

      <article className="f-insight" data-reveal>
        <div><h3>Intelligent financial insights</h3>
          <ul>{INSIGHTS.map((x, i) => <li key={x.t}><button type="button" aria-pressed={ins === i} onClick={() => setIns(i)}>{x.t}</button></li>)}</ul>
        </div>
        <blockquote aria-live="polite" key={ins} data-tilt><p>{INSIGHTS[ins].n}</p><footer>{INSIGHTS[ins].a}</footer></blockquote>
      </article>

      <article className="f-accounts" data-reveal>
        <div className="f-total"><span>Across accounts</span><b data-tilt><Money n={total} /></b></div>
        <div>
          <h3>Business account management</h3>
          <div className="f-bar" aria-hidden="true">{ACCOUNTS.map(([n, v]) => <i key={n} style={{ flexGrow: hidden.includes(n) ? 0.001 : v }} />)}</div>
          {ACCOUNTS.map(([n, v]) => (
            <label key={n}><input type="checkbox" checked={!hidden.includes(n)} onChange={() => setHidden(hidden.includes(n) ? hidden.filter((h) => h !== n) : [...hidden, n])} /><span>{n}</span><em>{inr(v)}</em></label>
          ))}
        </div>
      </article>

      <article className="f-txns" data-reveal>
        <div className="f-txns-head"><h3>Smart transactions</h3>
          <div role="group" aria-label="Filter transactions">{["All", "Customer", "Supplier", "Tax"].map((t) => <button type="button" key={t} aria-pressed={tag === t} onClick={() => setTag(t)}>{t}</button>)}</div>
        </div>
        <ul>{TXNS.filter((t) => tag === "All" || t.tag === tag).map((t) => <li key={t.who}><span>{t.who}</span><small>{t.tag}</small><b className={t.amt > 0 ? "in" : ""}>{t.amt > 0 ? "+" : "−"}{inr(Math.abs(t.amt))}</b></li>)}</ul>
      </article>
      <Note />
    </section>
  );
}

const FLOW = [42, 47, 44, 55, 52, 63, 58, 71, 69, 80, 77, 90];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const PATH = FLOW.map((v, i) => `${i ? "L" : "M"}${(i / 11) * 1000},${300 - v * 3}`).join(" ");

function CashFlow() {
  const [m, setM] = useState(11);
  return (
    <section className="f-flow" id="banking" aria-label="Business Banking">
      <div className="f-flow-head">
        <h2>Cash flow,<br />seen coming.</h2>
        <div><span>Closing position, {MONTHS[m]}</span><b><Money n={FLOW[m] * 14500} /></b></div>
      </div>
      <svg viewBox="0 0 1000 300" preserveAspectRatio="none" role="img" aria-label={`Sample cash position over a year, ${MONTHS[m]} selected`}>
        <defs><linearGradient id="fill" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#E88F36" stopOpacity=".42" /><stop offset="1" stopColor="#E88F36" stopOpacity="0" /></linearGradient></defs>
        <path d={`${PATH} L1000,300 L0,300 Z`} fill="url(#fill)" />
        <path className="f-stroke" d={PATH} pathLength={1} fill="none" stroke="#F2A442" strokeWidth="2.5" vectorEffect="non-scaling-stroke" />
        <line x1={(m / 11) * 1000} x2={(m / 11) * 1000} y1="0" y2="300" stroke="#F1E8D9" strokeOpacity=".5" vectorEffect="non-scaling-stroke" />
      </svg>
      <input type="range" min={0} max={11} value={m} onChange={(e) => setM(+e.target.value)} aria-label="Month" aria-valuetext={MONTHS[m]} />
      <div className="f-months" aria-hidden="true">{MONTHS.map((x) => <span key={x}>{x}</span>)}</div>
      <p><strong>Cash-flow visibility.</strong> Drag through the year and see where the quiet months are before they arrive.</p>
      <Note />
    </section>
  );
}

const SIGNALS = [
  ["Sales", "Trend against the expected range", 180, 40], ["Suppliers", "Who you pay, and how regularly", 320, 130],
  ["Tax", "GST records compared with invoices", 270, 285], ["Licences", "What is valid and what expires soon", 90, 285], ["Identity", "Registration numbers checked by rule", 40, 130],
] as const;

function Solutions() {
  const [sig, setSig] = useState(0);
  const [bar, setBar] = useState(9);
  return (
    <section className="f-solutions" id="solutions" aria-label="Solutions">
      <div className="f-analytics" data-reveal>
        <h2>Analytics without the dashboard noise.</h2>
        <h3>Financial analytics</h3>
        <div className="f-columns" data-tilt>{FLOW.map((v, i) => <button type="button" key={i} aria-pressed={bar === i} aria-label={`${MONTHS[i]}: ${inr(v * 9800)}`} onClick={() => setBar(i)} onPointerEnter={() => setBar(i)} style={{ height: `${v}%` }} />)}</div>
        <p className="f-readout"><span>{MONTHS[bar]} sales</span><b><Money n={FLOW[bar] * 9800} /></b></p>
      </div>
      <div className="f-signals" data-reveal>
        <h3>Business financial intelligence</h3>
        <div className="f-web" data-tilt>
          <svg viewBox="0 0 360 330" aria-hidden="true">{SIGNALS.map(([n, , x, y], i) => <line key={n} x1="180" y1="170" x2={x} y2={y} className={sig === i ? "on" : ""} />)}<circle cx="180" cy="170" r="30" /></svg>
          {SIGNALS.map(([n, , x, y], i) => <button type="button" key={n} aria-pressed={sig === i} onClick={() => setSig(i)} onPointerEnter={() => setSig(i)} style={{ left: `${x / 3.6}%`, top: `${y / 3.3}%` }}>{n}</button>)}
        </div>
        <p aria-live="polite">{SIGNALS[sig][1]}</p>
        <Note />
      </div>
    </section>
  );
}

const SECURITY = [
  ["Private document vault", "Originals sit in storage only the server can open."],
  ["Two-step sign-in", "Optional two-factor authentication, with role-based access."],
  ["Personal details hidden", "Names, ID numbers and phones are masked before AI helpers see a page."],
  ["Tamper-evident history", "Every action is written to a chain that shows any edit."],
  ["People sign off", "Only a bank officer can approve. Software cannot."],
];

export default function FrontDoor({ go }: { go: Go }) {
  const root = useRef<HTMLDivElement>(null);

  usePointerMotion(root);

  useLayoutEffect(() => {
    if (reduced()) return;
    const lenis = new Lenis({ lerp: 0.1 });
    lenis.on("scroll", ScrollTrigger.update);
    const tick = (t: number) => lenis.raf(t * 1000);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);
    const mm = gsap.matchMedia(root);
    mm.add("all", () => {
      gsap.from(".f-line > span", { yPercent: 105, duration: 1.2, ease: "power4.out", stagger: 0.12 });
      gsap.to(".f-hero-object", { yPercent: 18, scale: 1.12, opacity: 0.25, ease: "none", scrollTrigger: { trigger: ".f-hero", start: "top top", end: "bottom top", scrub: true } });
      gsap.to(".f-glow", { yPercent: 60, xPercent: -35, ease: "none", scrollTrigger: { trigger: root.current, start: "top top", end: "bottom bottom", scrub: 1 } });
      gsap.utils.toArray<HTMLElement>("[data-reveal]").forEach((el) => {
        gsap.from(el, { opacity: 0, y: 56, duration: 1, ease: "power3.out", scrollTrigger: { trigger: el, start: "top 85%" } });
      });
      const onView = (trigger: string) => ({ trigger, start: "top 75%" });
      gsap.to(".f-progress", { scaleX: 1, ease: "none", scrollTrigger: { start: 0, end: "max", scrub: 0.3 } });
      gsap.utils.toArray<HTMLElement>(".f-photo img").forEach((el) => {
        gsap.fromTo(el, { yPercent: -7, scale: 1.18 }, { yPercent: 7, scale: 1.18, ease: "none", scrollTrigger: { trigger: el.parentElement, start: "top bottom", end: "bottom top", scrub: true } });
      });
      gsap.utils.toArray<HTMLElement>(".front h2").forEach((el) => {
        gsap.fromTo(el, { clipPath: "inset(0 100% -20% 0)" }, { clipPath: "inset(0 0% -20% 0)", duration: 1.3, ease: "power3.inOut", scrollTrigger: { trigger: el, start: "top 85%" } });
      });
      gsap.from(".f-columns button", { scaleY: 0, transformOrigin: "bottom", duration: 0.9, stagger: 0.06, ease: "back.out(1.5)", scrollTrigger: onView(".f-columns") });
      gsap.from(".f-txns li", { x: 80, duration: 0.7, stagger: 0.1, ease: "power3.out", scrollTrigger: onView(".f-txns ul") });
      gsap.from(".f-bar i", { scaleX: 0, transformOrigin: "left", duration: 1, stagger: 0.2, ease: "power3.out", scrollTrigger: onView(".f-bar") });
      gsap.from(".f-web button", { scale: 0, duration: 0.6, stagger: 0.1, ease: "back.out(2)", scrollTrigger: onView(".f-web") });
      gsap.from(".f-foot > *", { y: 30, opacity: 0, duration: 0.7, stagger: 0.08, scrollTrigger: { trigger: ".f-foot", start: "top 95%" } });
    });
    // Pinned chapters only where there is room for them.
    mm.add("(min-width: 900px) and (min-height: 640px)", () => {
      gsap.fromTo(".f-words span", { opacity: 0.12 }, { opacity: 1, stagger: 0.1, ease: "none", scrollTrigger: { trigger: ".f-people", start: "top top", end: "+=90%", pin: true, scrub: 0.5 } });
      gsap.fromTo(".f-stroke", { strokeDasharray: 1, strokeDashoffset: 1 }, { strokeDashoffset: 0, ease: "none", scrollTrigger: { trigger: ".f-flow", start: "top top", end: "+=70%", pin: true, scrub: 0.5 } });
    });
    return () => { mm.revert(); gsap.ticker.remove(tick); lenis.destroy(); };
  }, []);

  return (
    <div className="front" ref={root}>
      <div className="f-glow" aria-hidden="true" />
      <div className="f-cursor" aria-hidden="true" />
      <div className="f-progress" aria-hidden="true" />
      <Nav go={go} />
      <main>
        <Hero go={go} />
        <Ticker />
        <People />
        <Product />
        <CashFlow />
        <Ticker />
        <Solutions />
        <section className="f-security" aria-label="Trust and security">
          <div>
            <h2 data-reveal>Quietly<br />protected.</h2>
            <figure className="f-photo" data-reveal><img src={salon} alt="A salon owner taking a payment at the front desk" loading="lazy" /></figure>
          </div>
          <dl>{SECURITY.map(([t, d]) => <div key={t} data-reveal><dt>{t}</dt><dd>{d}</dd></div>)}</dl>
        </section>
        <section className="f-end" aria-label="Get started">
          <h2 data-reveal>You build the business.<br />We keep the figures honest.</h2>
          <div className="f-cta" data-reveal>
            <button type="button" className="f-btn" onClick={() => go("up", "owner")}>Get Started <ArrowRight size={17} aria-hidden="true" /></button>
            <button type="button" className="f-btn ghost" onClick={() => go("in", "owner")}>Sign in</button>
          </div>
        </section>
      </main>
      <footer className="f-foot">
        <div><span className="f-logo"><i aria-hidden="true" />KYCBOT</span><p>Intelligent business banking, designed around people.</p></div>
        <nav aria-label="Product links"><h4>Product</h4><Jump id="product">Insights</Jump><Jump id="product">Accounts</Jump><Jump id="product">Transactions</Jump></nav>
        <nav aria-label="Business banking links"><h4>Business Banking</h4><Jump id="banking">Cash flow</Jump><Jump id="solutions">Analytics</Jump><Jump id="solutions">Intelligence</Jump></nav>
        <nav aria-label="Company"><h4>Company</h4><Jump id="about">About KYCBOT</Jump><a href="https://github.com/nandishk-0411/FinAI" target="_blank" rel="noopener noreferrer">GitHub</a></nav>
        <div><h4>Support</h4><p>Signed-in users: open Help inside your workspace.</p></div>
        <div><h4>Legal</h4><p>KYCBOT is a demonstration project, not a bank. It holds no deposits and moves no money. Use made-up documents only.</p></div>
      </footer>
    </div>
  );
}
