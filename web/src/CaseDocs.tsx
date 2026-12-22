import { Eye, FileText, ScanText } from "lucide-react";
import { useState } from "react";
import { api, errText, type CaseDoc, type EvidenceRef, type Session, type Workspace } from "./api";
import { checkTone, fmtDate, titleCase } from "./plain";
import { Card, Chip, EmptyState } from "./ds";
import MaskedViewer from "./MaskedViewer";
import { CheckRow, docType } from "./caseParts";

export type Open = { doc: Pick<CaseDoc, "document_id" | "filename" | "version">; page: number | null; line: number | null };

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

/** A misread value is corrected beside the original reading. The server decides whether the checks may use it. */
function CorrectValue({ s, appId, e, reload }: { s: Session; appId: string; e: EvidenceRef; reload: () => void }) {
  const [value, setValue] = useState(""); const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false); const [msg, setMsg] = useState(""); const [err, setErr] = useState("");
  async function send() {
    setBusy(true); setErr(""); setMsg("");
    try { const r = await api.correctValue(s, appId, e.document_id, e.evidence_id, value.trim(), reason.trim()); setMsg(r.duplicate ? "You already recorded this correction." : r.note); setValue(""); setReason(""); reload(); }
    catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  return (
    <details className="versions correct"><summary>Correct “{titleCase(e.field)}”</summary>
      <p className="muted">Compare it with the page first. The original reading is always kept.</p>
      <label htmlFor="cv">What the document says</label><input id="cv" className="field" value={value} maxLength={400} autoComplete="off" onChange={(x) => setValue(x.target.value)} />
      <label htmlFor="cr">Why the reading is wrong (10+ characters)</label><textarea id="cr" className="field" rows={2} maxLength={500} value={reason} onChange={(x) => setReason(x.target.value)} />
      <div className="err" role="alert">{err}</div>{msg && <div className="okmsg" role="status">{msg}</div>}
      <button className="btn sm" disabled={busy || !value.trim() || reason.trim().length < 10} onClick={() => void send()}>{busy ? "Saving…" : "Save correction"}</button>
    </details>
  );
}

const METHOD: Record<string, string> = { ocr: "Local OCR", text_layer: "Text already in the PDF", plain_text: "Plain text file", json: "Structured file" };
const how = (m: string) => METHOD[m] ?? titleCase(m);

