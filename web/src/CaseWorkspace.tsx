import { useCallback, useState } from "react";
import { AlertTriangle, Bot, Calculator, CheckCircle2, ClipboardList, FileText, Gavel, History, ListTree, MessageSquareText, Printer, ScanText, SearchCheck, Send, ShieldCheck, UserRound } from "lucide-react";
import { ApiError, api, errText, type Citation, type EvidenceRef, type Session, type Workspace } from "./api";
import { DECISION, checkTone, fmtDate, fmtTime, stageTone, titleCase } from "./plain";
import { Callout, Card, Chip, CopyId, Dialog, EmptyState, ErrorState, ModeBadge, PageHead, Panel, Skeleton, SplitBar, Tabs, Timeline, useLoad, useMedia, type TabItem } from "./ds";
import { EVID, EvLinks, docType } from "./caseParts";
import CaseDocs, { type Open } from "./CaseDocs";
import { Checker, Investigator, Partner, groupChecks } from "./CaseAgents";
import CaseSafety from "./CaseSafety";
import Copilot from "./Copilot";
import { OfficerReportDialog } from "./Report";

type Tab = "brief" | "documents" | "evidence" | "checker" | "investigator" | "partner" | "safety" | "comms" | "decision" | "copilot";

/** The workbench: case navigation and files on the left, the open workspace in the middle, the Copilot on the right. */
export default function CaseWorkspace({ s, id, offline, onBack }: { s: Session; id: string; offline: boolean; onBack: () => void }) {
  const ws = useLoad((signal) => api.workspace(s, id, signal), [s, id], (d) => (d && d.stage.slug === "completed" ? 30000 : 8000));
  const [tab, setTab] = useState<Tab>("brief");
  const [view, setView] = useState<Open | null>(null);
  const [report, setReport] = useState(false);
  const wide = useMedia("(min-width: 1200px)");
  const rail = useMedia("(min-width: 1040px)");
  const d = ws.data;
  const top = () => window.setTimeout(() => document.getElementById("viewer-anchor")?.scrollIntoView({ block: "start", behavior: "smooth" }), 60);

  const openDoc = useCallback((docId: string, page: number | null, line: number | null) => {
    const doc = d?.documents.find((x) => x.document_id === docId);
    if (!doc) return;
    setView({ doc, page, line }); setTab("documents"); top();
  }, [d]);
  const openCite = (c: Citation) => { const m = EVID.exec(c.evidence_id); openDoc(c.document_id, c.page, m ? Number(m[4]) : null); };
  const openEvidenceId = (eid: string) => { const m = EVID.exec(eid); if (m) { const doc = d?.documents.find((x) => eid.startsWith(x.document_id + ":")); if (doc) openDoc(doc.document_id, Number(m[3]), Number(m[4])); } };

  if (!d) return (
    <div className="k-stack"><PageHead title="Case" back={{ label: "All cases", onClick: onBack }} />
      {ws.error ? <ErrorState message={ws.error} onRetry={() => void ws.reload()} /> : <Skeleton lines={6} label="Opening the case" />}</div>
  );
  const a = d.application;
  const bad = groupChecks(d).groups.find((g) => g.id === "bad")!.items.length;
  const ic = { size: 16, "aria-hidden": true } as const;
  const tabs: TabItem<Tab>[] = [
    { id: "brief", label: "Case brief", icon: <ClipboardList {...ic} />, group: "Case" },
    { id: "documents", label: "Documents", hint: "The Reader", count: d.documents.length, icon: <ScanText {...ic} />, group: "Investigate" },
    { id: "evidence", label: "Evidence", hint: "Extracted values", count: d.evidence_references.length, icon: <ListTree {...ic} />, group: "Investigate" },
    { id: "checker", label: "Smart Checker", hint: "Exact rules, not AI", count: bad || undefined, icon: <Calculator {...ic} />, group: "Investigate" },
    { id: "investigator", label: "Investigator", hint: "Cited findings", icon: <SearchCheck {...ic} />, group: "Investigate" },
    { id: "partner", label: "Case Partner", hint: "Earlier visits", icon: <History {...ic} />, group: "Investigate" },
    { id: "comms", label: "Communication", hint: "Drafts and messages", count: d.customer_drafts.length || undefined, icon: <MessageSquareText {...ic} />, group: "Act" },
    { id: "decision", label: "Decision", hint: "Yours alone", icon: <Gavel {...ic} />, group: "Act" },
    { id: "safety", label: "Safety and activity", hint: "Recorded checks", icon: <ShieldCheck {...ic} />, group: "Record" },
    ...(wide ? [] : [{ id: "copilot" as Tab, label: "AI Copilot", hint: "Reply Assistant", icon: <Bot {...ic} />, group: "Record" }]),
  ];
  const cur = !wide || tab !== "copilot" ? tab : "brief";
  const go = (t: Tab) => { setTab(t); window.scrollTo({ top: 0 }); };
  const common = { d, onEvidence: openEvidenceId, go };
  const copilot = <Copilot s={s} id={id} docs={d.documents} offline={offline} onOpenEvidence={openCite} onOpenDrafts={() => setTab("comms")} changedAt={d.replacement_history.reduce((a, r) => (r.replaced_at > a ? r.replaced_at : a), "")} />;
  const nav = <Tabs label="Case sections" items={tabs} value={cur} onChange={setTab} vertical={rail} />;

  return (
    <div className="bench-page">
      <header className="bench-head">
        <button className="btn sm ghost" onClick={onBack}>← All cases</button>
        <div className="bench-id"><h1>{a.business_name}</h1><CopyId value={a.id} label="Copy application ID" /></div>
        <div className="chip-row"><Chip tone={stageTone(d.stage.slug)}>{d.stage.stage}</Chip>
          {d.flags.exceptions > 0 && <Chip tone="warn">{d.flags.exceptions} exception{d.flags.exceptions > 1 ? "s" : ""}</Chip>}
          {d.flags.needs_replacement > 0 && <Chip tone="warn">{d.flags.needs_replacement} replacement{d.flags.needs_replacement > 1 ? "s" : ""} needed</Chip>}
          {d.flags.failed_jobs > 0 && <Chip tone="danger">{d.flags.failed_jobs} failed read{d.flags.failed_jobs > 1 ? "s" : ""}</Chip>}
          {d.decision && <Chip tone={d.decision.outcome === "REQUEST_RESCAN" ? "warn" : "ok"}>Latest decision: {DECISION[d.decision.outcome] ?? d.decision.outcome}</Chip>}</div>
        <button className="btn sm" onClick={() => setReport(true)}><Printer size={14} aria-hidden="true" />Case report</button>
      </header>
      {ws.error && <ErrorState message={`Could not refresh: ${ws.error}`} onRetry={() => void ws.reload()} />}
      <div className="bench">
        <aside className="bench-nav">
          {nav}
          {rail && <nav className="files2" aria-label="Files in this case"><h2>Files</h2>
            {d.documents.length === 0 ? <p className="muted">None yet</p> : <ul>{d.documents.map((x) => (
              <li key={x.document_id}><button type="button" aria-current={cur === "documents" && view?.doc.document_id === x.document_id ? "true" : undefined} onClick={() => openDoc(x.document_id, null, null)} aria-label={`Go to ${x.filename}, ${x.check_outcome.label}`}>
                <FileText size={15} aria-hidden="true" /><span>{x.filename}<small className={`t-${checkTone(x.check_outcome.code)}`}>{x.check_outcome.label}</small></span></button></li>))}</ul>}</nav>}
        </aside>
        <div className="bench-main">
          {cur === "brief" && <Panel id="brief"><Brief {...common} /></Panel>}
          {cur === "documents" && <Panel id="documents"><CaseDocs d={d} s={s} view={view} onView={(doc) => { setView({ doc, page: null, line: null }); top(); }} onLine={(docId, page, line) => setView((v) => (v && v.doc.document_id === docId ? { ...v, page, line } : v))} onClose={() => setView(null)} onEvidence={openEvidenceId} reload={() => void ws.reload()} /></Panel>}
          {cur === "evidence" && <Panel id="evidence"><Evidence d={d} onOpen={(e) => openDoc(e.document_id, e.page, e.line)} /></Panel>}
          {cur === "checker" && <Panel id="checker"><Checker {...common} /></Panel>}
          {cur === "investigator" && <Panel id="investigator"><Investigator {...common} s={s} onLine={(docId, line) => openDoc(docId, 1, line)} /></Panel>}
          {cur === "partner" && <Panel id="partner"><Partner {...common} s={s} offline={offline} /></Panel>}
          {cur === "comms" && <Panel id="comms"><Comms d={d} s={s} id={id} offline={offline} reload={() => void ws.reload()} /></Panel>}
          {cur === "decision" && <Panel id="decision"><Decision d={d} s={s} id={id} offline={offline} reload={() => void ws.reload()} go={go} /></Panel>}
          {cur === "safety" && <Panel id="safety"><CaseSafety s={s} id={id} /></Panel>}
          {cur === "copilot" && <Panel id="copilot">{copilot}</Panel>}
        </div>
        {wide && <aside className="bench-dock" aria-label="AI Copilot dock">{copilot}</aside>}
      </div>
      {report && <OfficerReportDialog s={s} id={id} onClose={() => setReport(false)} />}
    </div>
  );
}

