import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, FileText, History, RefreshCw, UploadCloud } from "lucide-react";
import { api, errText, type OwnerDoc, type OwnerOverview, type Session } from "./api";
import { checkTone, fmtDate, fmtSize, fmtTime, stageTone } from "./plain";
import { Card, Chip, CopyId, EmptyState, ErrorState, ModeBadge, PageHead, Skeleton, StageTrack, Timeline, useLoad, type TimelineItem } from "./ds";
import OwnerChat from "./OwnerChat";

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

  return (
    <div className="k-stack">
      <PageHead
        title={d.business_name} back={{ label: "All applications", onClick: onBack }}
        sub={<>Application ID <CopyId value={d.application_id} label="Copy application ID" /></>}
        chips={<><Chip tone={stageTone(d.stage_slug)}>{d.stage}</Chip><Chip tone={d.assigned_officer ? "info" : "neutral"}>Officer: {d.assigned_officer ?? "Being assigned"}</Chip></>}
        actions={<button className="btn sm" onClick={() => void ov.reload()} disabled={ov.loading}><RefreshCw size={14} aria-hidden="true" />Refresh</button>}
      />
      {ov.error && <ErrorState message={`Could not refresh: ${ov.error}`} onRetry={() => void ov.reload()} />}
      {notice && <div className="okmsg banner-ok" role="status">{notice}</div>}
      {err && <div className="err" role="alert">{err}</div>}

      <Card title="Where your application is" sub="Each step below is reached only when it actually happens.">
        <StageTrack stages={d.stages} current={d.stage} message={d.stage_detail?.message} />
      </Card>

      <div className="grid-2">
        <Card title="Decision" sub="Separate from document checks">
          <FinalBlock d={d} />
        </Card>
        <Card title="What we still need from you">
          {d.outstanding.length === 0
            ? <p className="ok-line"><CheckCircle2 size={16} aria-hidden="true" /> Nothing else is needed from you right now.</p>
            : <ul className="need-list" aria-label="Outstanding requirements">{d.outstanding.map((o, i) => (
              <li key={i}><Chip tone={o.blocking ? "warn" : "neutral"}>{o.blocking ? "Required" : "Recommended"}</Chip>
                <span>{o.message}{o.document_id && names.get(o.document_id) ? <> <b>({names.get(o.document_id)})</b></> : null}</span></li>))}</ul>}
        </Card>
      </div>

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
          : <ul className="doc-list" aria-label="Your documents">{d.documents_detail.map((doc) => <DocRow key={doc.document_id} doc={doc} up={uploads[doc.document_id]} offline={offline || decided} onReplace={(f) => void replace(doc, f)} onDismiss={() => drop(doc.document_id)} />)}</ul>}
        <p className="fine">{d.documents_detail[0]?.final_decision ?? "Document checks are not part of the decision. Only a bank officer decides."}</p>
      </Card>

      <Card title="Progress summary" actions={<ModeBadge mode={d.progress_summary.mode} />}>
        <p>{d.progress_summary.text}</p>
        {d.progress_summary.note && <p className="muted">{d.progress_summary.note}</p>}
        <p className="fine">{d.progress_summary.mode === "deterministic" ? "This summary is written from fixed rules, not by an AI model." : d.progress_summary.mode === "unavailable" ? "The AI model could not be reached; this automated summary is shown instead." : d.progress_summary.mode === "sample" ? "Sample mode: no AI model was asked." : "Written by an AI model and checked against your case record."}</p>
      </Card>

      <div className="grid-2">
        <Card title="Activity" sub="What happened, newest first">
          {items.length === 0 ? <EmptyState title="Nothing yet">Activity appears as soon as you add a document.</EmptyState> : <Timeline items={items} label="Case activity" />}
        </Card>
        <Card title="Replaced files" sub="Earlier versions are kept for the record.">
          {d.replacement_history.length === 0 ? <p className="muted">No file has been replaced.</p>
            : <ul className="plain-list">{d.replacement_history.map((r) => <li key={r.replacement_document_id}><History size={14} aria-hidden="true" /> <b>{r.filename}</b> was replaced {fmtTime(r.replaced_at)} by {names.get(r.replacement_document_id) ?? "a new version"}.</li>)}</ul>}
        </Card>
      </div>

      <OwnerChat s={s} id={id} offline={offline} />
    </div>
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

function DocRow({ doc, up, offline, onReplace, onDismiss }: { doc: OwnerDoc; up?: Busy; offline: boolean; onReplace: (f: File) => void; onDismiss: () => void }) {
  const pick = useRef<HTMLInputElement>(null);
  const why = doc.failure_reason ?? (doc.status.code === "readable_consistent" ? null : doc.status.detail);
  const sending = up && !up.error;
  return (
    <li className="doc-row">
      <div className="doc-top">
        <span className="doc-ico" aria-hidden="true"><FileText size={18} /></span>
        <div className="doc-name">
          <b>{doc.filename}</b>
          <span className="muted">{doc.document_type ?? "Document type being identified"} · version {doc.version} · {fmtSize(doc.size_bytes)} · added {fmtDate(doc.uploaded_at)}</span>
        </div>
        <div className="doc-status">
          <Chip tone={checkTone(doc.status.code)} title="Result of the document check. This is not a KYC decision.">{doc.status.label}</Chip>
        </div>
      </div>
      {why && <p className={`doc-why ${doc.needs_replacement ? "need" : ""}`}>{why}</p>}
      <p className="fine">Document check: {doc.verification}</p>
      <div className="doc-actions">
        {doc.can_replace && (
          <>
            <button className={`btn sm ${doc.needs_replacement ? "primary" : ""}`} disabled={offline || !!sending} onClick={() => pick.current?.click()} aria-label={`Replace this file: ${doc.filename}`}>
              <UploadCloud size={14} aria-hidden="true" />Replace this file
            </button>
            <input ref={pick} type="file" hidden accept=".pdf,.png,.jpg,.jpeg,.txt" aria-label={`Choose a replacement for ${doc.filename}`} data-doc={doc.document_id} onChange={(e) => { const f = e.target.files?.[0]; if (f) onReplace(f); e.target.value = ""; }} />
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
