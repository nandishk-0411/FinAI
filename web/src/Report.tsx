import { useEffect, useState } from "react";
import { Download, Printer } from "lucide-react";
import { api, errText, type Session } from "./api";
import { DECISION, fmtDate, titleCase } from "./plain";
import { Dialog, ErrorState, Skeleton, useLoad } from "./ds";

/** The report prints on its own: the browser's print dialog also saves it as a PDF. */
function Frame({ s, id, who, title, ready, error, retry, onClose, children }: { s: Session; id: string; who: "owner" | "officer"; title: string; ready: boolean; error: string; retry: () => void; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => { document.body.classList.add("print-report"); return () => document.body.classList.remove("print-report"); }, []);
  const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  async function save() {
    setBusy(true); setErr("");
    try {
      const url = URL.createObjectURL(await api.reportFile(s, id, who)), a = document.createElement("a");
      a.href = url; a.download = `KYCBOT-report-${id}.html`; a.click(); window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  return (
    <Dialog title={title} onClose={onClose} wide>
      {error && !ready ? <ErrorState message={error} onRetry={retry} /> : !ready ? <Skeleton lines={6} label="Preparing the report" /> : (
        <><article className="report">{children}</article>
          <div className="err no-print" role="alert">{err}</div>
          <div className="row-gap end no-print"><button className="btn" disabled={busy} onClick={() => void save()}><Download size={15} aria-hidden="true" />{busy ? "Preparing…" : "Download file"}</button><button className="btn primary" onClick={() => window.print()}><Printer size={15} aria-hidden="true" />Print or save as PDF</button></div></>)}
    </Dialog>
  );
}

export function OwnerReportDialog({ s, id, onClose }: { s: Session; id: string; onClose: () => void }) {
  const r = useLoad(() => api.ownerReport(s, id), [s, id]);
  const d = r.data;
  return (
    <Frame s={s} id={id} who="owner" title="Your application report" ready={!!d} error={r.error} retry={() => void r.reload()} onClose={onClose}>
      {d && <>
        <h3>{d.application.business_name}</h3><p>Application {d.application.id}. Submitted {fmtDate(d.application.submitted_at)}. Current stage: {d.application.stage.stage}.</p>
        <p>{d.summary.text}</p>
        <h3>Decision</h3><p>{d.final_summary.message}{d.final_summary.next_steps ? ` ${d.final_summary.next_steps}` : ""}</p>
        <h3>Documents</h3><table className="tbl"><thead><tr><th>File</th><th>Version</th><th>Document check</th></tr></thead><tbody>{d.documents.map((x) => <tr key={x.document_id}><td>{x.filename}</td><td>{x.version}</td><td>{x.check_outcome.label}</td></tr>)}</tbody></table>
        {d.outstanding_requirements.length > 0 && <><h3>Still needed from you</h3><ul>{d.outstanding_requirements.map((o, i) => <li key={i}>{o.message}{o.document_id ? ` (${d.documents.find((x) => x.document_id === o.document_id)?.filename ?? "your file"})` : ""}</li>)}</ul></>}
        <p className="fine">{d.note} Report version {d.version}, prepared {fmtDate(d.generated_at)}.</p>
      </>}
    </Frame>
  );
}

export function OfficerReportDialog({ s, id, onClose }: { s: Session; id: string; onClose: () => void }) {
  const r = useLoad(() => api.officerReport(s, id), [s, id]);
  const d = r.data;
  const story = typeof d?.narrative === "string" ? d.narrative : d?.narrative?.text;
  return (
    <Frame s={s} id={id} who="officer" title="Case report" ready={!!d} error={r.error} retry={() => void r.reload()} onClose={onClose}>
      {d && <>
        <h3>{d.application.business_name}</h3><p>Application {d.application.id}. Submitted {fmtDate(d.application.submitted_at)}. Stage: {d.application.stage}. Officer: {d.assigned_officer?.display_name ?? "not assigned"}.</p>
        {story && <p>{story}</p>}
        <h3>Documents</h3><table className="tbl"><thead><tr><th>File</th><th>Type</th><th>Version</th><th>Document check</th></tr></thead><tbody>{d.documents.map((x) => <tr key={x.document_id}><td>{x.filename}</td><td>{x.type ? titleCase(x.type) : "Not recognised"}</td><td>{x.version}</td><td>{x.check_outcome.label}</td></tr>)}</tbody></table>
        <h3>Unresolved issues</h3>{d.issues.unresolved.length ? <ul>{d.issues.unresolved.map((i, n) => <li key={n}>{i.detail}</li>)}</ul> : <p>None recorded.</p>}
        {d.issues.resolved.length > 0 && <><h3>Resolved issues</h3><ul>{d.issues.resolved.map((i, n) => <li key={n}>{i.detail}</li>)}</ul></>}
        <h3>What was verified</h3><ul>{d.verification.sources.map((v) => <li key={v.source}><b>{v.source}:</b> {v.performed ? "performed" : "not performed"}. {v.proves}</li>)}</ul>
        <h3>Decisions</h3>{d.decision_history.length ? <ul>{d.decision_history.map((h, n) => <li key={n}>{DECISION[h.outcome] ?? h.outcome}, {fmtDate(h.at)}{h.by ? `, ${h.by}` : ""}. {h.reason}</li>)}</ul> : <p>No decision has been recorded.</p>}
        <p className="fine">{d.note} Report version {d.version}.</p>
      </>}
    </Frame>
  );
}
