import { useCallback, useEffect, useRef, useState } from "react";
import { Eye, FileText, History, Printer, RefreshCw, UploadCloud } from "lucide-react";
import { api, errText, type OwnerDoc, type OwnerOverview, type Session } from "./api";
import { checkTone, fmtDate, fmtSize, fmtTime, stageTone } from "./plain";
import { Card, Chip, CopyId, Dialog, EmptyState, ErrorState, ModeBadge, PageHead, Skeleton, StageTrack, Timeline, useLoad, type TimelineItem } from "./ds";
import OwnerChat from "./OwnerChat";
import { OwnerReportDialog } from "./Report";

type Busy = { name: string; pct: number; error?: string };
const OK_EXT = /\.(pdf|png|jpe?g|txt)$/i;
const ACTIVE = new Set(["queued", "reading", "checking", "investigation"]);

export default function OwnerCase({ s, id, offline, onBack }: { s: Session; id: string; offline: boolean; onBack: () => void }) {
  const [sending, setSending] = useState(0);
  const ov = useLoad((signal) => api.ownerOverview(s, id, signal), [s, id], (d) => (!d ? 5000 : ACTIVE.has(d.stage_slug) || d.documents_detail.some((x) => ["waiting", "reading", "comparing"].includes(x.status.code)) ? 2500 : !d.assigned_officer && d.documents_detail.length > 0 && d.stage_slug !== "completed" ? 5000 : 20000));
  const [uploads, setUploads] = useState<Record<string, Busy>>({}); // key: "new:<n>" or document id for a replacement
  const [notice, setNotice] = useState("");
  const [err, setErr] = useState("");
  const [over, setOver] = useState(false);
  const pick = useRef<HTMLInputElement>(null);
  const [look, setLook] = useState<OwnerDoc | null>(null);
  const [report, setReport] = useState(false);
  const d = ov.data;
  const decided = d?.stage_slug === "completed";
  const patch = (k: string, p: Partial<Busy>) => setUploads((u) => ({ ...u, [k]: { ...(u[k] ?? { name: "", pct: 0 }), ...p } }));
  const drop = (k: string) => setUploads((u) => { const n = { ...u }; delete n[k]; return n; });

  // The pipeline answers a few seconds after an upload; poll quickly while we are sending.
  useEffect(() => { if (sending > 0) { const t = window.setInterval(() => { void ov.reload(); }, 2500); return () => window.clearInterval(t); } }, [sending, ov.reload]);

  const refreshChecks = useCallback(async () => {
    // Re-runs the case-level readiness checks so a decision is judged on the current files, not stale ones.
    try { await api.appAnalyze(s, id); } catch (x) { setErr(errText(x)); }
    await ov.reload();
  }, [s, id, ov.reload]);

  async function uploadNew(files: FileList | File[]) {
    setErr(""); setNotice("");
    const list = Array.from(files);
    let saved = 0;
    setSending((n) => n + 1);
    for (let i = 0; i < list.length; i++) {
      const f = list[i], k = `new:${Date.now()}:${i}`;
      patch(k, { name: f.name, pct: 0 });
      if (!OK_EXT.test(f.name)) { patch(k, { error: "Please use a PDF, PNG, JPG or text file." }); continue; }
      try { await api.appUpload(s, id, f, (pct) => patch(k, { pct })); saved++; drop(k); }
      catch (x) { patch(k, { error: errText(x) }); }
    }
    if (saved) { void refreshChecks(); setNotice(`${saved} file${saved === 1 ? "" : "s"} received. We are reading ${saved === 1 ? "it" : "them"} now.`); }
    setSending((n) => n - 1);
  }
  async function replace(doc: OwnerDoc, f: File) {
    setErr(""); setNotice("");
    if (!OK_EXT.test(f.name)) { patch(doc.document_id, { name: f.name, pct: 0, error: "Please use a PDF, PNG, JPG or text file." }); return; }
    patch(doc.document_id, { name: f.name, pct: 0, error: undefined });
    setSending((n) => n + 1);
    try {
      const r = await api.ownerReplace(s, id, doc.document_id, f, (pct) => patch(doc.document_id, { pct }));
      drop(doc.document_id);
      void refreshChecks(); // never hold the upload on the checks: they can take as long as reading does
      setNotice(`${r.message} Only ${doc.filename} was replaced; your other documents were not touched.`);
    } catch (x) { patch(doc.document_id, { error: errText(x) }); }
    finally { setSending((n) => n - 1); }
  }

  if (!d) return (
    <div className="k-stack">
      <PageHead title="Application" back={{ label: "All applications", onClick: onBack }} />
      {ov.error ? <ErrorState message={ov.error} onRetry={() => void ov.reload()} /> : <Skeleton lines={6} label="Loading your application" />}
    </div>
  );
  const names = new Map(d.documents_detail.map((x) => [x.document_id, x.filename]));
  const items: TimelineItem[] = [...d.timeline].reverse().filter((e) => e.detail).slice(0, 40).map((e) => ({
    at: e.at, title: e.detail, detail: e.document_id && names.get(e.document_id) ? names.get(e.document_id) : undefined,
  }));
  const newUploads = Object.entries(uploads).filter(([k]) => k.startsWith("new:"));

  const needs = d.outstanding.filter((o) => o.blocking);
  const working = ACTIVE.has(d.stage_slug);
  const now = decided || d.final_summary.available && needs.length === 0 ? { cls: "done", h: d.final_summary.outcome === "APPROVE" ? "Your application was approved" : "A decision has been recorded", p: d.final_summary.outcome === "APPROVE" ? "A KYC officer reviewed your documents. There is nothing more to send." : "Read what the officer wrote under Decision, and what to do next." }
    : needs.length > 0 ? { cls: "", h: needs.length === 1 ? "One thing is needed from you" : `${needs.length} things are needed from you`, p: "Send these and we will carry on from where we stopped." }
    : d.documents_detail.length === 0 ? { cls: "", h: "Add your first document", p: "We start reading as soon as it arrives. You can add the rest later." }
    : working ? { cls: "calm", h: "We are working on your documents", p: "There is nothing you need to do. This page updates by itself." }
    : { cls: "calm", h: "Your papers are with a KYC officer", p: "There is nothing you need to do. We will notify you when the officer replies or decides." };

  return (
    <div className="k-stack">
      <PageHead
        title={d.business_name} back={{ label: "All applications", onClick: onBack }}
        sub={<>Application ID <CopyId value={d.application_id} label="Copy application ID" /></>}
        chips={<><Chip tone={stageTone(d.stage_slug)}>{d.stage}</Chip><Chip tone={d.assigned_officer ? "info" : "neutral"}>{d.assigned_officer ?? "Officer being assigned"}</Chip></>}
        actions={<><button className="btn sm" onClick={() => setReport(true)}><Printer size={14} aria-hidden="true" />Download report</button><button className="btn sm" onClick={() => void ov.reload()} disabled={ov.loading}><RefreshCw size={14} aria-hidden="true" />Refresh</button></>}
      />
      {ov.error && <ErrorState message={`Could not refresh: ${ov.error}`} onRetry={() => void ov.reload()} />}
      {notice && <div className="okmsg banner-ok" role="status">{notice}</div>}
      {err && <div className="err" role="alert">{err}</div>}

      <section className={`attn ${now.cls}`} aria-label="What to do now">
        <div><h2>{now.h}</h2><p>{now.p}</p></div>
        {!decided && d.documents_detail.length === 0 && <button className="btn primary" disabled={offline} onClick={() => pick.current?.click()}><UploadCloud size={16} aria-hidden="true" />Choose files</button>}
        {!decided && d.outstanding.length > 0 && <ul aria-label="Outstanding requirements">{d.outstanding.map((o, i) => {
          const doc = o.document_id ? d.documents_detail.find((x) => x.document_id === o.document_id) : undefined;
          return (
            <li key={i}><Chip tone={o.blocking ? "warn" : "neutral"}>{o.blocking ? "Required" : "Recommended"}</Chip>
              <span>{o.message}{doc ? <> <b>({doc.filename})</b></> : null}</span>
              {doc ? doc.can_replace && <button className="btn sm primary" disabled={offline} onClick={() => document.getElementById(`rep-${doc.document_id}`)?.click()}>Send a new copy</button>
                : <button className="btn sm primary" disabled={offline} onClick={() => pick.current?.click()}>Add this document</button>}</li>);
        })}</ul>}
      </section>

      <div className="k-split">
        <div>
          <Card title="Your documents" sub="Each file shows what the document check found. This is not a KYC decision." id="documents"
            actions={!decided && <><button className="btn sm primary" disabled={offline} onClick={() => pick.current?.click()}><UploadCloud size={14} aria-hidden="true" />Add documents</button>
              <input ref={pick} type="file" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.txt" aria-label="Choose documents to upload" onChange={(e) => { if (e.target.files?.length) void uploadNew(e.target.files); e.target.value = ""; }} /></>}>
            {!decided && (
              <div className={`dropzone2 ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) void uploadNew(e.dataTransfer.files); }}>
                <UploadCloud size={20} aria-hidden="true" /> Drag files here, or use Add documents. PDF, PNG, JPG or text, up to 10 MB each.
              </div>
            )}
            {newUploads.length > 0 && <ul className="send-list" aria-label="Files being sent">{newUploads.map(([k, u]) => <UploadLine key={k} u={u} onDismiss={() => drop(k)} />)}</ul>}
            {d.documents_detail.length === 0
              ? <EmptyState title="No documents yet">Add your business documents above. We will start reading as soon as they arrive.</EmptyState>
              : <ul className="doc-list" aria-label="Your documents">{d.documents_detail.map((doc) => <DocRow key={doc.document_id} doc={doc} up={uploads[doc.document_id]} offline={offline || decided} onReplace={(f) => void replace(doc, f)} onDismiss={() => drop(doc.document_id)} onLook={() => setLook(doc)} />)}</ul>}
            <p className="fine">{d.documents_detail[0]?.final_decision ?? "Document checks are not part of the decision. Only a KYC officer decides."}</p>
            {d.replacement_history.length > 0 && <p className="fine">A new copy is read again on its own. The case summary updates after that, once the checks have run on all your current files.</p>}
          </Card>
          <section className="sec"><header className="card-h"><div><h2>Progress summary</h2></div><ModeBadge mode={d.progress_summary.mode} /></header>
            <p>{d.progress_summary.text}</p>
            {d.progress_summary.note && <p className="muted">{d.progress_summary.note}</p>}
            <p className="fine">{d.progress_summary.mode === "deterministic" ? "This summary is written from fixed rules, not by an AI model." : d.progress_summary.mode === "unavailable" ? "The AI model could not be reached; this automated summary is shown instead." : d.progress_summary.mode === "sample" ? "Sample mode: no AI model was asked." : "Written by an AI model and checked against your case record."}</p>
          </section>
          <section className="sec"><h2>Activity</h2>
            {items.length === 0 ? <EmptyState title="Nothing yet">Activity appears as soon as you add a document.</EmptyState> : <div style={{ marginTop: 12 }}><Timeline items={items} label="Case activity" /></div>}
          </section>
          {d.replacement_history.length > 0 && <section className="sec"><h2>Replaced files</h2><p className="muted">Earlier versions are kept for the record.</p>
            <ul className="plain-list">{d.replacement_history.map((r) => <li key={r.replacement_document_id}><History size={14} aria-hidden="true" /> <b>{r.filename}</b> was replaced {fmtTime(r.replaced_at)} by {names.get(r.replacement_document_id) ?? "a new version"}.</li>)}</ul></section>}
        </div>
        <aside>
          <Card title="Decision" sub="Separate from document checks"><FinalBlock d={d} /></Card>
          <Card title="Where it is now"><div className="track-v"><StageTrack stages={d.stages} current={d.stage} message={d.stage_detail?.message} /></div></Card>
          <OwnerChat s={s} id={id} offline={offline} />
        </aside>
      </div>
      {look && <FilePreview s={s} id={id} doc={look} onClose={() => setLook(null)} />}
      {report && <OwnerReportDialog s={s} id={id} onClose={() => setReport(false)} />}
    </div>
  );
}

const STEPS = ["Received", "Read", "Checked", "Result"];
/** Where one file really is, from the status the server reports for it. */
function Life({ code }: { code: string }) {
  const at = code === "waiting" ? 0 : code === "reading" ? 1 : code === "comparing" ? 2 : 3;
  const last = code === "readable_consistent" ? "past" : code === "clearer_copy" || code === "replace_required" ? "stop" : "live";
  const word = ["Received, waiting to be read", "Being read now", "Being checked now", last === "past" ? "Finished" : last === "stop" ? "Needs another copy" : "With our team"][at];
  return <div className="life" role="img" aria-label={`Progress of this file: ${word}`}>{STEPS.map((s, i) => <span key={s} className={i < at ? "past" : i === at ? (at === 3 ? last : "live") : ""}>{i === 3 && at === 3 ? word : s}</span>)}</div>;
}

/** The owner's own file, exactly as uploaded. Officers never get this view; they see a masked copy. */
function FilePreview({ s, id, doc, onClose }: { s: Session; id: string; doc: OwnerDoc; onClose: () => void }) {
  const [v, setV] = useState<{ url: string; type: string; text?: string } | null>(null); const [err, setErr] = useState("");
  useEffect(() => {
    let live = true, url = "";
    api.ownerFile(s, id, doc.document_id).then(async (b) => { const text = b.type.startsWith("text/") ? await b.text() : undefined; if (!live) return; url = URL.createObjectURL(b); setV({ url, type: b.type, text }); }).catch((x) => { if (live) setErr(errText(x)); });
    return () => { live = false; if (url) URL.revokeObjectURL(url); };
  }, [s, id, doc.document_id]);
  return (
    <Dialog title={doc.filename} onClose={onClose} wide>
      {err ? <ErrorState message={err} /> : !v ? <Skeleton lines={5} label="Opening your file" />
        : v.text !== undefined ? <pre className="viewer-text">{v.text}</pre>
        : v.type.startsWith("image/") ? <img className="preview" src={v.url} alt={`Your file ${doc.filename}`} />
        : <iframe className="preview" src={v.url} title={`Your file ${doc.filename}`} />}
      <p className="fine">Only you see your file like this. KYC officers work from a copy with personal details covered.</p>
      {v && <div className="row-gap end"><a className="btn" href={v.url} download={doc.filename}>Save a copy</a></div>}
    </Dialog>
  );
}

function FinalBlock({ d }: { d: OwnerOverview }) {
  const f = d.final_summary;
  if (!f.available) return (
    <>
      <p><Chip tone="neutral">Not decided yet</Chip></p>
      <p className="muted">{f.message} A KYC officer will review your documents and record a decision. Document checks below never count as a decision.</p>
    </>
  );
  return (
    <div role="status" aria-label="Decision">
      <p><Chip tone={f.outcome === "APPROVE" ? "ok" : "warn"}>{f.outcome === "APPROVE" ? "Decision recorded: approved" : "Decision recorded"}</Chip></p>
      <p><b>{f.message}</b></p>
      {f.next_steps && <p>{f.next_steps}</p>}
      <p className="muted">Recorded {fmtDate(f.recorded_at ?? "")}{f.reviewed_by ? ` by ${f.reviewed_by}` : ""}. A person made this decision, not the software.</p>
      {f.note && <p className="fine">{f.note}</p>}
    </div>
  );
}

function UploadLine({ u, onDismiss }: { u: Busy; onDismiss?: () => void }) {
  return (
    <li className="send-line">
      <b>{u.name}</b>
      {u.error ? <><span className="err" role="alert">Not saved: {u.error}</span>{onDismiss && <button className="btn sm" onClick={onDismiss}>Dismiss</button>}</>
        : <div className="bar" role="progressbar" aria-valuenow={u.pct} aria-valuemin={0} aria-valuemax={100} aria-label={`Sending ${u.name}`}><i style={{ width: `${u.pct}%` }} /></div>}
    </li>
  );
}

function DocRow({ doc, up, offline, onReplace, onDismiss, onLook }: { doc: OwnerDoc; up?: Busy; offline: boolean; onReplace: (f: File) => void; onDismiss: () => void; onLook: () => void }) {
  const pick = useRef<HTMLInputElement>(null);
  const why = doc.failure_reason ?? (doc.status.code === "readable_consistent" ? null : doc.status.detail);
  const sending = up && !up.error;
  return (
    <li className="doc-row">
      <div className="doc-top">
        <span className="doc-ico" aria-hidden="true"><FileText size={18} /></span>
        <div className="doc-name">
          <b>{doc.filename}</b>
          <span className="muted">{doc.type_label} · version {doc.version} · {fmtSize(doc.size_bytes)} · added {fmtDate(doc.uploaded_at)}</span>
        </div>
        <div className="doc-status">
          <Chip tone={checkTone(doc.status.code)} title="Result of the document check. This is not a KYC decision.">{doc.status.label}</Chip>
        </div>
      </div>
      <Life code={doc.needs_replacement ? "replace_required" : doc.status.code} />
      {why && <p className={`doc-why ${doc.needs_replacement ? "need" : ""}`}>{why}</p>}
      <p className="fine">Document check: {doc.verification}</p>
      <div className="doc-actions">
        <button className="btn sm" onClick={onLook} aria-label={`View your file ${doc.filename}`}><Eye size={14} aria-hidden="true" />View</button>
        {doc.can_replace && (
          <>
            <button className={`btn sm ${doc.needs_replacement ? "primary" : ""}`} disabled={offline || !!sending} onClick={() => pick.current?.click()} aria-label={`Replace this file: ${doc.filename}`}>
              <UploadCloud size={14} aria-hidden="true" />Replace this file
            </button>
            <input ref={pick} id={`rep-${doc.document_id}`} type="file" hidden accept=".pdf,.png,.jpg,.jpeg,.txt" aria-label={`Choose a replacement for ${doc.filename}`} data-doc={doc.document_id} onChange={(e) => { const f = e.target.files?.[0]; if (f) onReplace(f); e.target.value = ""; }} />
          </>
        )}
        {doc.history.length > 1 && (
          <details className="versions"><summary>Version history ({doc.history.length})</summary>
            <ol>{doc.history.map((h) => <li key={h.version}><b>Version {h.version}</b> {h.filename}{h.current ? " (current)" : ""} · added {fmtDate(h.uploaded_at)}{h.replaced_at ? ` · replaced ${fmtDate(h.replaced_at)}` : ""}</li>)}</ol>
          </details>
        )}
      </div>
      {up && <ul className="send-list"><UploadLine u={up} onDismiss={onDismiss} /></ul>}
    </li>
  );
}
