import { useCallback, useState } from "react";
import { AlertTriangle, CheckCircle2, Eye, FileText, Send } from "lucide-react";
import { ApiError, api, errText, type CaseCheck, type CaseDoc, type Citation, type EvidenceRef, type Session, type Workspace } from "./api";
import { DECISION, checkTone, fmtDate, fmtTime, stageTone, titleCase, type Tone } from "./plain";
import { Callout, Card, Chip, CopyId, Dialog, EmptyState, ErrorState, ModeBadge, PageHead, Panel, Skeleton, Tabs, useLoad, useMedia } from "./ds";
import MaskedViewer from "./MaskedViewer";
import Copilot from "./Copilot";

type Tab = "brief" | "documents" | "evidence" | "comms" | "decision" | "copilot";
const EVID = /^(.*):v(\d+):p(\d+):l(\d+)$/;
const checkStatus: Record<string, { label: string; tone: Tone }> = {
  not_verified: { label: "Not verified", tone: "neutral" }, format_checked: { label: "Format checked", tone: "info" },
  discrepancy_found: { label: "Discrepancy found", tone: "warn" }, information_matched: { label: "Information matched", tone: "ok" },
};
const docType = (t: string | null) => (t && t !== "unknown" ? titleCase(t) : "Type not recognised");
type Open = { doc: Pick<CaseDoc, "document_id" | "filename" | "version">; page: number | null; line: number | null };

export default function CaseWorkspace({ s, id, offline, onBack }: { s: Session; id: string; offline: boolean; onBack: () => void }) {
  const ws = useLoad((signal) => api.workspace(s, id, signal), [s, id], (d) => (d && d.stage.slug === "completed" ? 30000 : 8000));
  const [tab, setTab] = useState<Tab>("brief");
  const [view, setView] = useState<Open | null>(null);
  const wide = useMedia("(min-width: 1200px)");
  const d = ws.data;

  const openDoc = useCallback((docId: string, page: number | null, line: number | null) => {
    const doc = d?.documents.find((x) => x.document_id === docId);
    if (!doc) return;
    setView({ doc, page, line }); setTab("documents");
    window.setTimeout(() => document.getElementById("viewer-anchor")?.scrollIntoView({ block: "start", behavior: "smooth" }), 60);
  }, [d]);
  const openCite = (c: Citation) => { const m = EVID.exec(c.evidence_id); openDoc(c.document_id, c.page, m ? Number(m[4]) : null); };
  const openEvidenceId = (eid: string) => { const m = EVID.exec(eid); if (m) { const doc = d?.documents.find((x) => eid.startsWith(x.document_id + ":")); if (doc) openDoc(doc.document_id, Number(m[3]), Number(m[4])); } };

  if (!d) return (
    <div className="k-stack"><PageHead title="Case" back={{ label: "All cases", onClick: onBack }} />
      {ws.error ? <ErrorState message={ws.error} onRetry={() => void ws.reload()} /> : <Skeleton lines={6} label="Opening the case" />}</div>
  );
  const a = d.application;
  const tabs: { id: Tab; label: string; count?: number }[] = [
    { id: "brief", label: "Case brief" }, { id: "documents", label: "Documents", count: d.documents.length },
    { id: "evidence", label: "Evidence", count: d.evidence_references.length }, { id: "comms", label: "Communication", count: d.customer_drafts.length || undefined },
    { id: "decision", label: "Decision" }, ...(wide ? [] : [{ id: "copilot" as Tab, label: "AI Copilot" }]),
  ];
  const cur = !wide || tab !== "copilot" ? tab : "brief";
  const copilot = <Copilot s={s} id={id} docs={d.documents} offline={offline} onOpenEvidence={openCite} onOpenDrafts={() => setTab("comms")} changedAt={d.replacement_history.reduce((a, r) => (r.replaced_at > a ? r.replaced_at : a), "")} />;

  return (
    <div className="k-stack">
      <PageHead
        title={a.business_name} back={{ label: "All cases", onClick: onBack }}
        sub={<>Application ID <CopyId value={a.id} label="Copy application ID" /></>}
        chips={<><Chip tone={stageTone(d.stage.slug)}>{d.stage.stage}</Chip>
          {d.flags.exceptions > 0 && <Chip tone="warn">{d.flags.exceptions} exception{d.flags.exceptions > 1 ? "s" : ""}</Chip>}
          {d.flags.needs_replacement > 0 && <Chip tone="warn">{d.flags.needs_replacement} replacement{d.flags.needs_replacement > 1 ? "s" : ""} needed</Chip>}
          {d.flags.failed_jobs > 0 && <Chip tone="danger">{d.flags.failed_jobs} failed read{d.flags.failed_jobs > 1 ? "s" : ""}</Chip>}
          {d.decision && <Chip tone={d.decision.outcome === "REQUEST_RESCAN" ? "warn" : "ok"}>Latest decision: {DECISION[d.decision.outcome] ?? d.decision.outcome}</Chip>}</>}
      />
      {ws.error && <ErrorState message={`Could not refresh: ${ws.error}`} onRetry={() => void ws.reload()} />}
      <div className={`case-grid ${wide ? "with-dock" : ""}`}>
        <div className="case-main">
          <Tabs label="Case sections" items={tabs} value={cur} onChange={setTab} />
          {cur === "brief" && <Panel id="brief"><Brief d={d} onEvidence={openEvidenceId} /></Panel>}
          {cur === "documents" && <Panel id="documents"><Documents d={d} s={s} view={view} onView={(doc) => setView({ doc, page: null, line: null })} onClose={() => setView(null)} onEvidence={openEvidenceId} reload={() => void ws.reload()} /></Panel>}
          {cur === "evidence" && <Panel id="evidence"><Evidence d={d} onOpen={(e) => openDoc(e.document_id, e.page, e.line)} /></Panel>}
          {cur === "comms" && <Panel id="comms"><Comms d={d} s={s} id={id} offline={offline} reload={() => void ws.reload()} /></Panel>}
          {cur === "decision" && <Panel id="decision"><Decision d={d} s={s} id={id} offline={offline} reload={() => void ws.reload()} /></Panel>}
          {cur === "copilot" && <Panel id="copilot">{copilot}</Panel>}
        </div>
        {wide && <aside className="case-dock" aria-label="AI Copilot dock">{copilot}</aside>}
      </div>
    </div>
  );
}

