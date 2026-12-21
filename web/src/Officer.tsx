import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, BadgeCheck, Eye, EyeOff, Inbox as InboxIcon, RefreshCw, ShieldAlert } from "lucide-react";
import { Area, CartesianGrid, ComposedChart, Legend, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, errText, isAbort, type App, type Forecast, type OfficerApp, type RDoc, type RField, type Session, type Snippet } from "./api";
import { CHECK_NAME, JOURNEY, checkPill, fmtDate, money, pillFor } from "./plain";
import { Drawer, Empty, Hero, Pill, Stat, Stepper } from "./ui";
import Chat from "./Chat";
import { OfficerAi } from "./AiPanels";
import { UNREAD, clean, pretty } from "./text";
import { Decision, Partner, Safety, Story } from "./OfficerMore";
import DocViewer, { type Cite } from "./DocViewer";

export const isSettled = (d: OfficerApp, file: string, f: RField) => d.overrides.some((o) => o.source_file === file && o.line === f.line && o.field === f.name);

const TABS = ["Original Files", "Paper Review", "AI Extraction", "Numbers & Rules", "Story & Agreements", "History, Call Guide & Sign-Off", "Case Chat & Draft Replies", "Safety & Activity"] as const;
type Tab = (typeof TABS)[number];

export default function Officer({ s, offline, id, open }: { s: Session; offline: boolean; id: string | null; open: (id: string | null) => void }) {
  const [apps, setApps] = useState<App[] | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.appList(s).then(setApps).catch((x) => { if (!isAbort(x)) setErr(errText(x)); }), [s]);
  useEffect(() => { void load(); }, [load]);
  if (id) return <Case s={s} id={id} offline={offline} onBack={() => { open(null); void load(); }} />;
  return <Inbox apps={apps} err={err} onOpen={open} />;
}