function Brief({ d, onEvidence, go }: { d: Workspace; onEvidence: (id: string) => void; go: (t: Tab) => void }) {
  const b = d.ai_brief, inv = b?.investigator;
  const { groups } = groupChecks(d);
  const urgent = inv?.findings.filter((f) => f.severity !== "low") ?? [];
  return (
    <div className="k-stack">
      {d.ai_status?.notice && <Callout tone="warn" title="AI review pending">{d.ai_status.notice}</Callout>}
      {d.checks.some((c) => c.detail.includes("an officer's correction")) && <Callout tone="info" title="A reading was corrected">The checks use the corrected value. This brief may still describe the original reading.</Callout>}
      <Card title="AI case brief" actions={d.ai_status && <ModeBadge mode={d.ai_status.mode} prefix="Brief" />}>
        {!b ? <EmptyState title="No brief yet">The brief is prepared after the documents have been read and checked.</EmptyState> : (
          <>
            {inv?.summary && <p className="lead">{inv.summary}</p>}
            {inv && <p className="muted">Suggested next step: <b>{titleCase(inv.recommended_next_action)}</b>. Uncertainty: <b>{inv.uncertainty}</b>. This is a suggestion, not a decision.</p>}
            {urgent.length > 0 && <><h3>Look at this first</h3><ul className="check-list">{urgent.slice(0, 3).map((f, i) => <li key={i} className="check-row edge-danger"><div className="check-h"><b>{f.statement}</b><Chip tone="danger">{titleCase(f.severity)} priority</Chip></div><EvLinks ids={f.evidence} onOpen={onEvidence} docs={d.documents} /></li>)}</ul></>}
            {b.note && <p className="fine">{b.note}</p>}
          </>
        )}
      </Card>
      <section className="sec"><header className="card-h"><div><h2>Where the checks stand</h2><p className="muted">Exact rules, not AI. Nothing is confirmed with an official source unless it says so.</p></div><button className="btn sm" onClick={() => go("checker")}>Open Smart Checker</button></header>
        <SplitBar label="Checks by result" parts={groups.map((g) => ({ name: g.name, value: g.items.length, tone: g.tone }))} /></section>
      {d.human_review_required && d.stage.slug !== "completed" && (
        <section className="handoff" aria-label="Your part"><div><h2>Human review required</h2><p>AI output here supports your review. Only you can record a decision.</p></div>
          <div className="row-gap"><button className="btn sm" onClick={() => go("investigator")}>See the evidence</button><button className="btn sm primary" onClick={() => go("decision")}>Go to your decision</button></div></section>)}
      {d.missing_document_types.length > 0 && <section className="sec"><h2>Missing document types</h2><p>{d.missing_document_types.map(titleCase).join(", ")}</p></section>}
      <section className="sec"><h2>Case facts</h2><dl className="facts"><div><dt>Submitted</dt><dd>{fmtDate(a(d).submitted_at)}</dd></div><div><dt>Last change</dt><dd>{fmtDate(a(d).updated_at)}</dd></div><div><dt>Assigned officer</dt><dd>{a(d).assigned_officer ?? "Not assigned"}</dd></div><div><dt>Files replaced</dt><dd>{d.replacement_history.length}</dd></div></dl></section>
    </div>
  );
}
const a = (d: Workspace) => d.application;