function EvLinks({ ids, onOpen, docs }: { ids: string[]; onOpen: (id: string) => void; docs: CaseDoc[] }) {
  if (!ids.length) return null;
  return (
    <div className="ev-row" aria-label="Evidence references">{ids.map((e) => {
      const m = EVID.exec(e); const doc = docs.find((x) => e.startsWith(x.document_id + ":"));
      return <button key={e} type="button" className="ev-chip" onClick={() => onOpen(e)} aria-label={`Open evidence: ${doc?.filename ?? "document"}, page ${m?.[3] ?? "?"}, line ${m?.[4] ?? "?"}`}><span>{doc?.filename ?? "document"}</span><b>p.{m?.[3] ?? "?"}</b><i>line {m?.[4] ?? "?"}</i></button>;
    })}</div>
  );
}

function CheckRow({ c, docs, onEvidence }: { c: CaseCheck; docs: CaseDoc[]; onEvidence: (id: string) => void }) {
  const st = checkStatus[c.status] ?? { label: titleCase(c.status), tone: "neutral" as Tone };
  return (
    <li className="check-row">
      <div className="check-h"><b>{titleCase(c.kind)}</b><Chip tone={st.tone}>{st.label}</Chip></div>
      <p>{c.detail}</p>
      <EvLinks ids={c.evidence_ids} onOpen={onEvidence} docs={docs} />
    </li>
  );
}

function Brief({ d, onEvidence }: { d: Workspace; onEvidence: (id: string) => void }) {
  const b = d.ai_brief, inv = b?.investigator;
  const sev: Record<string, Tone> = { high: "warn", medium: "info", low: "neutral" };
  return (
    <div className="k-stack">
      {d.human_review_required && d.stage.slug !== "completed" && <Callout tone="info" title="Human review required">AI output here supports your review. Only you can record a decision.</Callout>}
      {d.ai_status?.notice && <Callout tone="warn" title="AI review pending">{d.ai_status.notice}</Callout>}
      <Card title="AI case brief" actions={d.ai_status && <ModeBadge mode={d.ai_status.mode} prefix="Brief" />} sub={d.ai_status?.status ? `Status: ${titleCase(d.ai_status.status)}` : undefined}>
        {!b ? <EmptyState title="No brief yet">The brief is prepared after the documents have been read and checked.</EmptyState> : (
          <>
            {inv?.summary && <p><b>{inv.summary}</b></p>}
            {inv?.uncertainty_notes && <p className="muted">{inv.uncertainty_notes}</p>}
            {inv && <p className="muted">Suggested next step: <b>{titleCase(inv.recommended_next_action)}</b> · Uncertainty: <b>{inv.uncertainty}</b>. This is a suggestion, not a decision.</p>}
            {inv && inv.findings.length > 0 && (
              <><h3>Findings</h3>
                <ul className="check-list">{inv.findings.map((f, i) => (
                  <li key={i} className="check-row"><div className="check-h"><b>{f.statement}</b><Chip tone={sev[f.severity] ?? "neutral"}>{titleCase(f.severity)} priority</Chip></div>
                    <EvLinks ids={f.evidence} onOpen={onEvidence} docs={d.documents} /></li>))}</ul></>
            )}
            {(b.follow_up_questions?.length ?? 0) > 0 && <><h3>Suggested follow-up questions</h3><ul className="plain-list">{b.follow_up_questions!.map((q) => <li key={q}>{q}</li>)}</ul></>}
            {(b.missing_evidence?.length ?? 0) > 0 && <><h3>Missing information</h3><ul className="plain-list">{b.missing_evidence!.map((q) => <li key={q}>{q}</li>)}</ul></>}
            {d.missing_document_types.length > 0 && <><h3>Missing document types</h3><p>{d.missing_document_types.map(titleCase).join(", ")}</p></>}
            {b.note && <p className="fine">{b.note}</p>}
          </>
        )}
      </Card>
      <Card title="Checks" sub="Rule-based checks. Nothing here is verified against an official source unless it says so.">
        {d.checks.length === 0 ? <EmptyState title="No checks yet" /> : <ul className="check-list">{d.checks.map((c) => <CheckRow key={c.id} c={c} docs={d.documents} onEvidence={onEvidence} />)}</ul>}
      </Card>
    </div>
  );
}