function Inbox({ apps, err, onOpen }: { apps: App[] | null; err: string; onOpen: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [journey, setJourney] = useState("");
  const [status, setStatus] = useState("");
  const tone = (a: App) => pillFor(a.verdict, a.unreadable).label;
  const count = (l: string) => (apps ?? []).filter((a) => tone(a) === l).length;
  const list = useMemo(
    () => (apps ?? []).filter((a) =>
      (!q || (a.business_name + a.id).toLowerCase().includes(q.toLowerCase())) && (!journey || a.journey_type === journey) &&
      (!status || tone(a) === status))
      .sort((x, y) => ["Blocked — Fix Needed", "Blurry — Needs New Photo", "Worth a Look", "Checks Out", "Not checked yet"].indexOf(tone(x)) - ["Blocked — Fix Needed", "Blurry — Needs New Photo", "Worth a Look", "Checks Out", "Not checked yet"].indexOf(tone(y))),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [apps, q, journey, status],
  );
  const pick = (l: string) => setStatus(status === l ? "" : l);
  return (
    <div className="stack">
      <Hero eyebrow="Bank Officer" title="Your desk today" sub="Every case shows what was read, what the numbers say and what is worth a question. You decide. Software never does." kind="blue" />
      <div className="stat-row">
        <Stat Icon={InboxIcon} n={apps?.length ?? 0} label="Files in your inbox" tone="blue" onClick={() => setStatus("")} />
        <Stat Icon={ShieldAlert} n={count("Blocked — Fix Needed")} label="Blocked, fix needed" tone="rose" onClick={() => pick("Blocked — Fix Needed")} active={status === "Blocked — Fix Needed"} />
        <Stat Icon={Eye} n={count("Worth a Look")} label="Worth a look" tone="sun" onClick={() => pick("Worth a Look")} active={status === "Worth a Look"} />
        <Stat Icon={BadgeCheck} n={count("Checks Out")} label="Checks out" tone="mint" onClick={() => pick("Checks Out")} active={status === "Checks Out"} />
      </div>
      <section className="card">
        <div className="row wrap">
          <div className="grow"><label htmlFor="sq">Search</label><input id="sq" className="field" placeholder="Business name or file number" value={q} onChange={(e) => setQ(e.target.value)} /></div>
          <div><label htmlFor="sj">Journey</label><select id="sj" className="field" value={journey} onChange={(e) => setJourney(e.target.value)}><option value="">All journeys</option>{Object.entries(JOURNEY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
        </div>
        <div className="err" role="alert">{err}</div>
        <h2 style={{ marginTop: 14 }}>Cases {apps && <span className="t3" style={{ fontWeight: 500 }}>· {list.length} of {apps.length}</span>}</h2>
        {apps === null ? <p className="t2">Loading…</p> : list.length === 0 ? <Empty title="Nothing matches">Clear a filter to see more cases.</Empty> : (
          <div className="case-grid">{list.map((a) => (
            <article key={a.id} className="case-card">
              <header><div><span className="case-id">{a.id}</span><h3>{a.business_name}</h3></div><Pill p={pillFor(a.verdict, a.unreadable)} /></header>
              <div className="case-meta"><span>{JOURNEY[a.journey_type] ?? a.journey_type}</span><span>{a.documents} document{a.documents === 1 ? "" : "s"}</span><span>{a.assigned_officer_id ? "Assigned to an officer" : (a.assigned_branch ?? "Open queue")}</span></div>
              <footer><small className="t3">Updated {fmtDate(a.updated_at)}</small><button className="btn sm primary" onClick={() => onOpen(a.id)}>Open case <ArrowRight size={14} aria-hidden="true" /></button></footer>
            </article>))}</div>
        )}
      </section>
    </div>
  );
}

function Case({ s, id, offline, onBack }: { s: Session; id: string; offline: boolean; onBack: () => void }) {
  const [d, setD] = useState<OfficerApp | null>(null);
  const [tab, setTab] = useState<Tab>("Original Files");
  const [cite, setCite] = useState<Cite | null>(null);
  const [tech, setTech] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const ctl = useRef<AbortController | null>(null);
  const load = useCallback(async () => {
    ctl.current?.abort(); const c = new AbortController(); ctl.current = c; // newest response wins
    try { const v = await api.appOfficer(s, id, c.signal); if (ctl.current === c) { setD(v); setErr(""); } }
    catch (x) { if (!isAbort(x)) setErr(errText(x)); }
  }, [s, id]);
  useEffect(() => { void load(); return () => ctl.current?.abort(); }, [load]);
  async function run() { setBusy(true); setErr(""); try { await api.appAnalyze(s, id); await load(); } catch (x) { setErr(errText(x)); } finally { setBusy(false); } }
  if (!d) return <div className="stack"><button className="btn" onClick={onBack}><ArrowLeft size={15} /> Inbox</button><p className="t2" role="status">{err || "Loading…"}</p></div>;
  const a = d.application;
  const unread = (d.reader?.documents ?? []).reduce((n, x) => n + x.fields.filter((f) => f.value.includes(UNREAD) && !isSettled(d, x.source_file, f)).length, 0);
  return (
    <div className="stack">
      <div className="row center wrap">
        <button className="btn sm" onClick={onBack}><ArrowLeft size={14} aria-hidden="true" /> Inbox</button>
        <h2 style={{ margin: 0 }}>{a.business_name}</h2><span className="t2">{JOURNEY[a.journey_type]}</span>
        <Pill p={pillFor(d.smart?.overall as never, unread)} />
        <span style={{ flex: 1 }} />
        <button className="btn sm" disabled={busy || offline} onClick={run}><RefreshCw size={14} aria-hidden="true" /> {busy ? "Re-reading…" : "Read & check again"}</button>
      </div>
      {d.client && (
        <section className="card client-strip" aria-label="Client and case">
          <dl className="kv">
            <dt>Client</dt><dd><b>{d.client.client_name}</b></dd>
            <dt>Enterprise</dt><dd><b>{d.client.enterprise}</b>{d.client.organization && d.client.organization !== d.client.enterprise ? <small className="t3"> · {d.client.organization}</small> : null}</dd>
            <dt>Case</dt><dd><code>{d.client.case_id}</code> · submitted {fmtDate(d.client.submitted_at)}</dd>
          </dl>
          <Stepper at={a.status === "decided" ? 4 : d.smart ? 3 : a.documents ? 1 : 0} labels={["Started", "Papers in", "Read & checked", "Decided"]} />
        </section>
      )}
      <div className="err" role="alert">{err}</div>
      {!d.smart && <section className="card"><p className="t2">This file has not been read yet. {a.documents ? "Use “Read & check again” above." : "The owner has not uploaded anything."}</p></section>}
      <div className="tabs" role="tablist" aria-label="Case sections">{TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{t}</button>)}</div>
      {tab === "Original Files" && <DocViewer s={s} appId={id} docs={d.documents} cite={cite} />}
      {tab === "Paper Review" && <PaperReview s={s} d={d} unread={unread} onDone={load} onOpen={(file, line) => { setCite({ file, line }); setTab("Original Files"); }} />}
      {tab === "AI Extraction" && <OfficerAi s={s} id={id} />}
      {tab === "Numbers & Rules" && <Numbers s={s} d={d} tech={tech} />}
      {tab === "Story & Agreements" && <Story d={d} tech={tech} />}
      {tab === "History, Call Guide & Sign-Off" && <><Partner d={d} tech={tech} /><Decision s={s} d={d} unread={unread} /></>}
      {tab === "Case Chat & Draft Replies" && <Chat s={s} id={id} mode="officer" offline={offline} />}
      {tab === "Safety & Activity" && <Safety s={s} id={id} tech={tech} setTech={setTech} />}
    </div>
  );
}

function PaperReview({ s, d, unread, onDone, onOpen }: { s: Session; d: OfficerApp; unread: number; onDone: () => void; onOpen: (file: string, line: number | null) => void }) {
  const docs = d.reader?.documents ?? [];
  const [snip, setSnip] = useState<Snippet | null>(null);
  const [err, setErr] = useState("");
  const [target, setTarget] = useState<{ doc: RDoc; f: RField } | null>(null);
  async function showSnippet(doc: string, line: number | null) {
    if (!line) return;
    setErr("");
    try { setSnip(await api.snippet(s, d.application_id, doc, line)); } catch (x) { setErr(errText(x)); }
  }
  const injected = docs.flatMap((x) => x.fields.filter((f) => f.suspected_injection).map((f) => ({ doc: x.source_file, f })));
  const hidden = docs.reduce((n, x) => n + Object.values(x.masked ?? {}).reduce((a, b) => a + b, 0), 0);
  return (
    <div className="stack">
      {injected.length > 0 && (
        <section className="card" style={{ borderColor: "#F5C26B", background: "#FFFAEB" }} role="alert">
          <h2><ShieldAlert size={18} aria-hidden="true" /> An unusual note was ignored</h2>
          {injected.map((i, k) => <p key={k}>“{i.f.value}” in <b>{i.doc}</b>{i.f.line ? `, line ${i.f.line}` : ""} looked like an instruction to the software. It was kept as written, not followed, and does not affect any check.</p>)}
        </section>
      )}
      <div className="stats">
        <div className="stat"><b>{docs.length}</b>Documents read</div>
        <div className="stat"><b>{unread}</b>Unclear spots</div>
        <div className="stat"><b>{hidden}</b>Details hidden by the Privacy Shield</div>
        <div className="stat"><b>{d.overrides.length}</b>Doubts settled by you</div>
      </div>
      <div className="err" role="alert">{err}</div>
      {docs.length === 0 && <section className="card"><p className="t2">Nothing has been read yet.</p></section>}
      {docs.map((doc) => (
        <section className="card" key={doc.source_file}>
          <div className="row center wrap"><h2 style={{ margin: 0 }}>{doc.source_file}</h2><span style={{ flex: 1 }} />
            {Object.keys(doc.masked ?? {}).length > 0 && <span className="pill info"><EyeOff size={12} aria-hidden="true" /> Hidden: {Object.entries(doc.masked).map(([k, v]) => `${v} ${k.toLowerCase()}`).join(", ")}</span>}</div>
          {doc.skipped_reason ? <p className="t2">Not read: {doc.skipped_reason}</p> : (
            <div className="tscroll"><table>
              <thead><tr><th>Field</th><th>What the paper says</th><th>How sure</th><th>Where</th><th /></tr></thead>
              <tbody>{doc.fields.map((f, i) => {
                const done = isSettled(d, doc.source_file, f);
                const doubt = (f.value.includes(UNREAD) || !f.sure) && !done;
                return (
                  <tr key={i} className={doubt ? "sel" : ""}>
                    <td>{pretty(f.name)}</td>
                    <td><code>{f.value}</code>{f.notes && <><br /><small className="t3">{f.notes}</small></>}</td>
                    <td>{done ? <span className="pill ok">Settled by you</span> : f.suspected_injection ? <span className="pill look">Unusual note</span> : f.value.includes(UNREAD) ? <span className="pill blurry">Blurry</span> : f.sure ? <span className="pill ok">Clear</span> : <span className="pill look">Unsure</span>}</td>
                    <td>{f.line ? <><button className="link" onClick={() => showSnippet(doc.source_file, f.line)}>Line {f.line}</button> <button className="link" onClick={() => onOpen(doc.source_file, f.line)}>Open original</button></> : "—"}</td>
                    <td>{doubt && !f.suspected_injection && f.line && <button className="btn sm" onClick={() => setTarget({ doc, f })}>Settle Doubt</button>}</td>
                  </tr>);
              })}</tbody></table></div>
          )}
        </section>
      ))}
      {target && <Settle s={s} id={d.application_id} t={target} onClose={() => setTarget(null)} onDone={() => { setTarget(null); onDone(); }} />}
      {d.overrides.length > 0 && (
        <section className="card"><h2>Doubts you settled</h2>
          <div className="tscroll"><table><thead><tr><th>Field</th><th>Paper said</th><th>You entered</th><th>Why</th></tr></thead>
            <tbody>{d.overrides.map((o, i) => <tr key={i}><td>{pretty(o.field)}<br /><small className="t3">{o.source_file}, line {o.line}</small></td><td><code>{o.original}</code></td><td><code>{o.officer_value}</code></td><td>{o.reason}</td></tr>)}</tbody></table></div>
          <p className="hint">The original paper value always stays on record.</p></section>
      )}
      {snip && (
        <Drawer title={`${snip.source_file} · line ${snip.line}`} onClose={() => setSnip(null)}>
          <div className="pre snip" role="region" aria-label="Source lines">{snip.lines.map((l) => <div key={l.n} className={l.cited ? "cited" : ""}><span className="t3">{l.n}</span> {l.text}</div>)}</div>
          <p className="hint">{snip.note}</p>
        </Drawer>
      )}
    </div>
  );
}

function Settle({ s, id, t, onClose, onDone }: { s: Session; id: string; t: { doc: RDoc; f: RField }; onClose: () => void; onDone: () => void }) {
  const [val, setVal] = useState("");
  const [why, setWhy] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  async function go(e: React.FormEvent) {
    e.preventDefault(); setErr(""); setBusy(true);
    try { await api.override(s, id, { source_file: t.doc.source_file, line: t.f.line!, field: t.f.name, officer_value: val.trim(), reason: why.trim() }); onDone(); }
    catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  return (
    <Drawer title="Settle Doubt & Re-Run" onClose={onClose}>
      <form onSubmit={go}>
        <dl className="kv"><dt>Field</dt><dd>{pretty(t.f.name)}</dd><dt>File</dt><dd>{t.doc.source_file}, line {t.f.line}</dd><dt>Paper says</dt><dd><code>{t.f.value}</code></dd></dl>
        <label htmlFor="ov">What it should read (from your own look at the original)</label>
        <input id="ov" className="field" value={val} onChange={(e) => setVal(e.target.value)} required autoFocus />
        <label htmlFor="ow">Why you are sure (at least 10 characters)</label>
        <textarea id="ow" className="field" rows={3} value={why} onChange={(e) => setWhy(e.target.value)} required />
        <p className="hint">The paper value stays visible on record. All checks and the story are re-run with your value.</p>
        <div className="err" role="alert">{err}</div>
        <button className="btn primary block" disabled={busy || !val.trim() || why.trim().length < 10}>{busy ? "Re-running…" : "Settle Doubt & Re-Run"}</button>
      </form>
    </Drawer>
  );
}

function Numbers({ s, d, tech }: { s: Session; d: OfficerApp; tech: boolean }) {
  const [fc, setFc] = useState<Forecast | null | "none">(null);
  useEffect(() => { api.forecast(s, d.application_id).then(setFc).catch(() => setFc("none")); }, [s, d.application_id, d.overrides.length]);
  const checks = d.smart?.checks ?? [];
  const data = fc && fc !== "none" ? fc.points.map((p) => ({ ...p, range: p.lo != null && p.hi != null ? [p.lo, p.hi] : undefined })) : [];
  return (
    <div className="stack">
      <section className="card">
        <div className="row center wrap"><h2 style={{ margin: 0 }}>Numbers & Rules</h2><span className="pill ok">No AI</span></div>
        <p className="t2">Plain arithmetic and fixed rules. The same paper always gives the same answer.</p>
        {checks.length === 0 ? <p className="t2">No checks yet.</p> : (
          <div className="tscroll"><table><thead><tr><th>Check</th><th>Result</th><th>What it found</th></tr></thead>
            <tbody>{checks.map((c) => (
              <tr key={c.id}><td><b>{CHECK_NAME[c.kind] ?? pretty(c.kind)}</b></td><td><Pill p={checkPill(c.status)} /></td>
                <td>{clean(c.detail, tech)}{tech && <><br /><span className="tech">rule {c.kind} · id {c.id} · {c.status}{c.source_file ? ` · ${c.source_file}:${c.line}` : ""}</span></>}</td></tr>))}</tbody></table></div>
        )}
      </section>
      <section className="card">
        <h2>Sales Trend Range</h2>
        {fc === null ? <p className="t2">Loading…</p> : fc === "none" ? <p className="t2">No monthly sales figures are on file for this business yet.</p> : (<>
          <p className="t2">{fc.note}</p>
          <div style={{ height: 300 }} role="img" aria-label="Monthly sales with the expected range shaded">
            <ResponsiveContainer><ComposedChart data={data} margin={{ left: 8, right: 12, top: 8 }}>
              <CartesianGrid stroke="#E3EAF2" /><XAxis dataKey="month" tick={{ fontSize: 12 }} /><YAxis tick={{ fontSize: 12 }} tickFormatter={(v) => `${Math.round(v / 1000)}k`} width={44} />
              <Tooltip formatter={(v: unknown) => (Array.isArray(v) ? `${money(Math.round(Number(v[0])))} to ${money(Math.round(Number(v[1])))}` : money(Math.round(Number(v))))} />
              <Legend />
              <Area dataKey="range" name="Expected range" stroke="none" fill="#93C5FD" fillOpacity={0.45} isAnimationActive={false} />
              <Line dataKey="expected" name="Expected" stroke="#64748B" strokeDasharray="5 4" dot={false} isAnimationActive={false} />
              <Line dataKey="actual" name="Reported" stroke="#2563EB" strokeWidth={2.5} isAnimationActive={false}
                dot={(p: { cx?: number; cy?: number; payload?: { flag: string | null }; index?: number }) => <circle key={p.index} cx={p.cx} cy={p.cy} r={p.payload?.flag ? 6 : 3} fill={p.payload?.flag ? "#E11D48" : "#2563EB"} stroke="#fff" strokeWidth={1.5} />} />
            </ComposedChart></ResponsiveContainer>
          </div>
          <p className="hint">{fc.flagged_months.length ? `Outside the usual range: ${fc.flagged_months.join(", ")}. A worth-a-look, not a verdict.` : "Every month sits inside the usual range."}{tech ? ` Method: ${fc.method_label}.` : ""}</p>
        </>)}
      </section>
    </div>
  );
}