function Evidence({ d, onOpen }: { d: Workspace; onOpen: (e: EvidenceRef) => void }) {
  return (
    <Card title="Evidence references" sub="Every value the readers extracted, with its page. Values are masked.">
      {d.evidence_references.length === 0 ? <EmptyState title="No evidence yet" /> : (
        <div className="tscroll"><table className="tbl"><caption className="sr-only">Evidence references</caption>
          <thead><tr><th>Document</th><th>Field</th><th>Value</th><th>Page</th><th>Method</th><th>Uncertainty</th><th><span className="sr-only">Open</span></th></tr></thead>
          <tbody>{d.evidence_references.map((e) => {
            const doc = d.documents.find((x) => x.document_id === e.document_id);
            return (
              <tr key={e.evidence_id}>
                <td>{doc?.filename ?? docType(e.doc_type)}<br /><small className="muted">v{e.version}</small></td><td>{titleCase(e.field)}</td>
                <td className="mono">{e.value}{e.suspected_injection && <> <Chip tone="warn">Instruction-like text ignored</Chip></>}</td>
                <td>{e.page}{e.line ? ` · line ${e.line}` : ""}</td><td>{titleCase(e.method)}</td><td>{Math.round(e.reading_uncertainty * 100)}%</td>
                <td><button className="btn sm" onClick={() => onOpen(e)} aria-label={`Open ${titleCase(e.field)} in ${doc?.filename ?? "document"}, page ${e.page}`}>Open</button></td>
              </tr>);
          })}</tbody></table></div>
      )}
      {d.corrections.length > 0 && <><h3>Corrections by an officer</h3><p className="muted">The readings above are kept as they were.</p>
        <ul className="check-list" aria-label="Corrections">{d.corrections.map((c, i) => <li key={i} className="check-row"><div className="check-h"><b>{titleCase(c.field_name)}: <span className="mono">{c.corrected_value}</span></b><small className="muted">{d.documents.find((x) => x.document_id === c.document_id)?.filename ?? "an earlier file"} · {fmtTime(c.created_at)}</small></div><p>{c.reason}</p></li>)}</ul></>}
    </Card>
  );
}