function RequestCopy({ s, appId, doc, reload }: { s: Session; appId: string; doc: CaseDoc; reload: () => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState("");
  async function send() {
    setBusy(true); setErr(""); setMsg("");
    try { const r = await api.requestReplacement(s, appId, doc.document_id, reason.trim()); setMsg(r.duplicate ? "You already asked for this." : "Request sent to the owner."); setReason(""); reload(); }
    catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  return (
    <details className="versions"><summary>Ask the owner to replace this file</summary>
      <label htmlFor={`why-${doc.document_id}`}>What is wrong and what should they send? The owner sees this.</label>
      <textarea id={`why-${doc.document_id}`} className="field" rows={2} maxLength={300} value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="err" role="alert">{err}</div>{msg && <div className="okmsg" role="status">{msg}</div>}
      <button className="btn sm" disabled={busy || reason.trim().length < 10} onClick={() => void send()}>{busy ? "Sending…" : `Request a new ${doc.filename}`}</button>
    </details>
  );
}

function Documents({ d, s, view, onView, onClose, onEvidence, reload }: { d: Workspace; s: Session; view: Open | null; onView: (doc: Open["doc"]) => void; onClose: () => void; onEvidence: (id: string) => void; reload: () => void }) {
  return (
    <div className="k-stack">
      <div id="viewer-anchor" />
      {view && <MaskedViewer s={s} appId={d.application.id} doc={view.doc} page={view.page} line={view.line} onClose={onClose} />}
      <Card title="Documents and findings" sub="Each document shows its own check outcome and findings. Open the masked copy to read it.">
        {d.documents.length === 0 ? <EmptyState title="No documents yet">The owner has not uploaded anything.</EmptyState> : (
          <ul className="doc-list" aria-label="Case documents">{d.documents.map((x) => (
            <li key={x.document_id} className="doc-row">
              <div className="doc-top">
                <span className="doc-ico" aria-hidden="true"><FileText size={18} /></span>
                <div className="doc-name"><b>{x.filename}</b><span className="muted">{docType(x.type)} · version {x.version} · {x.mime_type} · added {fmtDate(x.uploaded_at)}</span></div>
                <div className="doc-status"><Chip tone={checkTone(x.check_outcome.code)}>{x.check_outcome.label}</Chip></div>
              </div>
              <p className="muted">{x.check_outcome.detail}</p>
              <p className="fine">Reading: {x.reading.status ? titleCase(x.reading.status) : "not completed"}{x.reading.pages.length ? ` · ${x.reading.pages.length} page${x.reading.pages.length > 1 ? "s" : ""} (${[...new Set(x.reading.pages.map((p) => titleCase(p.method)))].join(", ")})` : ""}
                {x.reading.pages.some((p) => p.mean_confidence !== null) ? ` · confidence ${Math.round((x.reading.pages.reduce((n, p) => n + (p.mean_confidence ?? 0), 0) / x.reading.pages.length) * 100)}%` : ""}. {x.verification}</p>
              {[...x.reading.reasons, ...x.reading.warnings].map((r, i) => <p key={i} className="doc-why need">{r}</p>)}
              {x.findings.length > 0 && <ul className="check-list">{x.findings.map((f, i) => { const st = checkStatus[f.status] ?? { label: titleCase(f.status), tone: "neutral" as Tone };
                return <li key={i} className="check-row"><div className="check-h"><b>{titleCase(f.kind)}</b><Chip tone={st.tone}>{st.label}</Chip></div><p>{f.detail}</p><EvLinks ids={f.evidence} onOpen={onEvidence} docs={d.documents} /></li>; })}</ul>}
              <div className="doc-actions">
                <button className="btn sm primary" onClick={() => onView(x)} aria-label={`View masked copy of ${x.filename}`}><Eye size={14} aria-hidden="true" />View masked copy</button>
                {d.stage.slug !== "completed" && <RequestCopy s={s} appId={d.application.id} doc={x} reload={reload} />}
                {x.previous_versions.length > 0 && (
                  <details className="versions"><summary>Previous versions ({x.previous_versions.length})</summary>
                    <ol>{x.previous_versions.map((p) => <li key={p.document_id}><b>Version {p.version}</b> {p.filename} · added {fmtDate(p.uploaded_at)}{p.replaced_at ? ` · replaced ${fmtDate(p.replaced_at)}` : ""} <button className="btn sm" onClick={() => onView(p)} aria-label={`View masked copy of ${p.filename}, version ${p.version}`}><Eye size={14} aria-hidden="true" />View masked copy</button></li>)}</ol>
                  </details>)}
              </div>
            </li>))}</ul>
        )}
        <p className="fine">{d.original_access}</p>
      </Card>
    </div>
  );
}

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
      <Card title="Drafts for the owner" sub="Drafts are suggestions. Nothing reaches the owner until you review and send it.">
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
        <Card title="Messages already sent to the owner">
          {d.customer_communication.length === 0 ? <p className="muted">Nothing has been sent yet.</p> : <ul className="plain-list" aria-label="Customer communication history">{d.customer_communication.map((m) => <li key={m.id}>{m.body}<br /><small className="muted">{m.sender_role === "assistant" ? "Automatic update" : "KYC officer"} · {fmtTime(m.created_at)}</small></li>)}</ul>}
        </Card>
      </div>
    </div>
  );
}

