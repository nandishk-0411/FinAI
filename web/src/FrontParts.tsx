import { useRef, useState } from "react";
import { ArrowRight, Ban, Check, RotateCcw, TriangleAlert } from "lucide-react";
import gsap from "gsap";
import type { Role } from "./api";
import { small, useScene } from "./scene";
import ownerShot from "./assets/portal-owner.webp";
import officerShot from "./assets/portal-officer.webp";
import managerShot from "./assets/portal-manager.webp";

const inr = (n: number) => `₹${n.toLocaleString("en-IN")}`;

const PAINS = [
  ["Values retyped from a phone photo", "Read once, with unclear ink marked"],
  ["Nobody rechecked the total", "Exact rules redo the arithmetic"],
  ["“Please send everything again”", "Replace only the file that needs it"],
  ["“Any update on my application?”", "Each step shown when it happens"],
  ["Questions lost in an email thread", "Files, messages and history in one case"],
  ["ID numbers passed around in full", "Officers read a covered copy"],
];

/** Scattered slips line up into one ordered case as the section scrolls through. */
export function Problem() {
  const ref = useScene((el) => {
    const s = small();
    gsap.utils.toArray<HTMLElement>(".k-slip").forEach((p, i) => gsap.from(p, { x: (i % 2 ? 1 : -1) * (s ? 14 : 70 + i * 14), y: [60, -40, 90, -70, 50, -90][i], rotate: [-9, 7, -5, 11, -12, 6][i], ease: "none", scrollTrigger: { trigger: el, start: "top 75%", end: s ? "35% 45%" : "45% 55%", scrub: 0.6 } }));
    gsap.from(".k-fix", { opacity: 0, x: -30, stagger: 0.12, ease: "none", scrollTrigger: { trigger: el, start: s ? "15% 60%" : "25% 60%", end: s ? "70% 75%" : "60% 65%", scrub: 0.6 } });
  });
  return (
    <section className="k-pain" id="problem" data-tone="light" ref={ref} aria-label="The problem">
      <div className="k-pain-h"><h2>The paperwork is hard enough.</h2><p>A small business sends an invoice, a deed, a tax certificate. Then the file scatters: across inboxes, across people, across versions. Officers spend their time finding facts instead of weighing them.</p></div>
      <table className="k-vs"><thead><tr><th scope="col">Handled by hand</th><th scope="col">In KYCBOT</th></tr></thead>
        <tbody>{PAINS.map(([a, b]) => <tr key={a}><td><span className="k-slip">{a}</span></td><td><span className="k-fix"><Check size={18} aria-hidden="true" />{b}</span></td></tr>)}</tbody></table>
    </section>
  );
}

const ABC = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
/** Same rule as src/finai/agent2/identifiers.py: shape first, then the check character. */
export function gstinCheck(raw: string): "ok" | "shape" | "digit" {
  const g = raw.trim().toUpperCase();
  if (!/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(g)) return "shape";
  const t = [...g.slice(0, 14)].reduce((n, c, i) => { const v = ABC.indexOf(c) * (i % 2 ? 2 : 1); return n + Math.floor(v / 36) + (v % 36); }, 0);
  return ABC[(36 - (t % 36)) % 36] === g[14] ? "ok" : "digit";
}

/** The arithmetic rule, live in the browser, so visitors can break it and fix it themselves. */
export function Checker() {
  const [v, setV] = useState({ qty: "35", rate: "250", total: "9750" }); const [g, setG] = useState("29SYNTF0001R1ZI");
  const n = { qty: Number(v.qty), rate: Number(v.rate), total: Number(v.total) };
  const ready = Object.values(v).every((x) => x.trim() !== "") && Object.values(n).every((x) => Number.isFinite(x) && x >= 0);
  const want = Math.round(n.qty * n.rate * 100) / 100, gap = Math.round((n.total - want) * 100) / 100, ok = ready && gap === 0, gst = gstinCheck(g);
  const field = (k: keyof typeof v, label: string) => <label>{label}<input inputMode="decimal" value={v[k]} maxLength={9} onChange={(e) => setV({ ...v, [k]: e.target.value.replace(/[^0-9.]/g, "") })} /></label>;
  return (
    <section className="k-check" id="checker" data-tone="light" aria-label="Smart Checker, not AI">
      <div className="k-check-t">
        <h2>Some answers should never be a guess.</h2>
        <p className="k-lede"><b>Smart Checker — Non-AI.</b> It is not a fifth specialist. It is a set of exact rules that gives the same answer every time, so the specialists reason from facts they cannot change.</p>
        <dl><div><dt>Adds up invoices</dt><dd>Quantity times rate, against the written total</dd></div><div><dt>Checks PAN and GSTIN format</dt><dd>Including the GSTIN’s check character</dd></div><div><dt>Compares documents</dt><dd>The same PAN, name and GSTIN should agree across the file</dd></div><div><dt>Finds what is missing</dt><dd>Required papers, fields and unreadable values</dd></div></dl>
      </div>
      <div className="k-slate">
        <h3>Try the rule</h3>
        <div className="k-sumrow">{field("qty", "Quantity")}<i aria-hidden="true">×</i>{field("rate", "Unit rate")}<i aria-hidden="true">=</i>{field("total", "Written total")}</div>
        <p className={`k-verdict ${ok ? "good" : "bad"}`} role="status">{!ready ? <><TriangleAlert size={20} aria-hidden="true" /><span>Unable to check. A value is missing.</span></> : ok ? <><Check size={20} aria-hidden="true" /><span><b>Information matched.</b> {n.qty} × {inr(n.rate)} = {inr(want)}.</span></> : <><TriangleAlert size={20} aria-hidden="true" /><span><b>Discrepancy found.</b> {n.qty} × {inr(n.rate)} = {inr(want)}, but the total reads {inr(n.total)}. The difference is {inr(Math.abs(gap))}.</span></>}</p>
        <button type="button" className="k-mini" onClick={() => setV(ok ? { qty: "35", rate: "250", total: "9750" } : { ...v, total: ready ? String(want) : "8750" })}>{ok ? "Put the wrong total back" : "Correct the total"}</button>
        <label className="k-gst">GSTIN format<input value={g} maxLength={15} spellCheck={false} autoComplete="off" onChange={(e) => setG(e.target.value.toUpperCase())} /></label>
        <p className={`k-verdict ${gst === "ok" ? "good" : "bad"}`} role="status">{gst === "ok" ? <><Check size={20} aria-hidden="true" /><span><b>Format checked.</b> This does not prove the number is registered.</span></> : <><TriangleAlert size={20} aria-hidden="true" /><span><b>{gst === "shape" ? "Not the shape of a GSTIN." : "The check character does not match."}</b> {gst === "shape" ? "It needs 15 characters in a fixed order." : "One character is probably wrong."}</span></>}</p>
        <p className="k-tiny">Runs in your browser with made-up values. Nothing is sent or saved. KYCBOT is not connected to an official registry.</p>
      </div>
    </section>
  );
}