function Comms({ d, s, id, offline, reload }: { d: Workspace; s: Session; id: string; offline: boolean; reload: () => void }) {
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [ok, setOk] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState("");
  async function act(mid: string, send: boolean, body: string) {
    setErr(""); setOk(""); setBusy(mid);
    try { await api.draftEdit(s, id, mid, body); if (send) await api.draftSend(s, id, mid); setOk(send ? "Sent to the owner." : "Draft saved."); reload(); }
    catch (x) { setErr(errText(x)); } finally { setBusy(""); }
  }
  return (
    <div className="k-stack">
      <Card title="Drafts for the owner" sub="Prepared by the Reply Assistant. Nothing reaches the owner until you review and send it.">
        <div className="err" role="alert">{err}</div>{ok && <div className="okmsg" role="status">{ok}</div>}
        {d.customer_drafts.length === 0 ? <EmptyState title="No drafts waiting" /> : d.customer_drafts.map((m) => {
          const val = edit[m.id] ?? m.body;
          return (
            <div key={m.id} className="draft">
              <div className="check-h"><Chip tone="warn">Draft, not sent</Chip><small className="muted">{fmtTime(m.created_at)}</small></div>
              <label htmlFor={`dr-${m.id}`}>Edit draft reply</label>
              <textarea id={`dr-${m.id}`} className="field" rows={3} value={val} onChange={(e) => setEdit({ ...edit, [m.id]: e.target.value })} />
              <div className="row-gap">
                <button className="btn sm" disabled={offline || busy === m.id || !val.trim()} onClick={() => void act(m.id, false, val)}>Save draft</button>
                <button className="btn sm primary" disabled={offline || busy === m.id || !val.trim()} onClick={() => void act(m.id, true, val)}><Send size={14} aria-hidden="true" />Send to owner</button>
              </div>
            </div>);
        })}
      </Card>
      <div className="grid-2">
        <Card title="Replacement requests">
          {d.replacement_requests.length + (d.document_replacement_requests?.length ?? 0) === 0 ? <p className="muted">No replacement has been requested.</p> : <ul className="plain-list">
            {d.document_replacement_requests?.map((r, i) => <li key={`f${i}`}><b>{r.filename}</b>: {r.reason} · {fmtTime(r.at)} · {r.status === "replaced" ? "replaced" : "waiting for the owner"}</li>)}
            {d.replacement_requests.map((r, i) => <li key={`c${i}`}>Whole case: {r.reason} · {fmtTime(r.at)}</li>)}</ul>}
          <h3>Replacement history</h3>
          {d.replacement_history.length === 0 ? <p className="muted">No file has been replaced.</p> : <ul className="plain-list">{d.replacement_history.map((r) => <li key={r.new_document_id}><b>{r.old_filename}</b> replaced {fmtTime(r.replaced_at)}</li>)}</ul>}
        </Card>
        <Card title="Conversation with the owner" sub="What the owner has seen">
          {d.customer_communication.length === 0 ? <p className="muted">Nothing has been sent yet.</p> : <ul className="talk" aria-label="Customer communication history">{d.customer_communication.map((m) => { const auto = m.sender_role === "assistant"; const own = m.sender_role === "owner";
            return <li key={m.id} className={auto ? "auto" : own ? "" : "me"}><small>{auto ? <Bot size={13} aria-hidden="true" /> : <UserRound size={13} aria-hidden="true" />}{auto ? "Automatic update" : own ? "Business owner" : "KYC officer"} · {fmtTime(m.created_at)}</small>{m.body}</li>; })}</ul>}
        </Card>
      </div>
    </div>
  );
}

