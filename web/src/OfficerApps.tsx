import { useCallback, useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { api, ApiError, OfflineError, type App, type OfficerApp, type Session, type Trace } from "./api";
import Chat from "./Chat";
import { Status, fmtDate } from "./ui";

const err = (x: unknown) => x instanceof OfflineError ? "Service offline." : x instanceof ApiError ? x.message : "Request failed.";
const TOOLS = ["get_smart_check_results", "get_investigator_report", "get_application_context", "search_case_memory", "request_officer_decision"];
const DECISIONS = [["APPROVE", "Approve"], ["REQUEST_RESCAN", "Request rescan"], ["ESCALATE_HARD_FAIL", "Escalate hard fail"]] as const;

export default function OfficerApps({ s, offline }: { s: Session; offline: boolean }) {
  const [apps, setApps] = useState<App[] | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [d, setD] = useState<OfficerApp | null>(null);
  const [e, setE] = useState("");
  const [busy, setBusy] = useState(false);
  const [ov, setOv] = useState<{ key: string; value: string; reason: string } | null>(null);
  const [dec, setDec] = useState({ decision: "REQUEST_RESCAN", reason: "" });
  const [tool, setTool] = useState(TOOLS[0]);
  const [args, setArgs] = useState("");
  const [inv, setInv] = useState("");
  const [traces, setTraces] = useState<Trace[]>([]);
  const canDecide = s.user.staff_level === "credit_officer";
  const canWrite = s.user.staff_level !== "auditor";

  const loadList = useCallback(() => api.appList(s).then(setApps).catch((x) => setE(err(x))), [s]);
  const loadDet = useCallback((id: string) => Promise.all([api.appOfficer(s, id), api.mcpTraces(s, id)]).then(([a, t]) => { setD(a); setTraces(t); }).catch((x) => setE(err(x))), [s]);
  useEffect(() => { if (!offline) loadList(); }, [loadList, offline]);
  useEffect(() => { setD(null); setE(""); if (sel) { loadDet(sel); setArgs(JSON.stringify({ application_id: sel }, null, 1)); } }, [sel, loadDet]);
  const act = async (fn: () => Promise<unknown>) => { if (!sel) return; setBusy(true); setE(""); try { await fn(); await Promise.all([loadDet(sel), loadList()]); } catch (x) { setE(err(x)); } finally { setBusy(false); } };

  const unread = Object.entries(d?.facts?.fields ?? {}).filter(([, f]) => f.value === "[cannot read]");
  const hard = d?.smart?.overall === "HARD_FAIL";

  return (
    <div className="stack">
      <section className="card"><h2>Applications</h2><div className="tscroll"><table>
        <thead><tr><th>Business</th><th>Status</th><th>Files</th><th>Updated</th><th /></tr></thead><tbody>
          {(apps ?? []).map((a) => <tr key={a.id} className={a.id === sel ? "sel" : ""}><td>{a.business_name}<br /><span className="t3 num">{a.id}</span></td><td>{a.status.replace(/_/g, " ")}</td><td className="num">{a.documents}</td><td>{fmtDate(a.updated_at)}</td>
            <td><button className="btn sm" onClick={() => setSel(a.id === sel ? null : a.id)}>{a.id === sel ? "Close" : "Open"}</button></td></tr>)}
          {apps && !apps.length && <tr><td colSpan={5} className="t2">No applications for your branch yet.</td></tr>}</tbody></table></div></section>
      <div className="err" role="alert">{e}</div>

      {sel && d && d.smart && (<>
        <section className="card"><h2>{d.business_name} <Status v={d.smart.overall} /></h2>
          <p className="t2">Smart Checker (plain code, no AI) decides pass or fail. The AI agents only explain.</p>
          <div className="tscroll"><table><thead><tr><th>Check</th><th>Result</th><th>Detail</th><th>Source</th></tr></thead><tbody>
            {d.smart.checks.map((c) => <tr key={c.id}><td className="num">{c.id} {c.kind}</td><td><Status v={c.status} /></td><td>{c.detail}</td><td className="num">{c.source_file ? `${c.source_file}:${c.line ?? ""}` : "-"}</td></tr>)}</tbody></table></div></section>

        <section className="card"><h2>Reader: what the paper says</h2>
          <p className="t2">Copied exactly as written, errors included. Personal names and numbers are masked before any AI sees them.</p>
          <details open={unread.length > 0}><summary>{Object.keys(d.facts?.fields ?? {}).length} fields read</summary><div className="tscroll"><table><thead><tr><th>Field</th><th>Value</th><th>Sure</th><th>Source</th></tr></thead><tbody>
            {Object.entries(d.facts?.fields ?? {}).map(([k, f]) => <tr key={k}><td>{k}</td><td>{f.injection && <ShieldAlert size={14} aria-label="Suspected prompt injection" />} {f.value}</td><td>{f.sure ? "yes" : "no"}</td><td className="num">{f.source_file}:{f.line}</td></tr>)}</tbody></table></div></details>
          {d.overrides.length > 0 && <p className="t2">Settled by officer: {d.overrides.map((o) => `${o.field} (${o.source_file}:${o.line})`).join(", ")}. The original paper reading is kept.</p>}
          {canWrite && unread.map(([k, f]) => (
            <form key={k} className="row wrap" onSubmit={(ev) => { ev.preventDefault(); if (ov) act(async () => { await api.override(s, sel, { source_file: f.source_file, line: f.line, field: k, officer_value: ov.value, reason: ov.reason }); setOv(null); }); }}>
              <b>{k}</b> is [cannot read]
              <input className="field" aria-label={`Confirmed value for ${k}`} placeholder="Value you confirmed" value={ov?.key === k ? ov.value : ""} onChange={(ev) => setOv({ key: k, value: ev.target.value, reason: ov?.key === k ? ov.reason : "" })} />
              <input className="field" aria-label="Reason" placeholder="Reason (10+ characters)" value={ov?.key === k ? ov.reason : ""} onChange={(ev) => setOv({ key: k, value: ov?.key === k ? ov.value : "", reason: ev.target.value })} />
              <button className="btn sm primary" disabled={busy || !ov || ov.key !== k || ov.reason.trim().length < 10 || !ov.value.trim()}>Settle and re-run Agents 2 and 3</button>
            </form>))}
        </section>

        {d.investigator && <section className="card"><h2>Investigator <small className="t3">({d.investigator.decider})</small></h2>
          {d.investigator.issues.map((i) => <div key={i.issue_id} className="issue"><h3>{i.summary}</h3>
            <p><b>Worrying:</b> {i.worrying.text} <small className="num">{i.worrying.citations.join(", ")}</small></p>
            {i.everyday.map((x, n) => <p key={n}><b>Everyday {n + 1}:</b> {x.text} <small className="num">{x.citations.join(", ")}</small></p>)}
            <p><b>Would settle it:</b> {i.settlement_document}</p></div>)}
          {!d.investigator.issues.length && <p className="t2">No open issues.</p>}
          <details><summary>Typed flags ({d.investigator.flags.length})</summary><ul className="plain">{d.investigator.flags.map((f, n) => <li key={n} className="num">{f.kind}: {f.key} {f.picked ?? f.value ?? f.reason}</li>)}</ul></details></section>}

        {d.case_partner && <section className="card"><h2>Case Partner <small className="t3">({d.case_partner.decider})</small></h2>
          {d.case_partner.visit_comparison.map((v) => <p key={v.topic}><b>{v.topic}</b>{v.shifted && <span className="stat s-SOFT_FLAG">explanation shifted</span>}<br />{Object.entries(v.by_visit).map(([k, t]) => <span key={k}>{k}: {t}<br /></span>)}</p>)}
          <div className="grid2"><div><h3>Strengths</h3><ul className="plain">{d.case_partner.strengths.map((x) => <li key={x}>{x}</li>)}</ul></div>
            <div><h3>Concerns</h3><ul className="plain">{d.case_partner.concerns.map((x) => <li key={x}>{x}</li>)}</ul></div></div>
          <h3>Questions for the call</h3><ol>{d.case_partner.officer_questions.map((x) => <li key={x}>{x}</li>)}</ol>
          <h3>Owner checklist (plain English)</h3><ul className="plain">{d.case_partner.owner_checklist.map((x) => <li key={x}>{x}</li>)}</ul></section>}

        <Chat s={s} id={sel} mode="officer" />

        <section className="card"><h2>Decision</h2>
          {!canDecide ? <p className="t2">Only a credit officer records decisions.</p> : <>
            <div className="row wrap"><select className="field" aria-label="Decision" value={dec.decision} onChange={(ev) => setDec({ ...dec, decision: ev.target.value })}>{DECISIONS.map(([v, l]) => <option key={v} value={v} disabled={v === "APPROVE" && hard}>{l}{v === "APPROVE" && hard ? " (blocked: hard fail)" : ""}</option>)}</select></div>
            <label htmlFor="dr">Reason (10 to 1000 characters)</label><textarea id="dr" className="field" rows={2} value={dec.reason} onChange={(ev) => setDec({ ...dec, reason: ev.target.value })} />
            <button className="btn primary" disabled={busy || dec.reason.trim().length < 10} onClick={() => act(() => api.appDecide(s, sel, dec.decision, dec.reason))}>Record decision</button></>}</section>

        <section className="card"><h2>MCP and audit</h2>
          <p className="t2">Every agent call goes through the live MCP server. Gate 1 checks inputs; Gate 2 checks outputs. Try a blocked action, such as approving a hard fail.</p>
          <div className="row wrap"><select className="field" aria-label="Tool" value={tool} onChange={(ev) => { setTool(ev.target.value); setArgs(JSON.stringify(ev.target.value === "request_officer_decision" ? { packet_id: sel, decision: "APPROVE", reason: "Demo of a blocked approval." } : ev.target.value === "search_case_memory" ? { application_id: sel, query: "explanation", k: 3 } : { application_id: sel }, null, 1)); }}>{TOOLS.map((t) => <option key={t}>{t}</option>)}</select>
            <button className="btn" disabled={busy} onClick={() => act(async () => { try { setInv(JSON.stringify(await api.mcpInvoke(s, tool, JSON.parse(args)), null, 1)); } catch (x) { setInv(x instanceof SyntaxError ? "Arguments must be valid JSON." : err(x)); } })}>Invoke</button></div>
          <textarea className="field num" rows={4} aria-label="Arguments (JSON)" value={args} onChange={(ev) => setArgs(ev.target.value)} />
          {inv && <pre className="pre">{inv}</pre>}
          <div className="tscroll"><table><thead><tr><th>When</th><th>Caller</th><th>Tool</th><th>Gate 1</th><th>Gate 2</th><th>Status</th><th>ms</th></tr></thead><tbody>
            {traces.slice(0, 25).map((t) => <tr key={t.id}><td>{fmtDate(t.created_at)}</td><td>{t.caller}</td><td>{t.tool_name}</td><td>{t.gate_1_result}</td><td>{t.gate_2_result}</td><td>{t.status}</td><td className="num">{t.duration_ms}</td></tr>)}</tbody></table></div></section>
      </>)}
      {sel && d && !d.smart && <section className="card"><p className="t2">This application has not been checked yet. The owner runs the check after uploading.</p></section>}
    </div>
  );
}