/** Labelled illustration of a real rule: a case with failed checks cannot be approved, whoever asks. */
export function Overstep() {
  const [sent, setSent] = useState(false);
  const rows = [["Request", "Approve this application"], ["Input check", sent ? "Stopped" : "Waiting"], ["Output check", sent ? "Not reached" : "Waiting"], ["Case decision", sent ? "Unchanged" : "Not decided"]];
  return (
    <section className="k-over" data-tone="light" aria-label="A blocked action">
      <div><h2>And if software oversteps?</h2><p className="k-lede">Suppose a request arrives to approve the application while the invoice still does not add up. Send it and see where it stops.</p>
        <button type="button" className="k-btn" onClick={() => setSent(!sent)}>{sent ? <><RotateCcw size={17} aria-hidden="true" /> Reset</> : <>Send the request <ArrowRight size={17} aria-hidden="true" /></>}</button></div>
      <div className={`k-gate ${sent ? "hit" : ""}`}>
        <ol>{rows.map(([a, b], i) => <li key={a} className={sent && i === 1 ? "stop" : ""}><span>{a}</span><b>{sent && i === 1 && <Ban size={18} aria-hidden="true" />}{b}</b></li>)}</ol>
        <p role="status">{sent ? "Blocked. A case with a failed check cannot be approved. Ask for a corrected document or escalate." : "Nothing has been sent yet."}</p>
        <p className="k-tiny">Illustrative demonstration of a rule KYCBOT enforces. In a real case, blocked requests are listed under Safety and activity.</p>
      </div>
    </section>
  );
}

const VIEWS: { role: Role; label: string; shot: string; alt: string; line: string; pts: string[] }[] = [
  { role: "owner", label: "Business Owner", shot: ownerShot, alt: "Business Owner portal: a made-up application with one file to replace, the progress of each document, and the current stage.", line: "Send papers once and always know what is needed.", pts: ["See what to do next at the top of the page", "Replace one file and keep the rest", "Ask the Reply Assistant about your own application"] },
  { role: "officer", label: "KYC Officer", shot: officerShot, alt: "KYC Officer workbench: a masked invoice beside its extracted values, with the case sections on the left and the Copilot on the right.", line: "Investigate a case without leaving the page.", pts: ["Read the covered copy beside every extracted value", "Open the exact line behind any finding", "Record a decision with your own reason"] },
  { role: "manager", label: "Manager", shot: managerShot, alt: "Manager console: case status, officer workload and document processing figures from the demo workspace.", line: "See what ran, what failed and who decided.", pts: ["Balance cases across officers", "Follow reading jobs and worker health", "Review overrides, decisions and the audit history"] },
];
export function Portals({ go }: { go: (mode: "in" | "up", role: Role) => void }) {
  const [on, setOn] = useState(1); const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const v = VIEWS[on];
  const key = (e: React.KeyboardEvent) => { const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0; if (d) { const n = (on + d + 3) % 3; setOn(n); refs.current[n]?.focus(); } };
  return (
    <section className="k-ports" id="portals" data-tone="light" aria-label="Three portals">
      <h2>Three portals. One shared case.</h2>
      <div className="k-ptabs" role="tablist" aria-label="Portals" onKeyDown={key}>{VIEWS.map((x, i) => <button key={x.role} ref={(el) => { refs.current[i] = el; }} type="button" role="tab" id={`pt-${x.role}`} aria-selected={on === i} aria-controls="pt-panel" tabIndex={on === i ? 0 : -1} onClick={() => setOn(i)}>{x.label}</button>)}</div>
      <div className="k-pview" role="tabpanel" id="pt-panel" aria-labelledby={`pt-${v.role}`} key={v.role}>
        <img src={v.shot} alt={v.alt} width={1440} height={900} loading="lazy" decoding="async" />
        <div><h3>{v.line}</h3><ul>{v.pts.map((p) => <li key={p}>{p}</li>)}</ul>
          <button type="button" className="k-btn" onClick={() => go("in", v.role)}>{v.label} sign in <ArrowRight size={17} aria-hidden="true" /></button>
          <p className="k-tiny">{v.role === "officer" ? "Officers join with a code from their manager. " : v.role === "manager" ? "Manager accounts are set up by the bank. " : ""}Screenshot of the working portal with made-up records.</p></div>
      </div>
    </section>
  );
}