const CHOICES: { id: "APPROVE" | "REQUEST_RESCAN" | "ESCALATE_HARD_FAIL"; label: string; help: string }[] = [
  { id: "APPROVE", label: "Approve", help: "Record that you are satisfied with the documents." },
  { id: "REQUEST_RESCAN", label: "Request more documents", help: "Write below what you need: the owner reads it word for word. The case stays open." },
  { id: "ESCALATE_HARD_FAIL", label: "Escalate", help: "Escalate this case instead of approving it." },
];
function Decision({ d, s, id, offline, reload, go }: { d: Workspace; s: Session; id: string; offline: boolean; reload: () => void; go: (t: Tab) => void }) {
  const [choice, setChoice] = useState<(typeof CHOICES)[number]["id"] | null>(null); // a person picks one; nothing is suggested
  const [reason, setReason] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(""); const [ok, setOk] = useState("");
  const [ack, setAck] = useState<string[]>([]);
  const hard = d.approval.blockers.filter((b) => b.severity === "hard");
  const open_ = d.approval.blockers.filter((b) => b.severity === "exception");
  // ticks only count for findings that are still there
  const acknowledged = ack.filter((c) => open_.some((b) => b.code === c));
  const blocked = choice === "APPROVE" && (hard.length > 0 || acknowledged.length < open_.length || (open_.length > 0 && reason.trim().length < 20));
  async function record() {
    if (!choice) return;
    setBusy(true); setErr("");
    try { await api.decide(s, id, choice, reason.trim(), { evidence_version: d.approval.evidence_version, acknowledged }); setAck([]); setOk("Decision recorded and written to the permanent history."); setConfirm(false); setReason(""); setChoice(null); reload(); }
    catch (x) { setErr(errText(x)); setConfirm(false); if (x instanceof ApiError && x.status === 409) reload(); /* already saved, or the evidence moved: show what is true now */ } finally { setBusy(false); }
  }
  const dec = d.decision;
  const open = d.stage.slug !== "completed";
  const rep = useLoad(() => api.officerReport(s, id), [s, id, dec?.at]);
  const { groups } = groupChecks(d);
  const glance: [string, number, Tab][] = [...groups.filter((g) => g.id !== "ok").map((g) => [g.name, g.items.length, "checker"] as [string, number, Tab]), ["Drafts not sent", d.customer_drafts.length, "comms"]];
  return (
    <div className="k-stack">
      {dec && d.documents.some((x) => x.uploaded_at > dec.at) && <Callout tone="info" title="A newer file arrived after this decision">Review it before you record the next one.</Callout>}
      {dec && <Card title="Latest decision"><p><Chip tone={dec.outcome === "REQUEST_RESCAN" ? "warn" : "ok"}>{DECISION[dec.outcome] ?? dec.outcome}</Chip></p><p className="muted">{dec.by ? `Recorded by ${dec.by} · ` : ""}{fmtDate(dec.at)}. The reason is kept in the permanent history.</p></Card>}
      <section className="glance" aria-label="Before you decide"><h2>Before you decide</h2>
        <ul>{glance.map(([n, v, t]) => <li key={n}><button type="button" onClick={() => go(t)}><b className={v ? "hot" : ""}>{v}</b><span>{n}</span></button></li>)}</ul></section>
      <Card title="Record your decision" sub="The decision is yours alone. AI output, checks and the copilot never decide.">
        <fieldset className="choices" disabled={!open}>
          <legend>Decision</legend>
          {CHOICES.map((c) => (
            <label key={c.id} className={`choice ${choice === c.id ? "on" : ""}`}>
              <input type="radio" name="decision" value={c.id} checked={choice === c.id} onChange={() => setChoice(c.id)} /><span><b>{c.label}</b><small>{c.help}</small></span>
            </label>))}
        </fieldset>
        <label htmlFor="reason">Your reason</label>
        <textarea id="reason" className="field" rows={3} value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} placeholder="Explain your reasoning in at least 10 characters. It is stored with the decision." />
        <div className="err" role="alert">{err}</div>{ok && <div className="okmsg" role="status"><CheckCircle2 size={14} aria-hidden="true" /> {ok}</div>}
        {(choice ?? "APPROVE") === "APPROVE" && open && hard.length > 0 && <Callout tone="warn" title="This case cannot be approved yet"><ul className="plain-list">{hard.map((b) => <li key={b.code}><AlertTriangle size={14} aria-hidden="true" /> {b.text}</li>)}</ul></Callout>}
        {choice === "APPROVE" && open && hard.length === 0 && open_.length > 0 && (
          <fieldset className="choices">
            <legend>Approving over open findings: tick each one you have reviewed and justify it (20+ characters)</legend>
            {open_.map((b) => <label key={b.code} className="choice"><input type="checkbox" checked={acknowledged.includes(b.code)} onChange={(e) => setAck(e.target.checked ? [...acknowledged, b.code] : acknowledged.filter((x) => x !== b.code))} /><span>{b.text}</span></label>)}
          </fieldset>)}
        <button className="btn primary" disabled={offline || busy || !open || !choice || blocked || reason.trim().length < 10} onClick={() => setConfirm(true)}>Record decision</button>
      </Card>
      <section className="sec"><h2>Decision history</h2>
        {rep.error ? <ErrorState message={rep.error} onRetry={() => void rep.reload()} /> : !rep.data ? <Skeleton lines={2} label="Loading decision history" /> : rep.data.decision_history.length === 0 ? <p className="muted">No decision has been recorded on this case.</p>
          : <Timeline label="Decision history" items={[...rep.data.decision_history].reverse().map((h) => ({ at: h.at, title: DECISION[h.outcome] ?? titleCase(h.outcome), detail: `${h.reason}${h.by ? ` Recorded by ${h.by}.` : ""}`, tone: h.outcome === "APPROVE" ? "ok" : "warn" }))} />}
      </section>
      {confirm && (
        <Dialog title="Confirm your decision" onClose={() => setConfirm(false)}>
          <p>You are about to record: <b>{CHOICES.find((c) => c.id === choice)?.label}</b></p>
          <blockquote className="quote">{reason.trim()}</blockquote>
          <p className="muted">This is written to the permanent history and the owner is told. Please confirm this is your own decision.</p>
          <div className="row-gap end"><button className="btn" onClick={() => setConfirm(false)}>Go back</button><button className="btn primary" disabled={busy} onClick={() => void record()}>{busy ? "Recording…" : "Confirm decision"}</button></div>
        </Dialog>
      )}
    </div>
  );
}
