import { useCallback, useEffect, useState } from "react";
import { Check, Copy, Gavel, ShieldX } from "lucide-react";
import { api, errText, type OfficerApp, type Safety as SafetyT, type Session, type Trace } from "./api";
import { ACTION, CHECK_NAME, TOOL_NAME, checkPill, fmtDate } from "./plain";
import { Pill } from "./ui";
import { UNREAD, clean, pretty } from "./text";

const CLAIM = /name|turnover|sales|total|amount|address|rate|qty|supplier|item/i;

export function Story({ d, tech }: { d: OfficerApp; tech: boolean }) {
  const inv = d.investigator;
  const verified = (d.smart?.checks ?? []).filter((c) => ["registry", "pan", "gstin", "expiry"].includes(c.kind));
  const claims = (d.reader?.documents ?? []).flatMap((x) =>
    x.fields.filter((f) => !f.suspected_injection && !f.value.includes(UNREAD) && CLAIM.test(f.name)).map((f) => ({ ...f, doc: x.source_file })));
  if (!inv) return <section className="card"><p className="t2">The story has not been built yet.</p></section>;
  const clauses = inv.issues.filter((i) => /clause|restrict|agreement|deed/i.test(i.kind + i.summary));
  return (
    <div className="stack">
      <div className="grid2">
        <section className="card"><h2>Verified Records</h2><p className="t2">Confirmed by a fixed rule or an official record.</p>
          {verified.length === 0 ? <p className="t3">Nothing verified yet.</p> : <ul className="files">{verified.map((c) => <li key={c.id}><span><b>{CHECK_NAME[c.kind] ?? pretty(c.kind)}</b><br /><small className="t2">{clean(c.detail, tech)}</small></span><Pill p={checkPill(c.status)} /></li>)}</ul>}</section>
        <section className="card"><h2>Owner Claims</h2><p className="t2">What the owner’s papers say. Not yet proven by a record.</p>
          {claims.length === 0 ? <p className="t3">No claims picked out.</p> : <ul className="files">{claims.map((f, i) => <li key={i}><span><b>{pretty(f.name)}</b><br /><code>{f.value}</code></span><small className="t3">{f.doc}</small></li>)}</ul>}</section>
      </div>
      {clauses.length > 0 && <section className="card"><h2>Restrictive clauses & agreements</h2>{clauses.map((i) => <p key={i.issue_id}><b>{i.summary}</b></p>)}</section>}
      <section className="card"><h2>What looks odd, and fair ways to read it</h2>
        {inv.issues.length === 0 ? <p className="t2">Nothing surprising. The papers agree with each other.</p> : inv.issues.map((i) => (
          <div className="issue" key={i.issue_id}>
            <h3 style={{ marginTop: 0 }}>{i.summary}</h3>
            <div className="reasons">
              <div className="reason worry"><b>1 worrying possibility</b>{i.worrying.text}{i.worrying.citations.length > 0 && <div className="hint">Source: {i.worrying.citations.join(", ")}</div>}</div>
              {i.everyday.map((e, k) => <div className="reason" key={k}><b>Everyday possibility {k + 1}</b>{e.text}{e.citations.length > 0 && <div className="hint">Source: {e.citations.join(", ")}</div>}</div>)}
            </div>
            <div className="proof"><b>The paper that settles it: </b>{i.settlement_document}</div>
            {tech && <p className="tech">issue {i.issue_id} · kind {i.kind} · cites {i.citations.join(", ") || "none"}</p>}
          </div>))}
      </section>
      {tech && <section className="card"><h2>Technical details</h2>
        <p className="tech">Decision backend: {inv.decider}. Rejected explanations: {inv.rejected.length}.</p>
        <pre className="pre">{JSON.stringify({ flags: inv.flags, rejected: inv.rejected }, null, 2)}</pre></section>}
    </div>
  );
}