const CHOICES: { id: "APPROVE" | "REQUEST_RESCAN" | "ESCALATE_HARD_FAIL"; label: string; help: string }[] = [
  { id: "APPROVE", label: "Approve", help: "Record that you are satisfied with the documents." },
  { id: "REQUEST_RESCAN", label: "Request more documents", help: "Ask the owner for clearer or additional documents. The case stays open." },
  { id: "ESCALATE_HARD_FAIL", label: "Escalate", help: "Escalate this case instead of approving it." },
];
function Decision({ d, s, id, offline, reload }: { d: Workspace; s: Session; id: string; offline: boolean; reload: () => void }) {
  const [choice, setChoice] = useState<(typeof CHOICES)[number]["id"]>("APPROVE");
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
    setBusy(true); setErr("");
    try { await api.decide(s, id, choice, reason.trim(), { evidence_version: d.approval.evidence_version, acknowledged }); setAck([]); setOk("Decision recorded and written to the permanent history."); setConfirm(false); setReason(""); reload(); }
    catch (x) { setErr(errText(x)); setConfirm(false); if (x instanceof ApiError && x.status === 409) reload(); /* already saved, or the evidence moved: show what is true now */ } finally { setBusy(false); }
  }
  const dec = d.decision;
  const open = d.stage.slug !== "completed";
  return (
    <div className="k-stack">
      {dec && d.documents.some((x) => x.uploaded_at > dec.at) && <Callout tone="info" title="A newer file arrived after this decision">Review it before you record the next one.</Callout>}
      {dec && <Card title="Latest decision"><p><Chip tone={dec.outcome === "REQUEST_RESCAN" ? "warn" : "ok"}>{DECISION[dec.outcome] ?? dec.outcome}</Chip></p><p className="muted">{dec.by ? `Recorded by ${dec.by} · ` : ""}{fmtDate(dec.at)}. The reason is kept in the permanent history.</p></Card>}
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
        {choice === "APPROVE" && open && hard.length > 0 && <Callout tone="warn" title="This case cannot be approved yet"><ul className="plain-list">{hard.map((b) => <li key={b.code}><AlertTriangle size={14} aria-hidden="true" /> {b.text}</li>)}</ul></Callout>}
        {choice === "APPROVE" && open && hard.length === 0 && open_.length > 0 && (
          <fieldset className="choices">
            <legend>Approving over open findings: tick each one you have reviewed and justify it (20+ characters)</legend>
            {open_.map((b) => <label key={b.code} className="choice"><input type="checkbox" checked={acknowledged.includes(b.code)} onChange={(e) => setAck(e.target.checked ? [...acknowledged, b.code] : acknowledged.filter((x) => x !== b.code))} /><span>{b.text}</span></label>)}
          </fieldset>)}
        <button className="btn primary" disabled={offline || busy || !open || blocked || reason.trim().length < 10} onClick={() => setConfirm(true)}>Record decision</button>
      </Card>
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