/** The Reader: what arrived, how it was read, how sure the reading is, and each value beside the masked page it came from. */
export default function CaseDocs({ d, s, view, onView, onLine, onClose, onEvidence, reload }: { d: Workspace; s: Session; view: Open | null; onView: (doc: Open["doc"]) => void; onLine: (docId: string, page: number, line: number | null) => void; onClose: () => void; onEvidence: (id: string) => void; reload: () => void }) {
  const fields = view ? d.evidence_references.filter((e) => e.document_id === view.doc.document_id) : [];
  const [pick, setPick] = useState(""); // several values can share one line, so the line alone does not say which was picked
  const picked = fields.find((e) => e.evidence_id + e.field === pick);
  // The API finds a value by its evidence id alone, so only the first value under an id can be corrected safely.
  const correctable = picked && fields.find((e) => e.evidence_id === picked.evidence_id) === picked;
  return (
    <div className="k-stack">
      <div id="viewer-anchor" />
      {view && (
        <div className="compare">
          <MaskedViewer s={s} appId={d.application.id} doc={view.doc} page={view.page} line={view.line} onClose={onClose} />
          <section className="fields" aria-label="Values the Reader extracted">
            <h3>What the Reader extracted</h3>
            {fields.length === 0 ? <p className="muted">No values were extracted from this version.</p> : (
              <ul>{fields.map((e) => (
                <li key={e.evidence_id}><button type="button" aria-pressed={picked === e || (!picked && view.line !== null && view.line === e.line)} onClick={() => { setPick(e.evidence_id + e.field); onLine(e.document_id, e.page, e.line); }}>
                  <span>{titleCase(e.field)}</span><b className="mono">{e.value}</b><small>{e.line ? `Line ${e.line}` : `Page ${e.page}`}{e.reading_uncertainty >= 1 ? " · could not be read" : e.reading_uncertainty > 0 ? ` · ${Math.round(e.reading_uncertainty * 100)}% uncertain` : ""}{e.suspected_injection ? " · instruction-like text ignored" : ""}</small>
                </button></li>))}</ul>
            )}
            {picked && correctable && d.stage.slug !== "completed" && <CorrectValue key={pick} s={s} appId={d.application.id} e={picked} reload={reload} />}
            <p className="fine">Pick a value to find it on the page{d.stage.slug !== "completed" ? " or correct a misreading" : ""}. Values are masked.</p>
          </section>
        </div>
      )}
      <Card title={<><ScanText size={17} aria-hidden="true" /> Documents and findings</>} sub="Read on KYCBOT's own worker, not by a generative AI model. Unclear text is reported, never guessed.">
        {d.documents.length === 0 ? <EmptyState title="No documents yet">The owner has not uploaded anything.</EmptyState> : (
          <ul className="doc-list" aria-label="Case documents">{d.documents.map((x) => {
            const conf = x.reading.pages.filter((p) => p.mean_confidence !== null);
            return (
              <li key={x.document_id} id={`doc-${x.document_id}`} className="doc-row">
                <div className="doc-top">
                  <span className="doc-ico" aria-hidden="true"><FileText size={18} /></span>
                  <div className="doc-name"><b>{x.filename}</b><span className="muted">{docType(x.type)} · version {x.version} · added {fmtDate(x.uploaded_at)}</span></div>
                  <div className="doc-status"><Chip tone={checkTone(x.check_outcome.code)}>{x.check_outcome.label}</Chip></div>
                </div>
                <dl className="facts">
                  <div><dt>Reading</dt><dd>{x.reading.status === "ok" ? "Complete" : x.reading.status ? titleCase(x.reading.status) : "Not completed"}</dd></div>
                  <div><dt>Method</dt><dd>{[...new Set(x.reading.pages.map((p) => how(p.method)))].join(", ") || "Not read yet"}</dd></div>
                  <div><dt>Pages</dt><dd>{x.reading.pages.length || "None"}</dd></div>
                  <div><dt>Confidence</dt><dd>{conf.length ? `${Math.round((conf.reduce((n, p) => n + p.mean_confidence!, 0) / conf.length) * 100)}%` : "Not reported"}</dd></div>
                </dl>
                <p className="muted">{x.check_outcome.detail} {x.verification}</p>
                {[...x.reading.reasons, ...x.reading.warnings].map((r, i) => <p key={i} className="doc-why need">{r}</p>)}
                {x.findings.length > 0 && <ul className="check-list">{x.findings.map((f, i) => <CheckRow key={i} c={{ ...f, evidence_ids: f.evidence }} docs={d.documents} onEvidence={onEvidence} />)}</ul>}
                <div className="doc-actions">
                  <button className="btn sm primary" onClick={() => onView(x)} aria-label={`View masked copy of ${x.filename}`}><Eye size={14} aria-hidden="true" />View masked copy</button>
                  {d.stage.slug !== "completed" && <RequestCopy s={s} appId={d.application.id} doc={x} reload={reload} />}
                  {x.previous_versions.length > 0 && (
                    <details className="versions"><summary>Previous versions ({x.previous_versions.length})</summary>
                      <ol>{x.previous_versions.map((p) => <li key={p.document_id}><b>Version {p.version}</b> {p.filename} · added {fmtDate(p.uploaded_at)}{p.replaced_at ? ` · replaced ${fmtDate(p.replaced_at)}` : ""} <button className="btn sm" onClick={() => onView(p)} aria-label={`View masked copy of ${p.filename}, version ${p.version}`}><Eye size={14} aria-hidden="true" />View masked copy</button></li>)}</ol>
                    </details>)}
                </div>
              </li>);
          })}</ul>
        )}
        <p className="fine">{d.original_access}</p>
      </Card>
    </div>
  );
}