export function Partner({ d, tech }: { d: OfficerApp; tech: boolean }) {
  const p = d.case_partner;
  const [copied, setCopied] = useState(false);
  if (!p) return <section className="card"><p className="t2">No history yet for this business.</p></section>;
  const copy = async () => {
    await navigator.clipboard.writeText(p.owner_checklist.map((x) => `• ${x}`).join("\n"));
    setCopied(true); setTimeout(() => setCopied(false), 1800);
  };
  return (
    <div className="stack">
      <section className="card"><h2>What this business said at each visit</h2>
        {p.visit_comparison.length === 0 ? <p className="t2">This is the first visit on record.</p> : (
          <div className="timeline">{p.visit_comparison.map((v, i) => (
            <div className="dot" key={i}><b>{pretty(v.topic)}</b>{v.shifted && <> <span className="pill look">Explanation changed</span></>}
              {Object.entries(v.by_visit).map(([k, t]) => <p key={k} style={{ margin: "4px 0 0" }}><span className="t3">Visit {k}:</span> {t}</p>)}</div>))}</div>)}
        {p.shifting_explanations.length > 0 && <p className="note">{p.shifting_explanations.join(" ")}</p>}
        {tech && <p className="tech">partner decider: {p.decider}</p>}
      </section>
      <div className="grid2">
        <section className="card"><h2>Strengths</h2>{p.strengths.length ? <ul className="plain">{p.strengths.map((x) => <li key={x}>{clean(x, tech)}</li>)}</ul> : <p className="t3">None noted yet.</p>}</section>
        <section className="card"><h2>Concerns</h2>{p.concerns.length ? <ul className="plain">{p.concerns.map((x) => <li key={x}>{clean(x, tech)}</li>)}</ul> : <p className="t3">None noted.</p>}</section>
      </div>
      <div className="grid2">
        <section className="card"><h2>Officer Call Guide</h2>{p.officer_questions.length ? <ol className="plain">{p.officer_questions.map((x) => <li key={x}>{x}</li>)}</ol> : <p className="t3">No questions needed.</p>}</section>
        <section className="card"><div className="row center"><h2 style={{ margin: 0, flex: 1 }}>Owner Checklist</h2><button className="btn sm" onClick={copy}>{copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}</button></div>
          {p.owner_checklist.length ? <ul className="plain">{p.owner_checklist.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="t3">Nothing for the owner to do.</p>}</section>
      </div>
    </div>
  );
}

const CHOICES = [["APPROVE", "Approve"], ["REQUEST_RESCAN", "Ask for a clearer scan"], ["ESCALATE_HARD_FAIL", "Escalate to a senior officer"]] as const;

export function Decision({ s, d, unread }: { s: Session; d: OfficerApp; unread: number }) {
  const [dec, setDec] = useState<string>("REQUEST_RESCAN");
  const [why, setWhy] = useState("");
  const [msg, setMsg] = useState({ ok: "", err: "" });
  const [busy, setBusy] = useState(false);
  const blockers: string[] = [];
  if (d.smart?.overall === "HARD_FAIL") blockers.push("A check is blocked. Fix it first, or ask for a clearer scan, or escalate.");
  if (unread > 0) blockers.push(`${unread} spot${unread === 1 ? " is" : "s are"} still unclear on the paper. Settle each doubt first.`);
  const blocked = dec === "APPROVE" && blockers.length > 0;
  async function go(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setMsg({ ok: "", err: "" });
    try { await api.decide(s, d.application_id, dec, why.trim()); setMsg({ ok: "Decision signed off and written to the permanent history.", err: "" }); setWhy(""); }
    catch (x) { setMsg({ ok: "", err: errText(x) }); } finally { setBusy(false); }
  }
  return (
    <form className="card" onSubmit={go}>
      <h2><Gavel size={18} aria-hidden="true" /> Decision Sign-Off</h2>
      <p className="t2">Only a person can decide. Software never approves or rejects.</p>
      <div className="seg" style={{ gridTemplateColumns: "repeat(3,1fr)" }} role="group" aria-label="Decision">{CHOICES.map(([k, l]) => <button type="button" key={k} aria-pressed={dec === k} onClick={() => setDec(k)}>{l}</button>)}</div>
      {dec === "APPROVE" && blockers.length > 0 && <div className="note" role="alert" style={{ background: "var(--bad-bg)", color: "var(--bad-fg)" }}>{blockers.map((b) => <div key={b}>{b}</div>)}</div>}
      <label htmlFor="dr">Your reason</label>
      <textarea id="dr" className="field" rows={3} value={why} onChange={(e) => setWhy(e.target.value)} />
      <p className="hint">{why.trim().length}/10 characters minimum. This is recorded with your name.</p>
      <div className="err" role="alert">{msg.err}</div><div className="okmsg" role="status">{msg.ok}</div>
      <button className="btn primary" disabled={busy || blocked || why.trim().length < 10}>{busy ? "Signing…" : "Sign Off Decision"}</button>
    </form>
  );
}

export function Safety({ s, id, tech, setTech }: { s: Session; id: string; tech: boolean; setTech: (b: boolean) => void }) {
  const [sf, setSf] = useState<SafetyT | null>(null);
  const [tr, setTr] = useState<Trace[]>([]);
  const [out, setOut] = useState<{ title: string; text: string; ok: boolean } | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => {
    api.safety(s, id).then(setSf).catch((x) => setErr(errText(x)));
    api.mcpTraces(s, id).then(setTr).catch(() => undefined);
  }, [s, id]);
  useEffect(() => { load(); }, [load]);
  async function tryIt(title: string, tool: string, args: Record<string, unknown>) {
    setOut(null); setErr("");
    try {
      const r = await api.mcpInvoke(s, tool, args);
      setOut(r.blocked ? { title, text: `Stopped at the safety checkpoint. ${(r.reason ?? "").replace(/Invalid packet_id\.?/, "That file number is not valid.")}`, ok: true } : { title, text: "This was not stopped. The checkpoint did not apply here.", ok: false });
      load();
    } catch (x) { setErr(errText(x)); }
  }
  return (
    <div className="stack">
      <div className="grid2">
        <section className="card"><h2>Cloud vault</h2>
          {sf ? (
            <dl className="kv"><dt>Storage</dt><dd>{sf.vault.kind === "supabase" ? "Private cloud vault" : "Private local vault (offline mode)"}</dd>
              <dt>Access</dt><dd>Only the server can open documents. Owners never get a public link.</dd>
              <dt>History chain</dt><dd>{sf.chain.ok ? <span className="pill ok">Unbroken · {sf.chain.entries} entries</span> : <span className="pill blocked">Broken at entry {sf.chain.first_bad_id}</span>}</dd>
              <dt>AI mode</dt><dd>{sf.ai_mode === "live" ? "Live" : "Sample"}</dd></dl>
          ) : <p className="t2">Loading…</p>}
          <label className="switch" style={{ margin: 0 }}><input type="checkbox" checked={tech} onChange={(e) => setTech(e.target.checked)} /> Technical Details <span className="hint">(shows exact rule names on every tab of this case)</span></label>
        </section>
        <section className="card"><h2><ShieldX size={18} aria-hidden="true" /> Try a Blocked Action</h2>
          <p className="t2">See the safety checkpoints work. Neither button changes anything.</p>
          <div className="row wrap">
            <button className="btn" onClick={() => tryIt("Sign-off with a one-word reason", "request_officer_decision", { packet_id: id, decision: "REQUEST_RESCAN", reason: "ok" })}>Sign off with a one-word reason</button>
            <button className="btn" onClick={() => tryIt("Open a case with a tampered ID", "get_application_context", { application_id: "APP-1; DROP TABLE users" })}>Open a case with a tampered ID</button>
          </div>
          <div className="err" role="alert">{err}</div>
          {out && <div className="note" role="status" style={out.ok ? {} : { background: "var(--look-bg)", color: "var(--look-fg)" }}><b>{out.title}:</b> {out.text}</div>}
        </section>
      </div>
      <section className="card"><h2>Safety checkpoint log</h2>
        {tr.length === 0 ? <p className="t2">No tool calls recorded for this case yet. Read & check this file, or try a blocked action.</p> : (
          <div className="tscroll"><table><thead><tr><th>When</th><th>What was asked</th><th>Who</th><th>Input check</th><th>Output check</th><th>Result</th></tr></thead>
            <tbody>{tr.map((t) => (
              <tr key={t.id}><td>{fmtDate(t.created_at)}</td>
                <td>{TOOL_NAME[t.tool_name] ?? pretty(t.tool_name)}{tech && <><br /><span className="tech">{t.tool_name}({JSON.stringify(t.inputs)}) · {t.duration_ms} ms</span></>}</td>
                <td>{t.caller.startsWith("workbench") ? "You" : "Assistant"}{tech && <><br /><span className="tech">{t.caller}</span></>}</td>
                <td>{t.gate_1_result.startsWith("BLOCKED") ? <span className="pill blocked">Stopped</span> : <span className="pill ok">Passed</span>}{tech && t.gate_1_result.startsWith("BLOCKED") && <><br /><span className="tech">{t.gate_1_result}</span></>}</td>
                <td>{t.gate_2_result === "PASS" ? <span className="pill ok">Clean</span> : t.gate_2_result === "N/A" ? <span className="pill idle">Not reached</span> : <span className="pill look">Parts withheld</span>}</td>
                <td>{t.status === "OK" ? "Done" : "Blocked"}</td></tr>))}</tbody></table></div>)}
      </section>
      <section className="card"><h2>History of this case</h2>
        {!sf || sf.history.length === 0 ? <p className="t2">No history yet.</p> : (
          <ul className="files">{sf.history.map((h) => <li key={h.id}><span><b>{ACTION[h.action] ?? pretty(h.action.replace(".", " "))}</b><br /><small className="t3">{fmtDate(h.created_at)} · {h.actor_role ?? "system"}</small>{tech && <><br /><span className="tech">{h.action} · {h.entry_hash.slice(0, 16)}… · {JSON.stringify(h.details)}</span></>}</span></li>)}</ul>)}
      </section>
    </div>
  );
}
