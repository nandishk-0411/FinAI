import { useCallback, useEffect, useRef, useState } from "react";
import { api, errText, type AiView, type PipelineHealth, type ProcessingDoc, type Session } from "./api";
import { fmtTime } from "./plain";

/** Honest mode labels: sample, rule-based, model-assisted and unavailable are never blurred together. */
const MODE: Record<string, string> = {
  live: "Model-assisted (hosted model)", local: "Model-assisted (local model)", sample: "SAMPLE: demo answers, not real AI",
  rule_based: "Rule-based checks only (no model)", unavailable: "AI unavailable: manual review", not_run: "Not run yet",
};
const OUTCOME: Record<string, string> = {
  completed_live: "Completed with a hosted model", completed_local: "Completed with a local model", completed_sample: "Sample output (demo only)",
  model_unavailable: "Model unavailable, a person must review", invalid_output: "Model answer rejected, a person must review",
  privacy_blocked: "Held back by the privacy check, a person must review", not_run: "Not run",
};

/** Owner: real per-file steps from the worker. No internal findings. */
export function OwnerProcessing({ s, id, refresh }: { s: Session; id: string; refresh: () => void }) {
  const [docs, setDocs] = useState<ProcessingDoc[]>([]);
  const done = useRef(refresh);  // keep the latest callback without restarting the poll
  done.current = refresh;
  useEffect(() => {
    let alive = true, t: ReturnType<typeof setTimeout>;
    const tick = async () => {
      try {
        const r = await api.processing(s, id);
        if (!alive) return;
        setDocs(r.documents);
        if (r.documents.some((d) => d.state === "queued" || d.state === "running")) t = setTimeout(tick, 4000); else done.current();
      } catch { if (alive) t = setTimeout(tick, 8000); }
    };
    void tick();
    return () => { alive = false; clearTimeout(t); };
  }, [s, id]);
  if (docs.length === 0) return null;
  return (
    <section className="card" aria-label="File processing">
      <h2>What is happening to your files</h2>
      <ul className="plain-list">
        {docs.map((d) => (
          <li key={d.document_id}>
            <b>{d.file}</b>: {d.state === "succeeded" ? "Read and passed to the bank team" : d.state === "needs_human" ? "A person at the bank will look at this file" : d.state === "failed" ? "Stopped (a newer copy replaced it)" : d.step}
            {d.retrying && <span className="t2"> · trying again (attempt {d.attempts + 1} of {d.max_attempts})</span>}
            {d.completed_at && <span className="t2"> · {fmtTime(d.completed_at)}</span>}
            {d.needs_replacement && <div className="hint">{d.message ?? "Please upload a clearer copy."} Delete this file and upload a replacement.</div>}
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Officer: extracted fields with uncertainty and evidence, investigator outcome, briefing, corrections. */
export function OfficerAi({ s, id }: { s: Session; id: string }) {
  const [v, setV] = useState<AiView | null>(null);
  const [err, setErr] = useState("");
  const [fix, setFix] = useState<{ doc: string; ev: string; value: string; reason: string } | null>(null);
  const load = useCallback(() => api.aiView(s, id).then(setV).catch((x) => setErr(errText(x))), [s, id]);
  useEffect(() => { void load(); }, [load]);
  if (!v) return <p className="t2" role="status">{err || "Loading…"}</p>;
  const inv = v.investigator;
  async function save() {
    if (!fix) return;
    try { await api.aiCorrect(s, id, { document_id: fix.doc, evidence_id: fix.ev, corrected_value: fix.value, reason: fix.reason }); setFix(null); await load(); } catch (x) { setErr(errText(x)); }
  }
  return (
    <div className="stack">
      <section className="card">
        <h2>AI status</h2>
        <p><b>{MODE[v.mode] ?? v.mode}</b> · {OUTCOME[inv?.status ?? "not_run"]}{inv?.provider ? ` · ${inv.provider}${inv.model ? ` / ${inv.model}` : ""}` : ""}</p>
        <p className="hint">Pipeline {v.pipeline_version}. This summary never approves or rejects anyone. A bank officer decides.</p>
        {v.status === "stale_after_correction" && <p className="hint" role="status">A field was corrected after this run. <button className="btn sm" onClick={() => void api.aiRerun(s, id).then(load)}>Re-run checks</button></p>}
        {err && <p className="err" role="alert">{err}</p>}
      </section>
      {v.briefing && (
        <section className="card"><h2>Officer briefing</h2>
          <p>{v.briefing.business.name} · entity type: {v.briefing.business.entity_type}</p>
          {v.briefing.missing_evidence.length > 0 && <p>Missing: {v.briefing.missing_evidence.join(", ")}</p>}
          {v.briefing.discrepancies.length > 0 && <ul>{v.briefing.discrepancies.map((x, i) => <li key={i}>{x}</li>)}</ul>}
          {v.briefing.follow_up_questions.length > 0 && <><h3>Suggested questions</h3><ul>{v.briefing.follow_up_questions.map((q, i) => <li key={i}>{q}</li>)}</ul></>}
        </section>
      )}
      {v.documents.map((d) => (
        <section className="card" key={d.document_id}>
          <h2>{d.type.replace(/_/g, " ")} <span className="t2">({d.status.replace(/_/g, " ")})</span></h2>
          {d.reasons.map((r, i) => <p className="hint" key={i}>{r}</p>)}
          <table className="tbl"><thead><tr><th>Field</th><th>Read as</th><th>Uncertainty</th><th>Status</th><th>Evidence</th><th /></tr></thead>
            <tbody>{d.fields.map((f) => (
              <tr key={f.evidence_id}>
                <td>{f.name}</td>
                <td>{f.correction ? <><s>{f.observed}</s> → {f.correction.value}</> : f.observed}{f.suspected_injection && <span className="pill blocked"> text aimed at the AI, ignored</span>}</td>
                <td>{Math.round(f.reading_uncertainty * 100)}%</td>
                <td title={f.reason}>{f.verification.replace(/_/g, " ")}</td>
                <td><code>p{f.page}</code> {f.method.replace("_", " ")}</td>
                <td><button className="btn sm" onClick={() => setFix({ doc: d.document_id, ev: f.evidence_id, value: "", reason: "" })}>Correct</button></td>
              </tr>))}</tbody></table>
        </section>
      ))}
      <section className="card"><h2>Checks</h2>
        <ul>{v.checks.map((c) => <li key={c.id}><b>{c.status.replace(/_/g, " ")}</b>: {c.detail}{c.synthetic && " (synthetic test registry)"}</li>)}</ul>
      </section>
      {fix && (
        <div className="card" role="dialog" aria-label="Correct a field">
          <h2>Correct a reading</h2>
          <p className="hint">The original reading is kept. Your name, reason and time are recorded.</p>
          <label>Corrected value<input value={fix.value} onChange={(e) => setFix({ ...fix, value: e.target.value })} /></label>
          <label>Reason (10+ characters)<input value={fix.reason} onChange={(e) => setFix({ ...fix, reason: e.target.value })} /></label>
          <button className="btn primary" disabled={!fix.value || fix.reason.length < 10} onClick={() => void save()}>Save correction</button>{" "}
          <button className="btn" onClick={() => setFix(null)}>Cancel</button>
        </div>
      )}
    </div>
  );
}

/** Manager: queue health, workers, provider and OCR availability. No customer content. */
export function ManagerPipeline({ s }: { s: Session }) {
  const [h, setH] = useState<PipelineHealth | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let alive = true;
    const go = () => api.pipeline(s).then((x) => alive && setH(x)).catch((x) => alive && setErr(errText(x)));
    void go();
    const t = setInterval(go, 10000);
    return () => { alive = false; clearInterval(t); };
  }, [s]);
  if (!h) return <p className="t2" role="status">{err || "Loading…"}</p>;
  return (
    <div className="grid2">
      <section className="card"><h2>Queue</h2>
        <p>Waiting {h.queue.queued} · Running {h.queue.running} · Done {h.queue.succeeded} · With a person {h.queue.needs_human} · Retries {h.queue.retries}</p>
        {h.queue.expired_leases > 0 && <p className="err">{h.queue.expired_leases} job(s) have an expired lease and will be retried.</p>}
        <p className="hint">Pipeline {h.policy.pipeline_enabled ? "enabled" : "off"} · real KYC data {h.policy.real_kyc_allowed ? "allowed" : "not allowed"}{h.policy.demo_mode ? " · demo mode" : ""}</p>
      </section>
      <section className="card"><h2>Workers and OCR</h2>
        {h.workers.length === 0 ? <p className="t2">No worker has reported in. Uploads wait in the queue.</p> : <ul>{h.workers.map((w) => <li key={w.worker_id}>{w.alive ? "Online" : "Offline"} · OCR {w.ocr_engine} · {MODE[w.ai_mode] ?? w.ai_mode} · {w.jobs_done} jobs</li>)}</ul>}
        <p className="hint">Scanned-file reading: {h.ocr.available ? "available" : "not available right now"}</p>
      </section>
      <section className="card"><h2>AI provider</h2>
        <p><b>{MODE[h.provider.mode]}</b>{h.provider.provider ? ` · ${h.provider.provider}${h.provider.model ? ` / ${h.provider.model}` : ""}` : ""}</p>
        {h.provider.external && !h.provider.external_allowed && <p className="hint">A hosted provider is configured but external processing is switched off.</p>}
        {h.provider.note && <p className="hint">{h.provider.note}</p>}
      </section>
      <section className="card"><h2>Failures needing a person</h2>
        {h.failures.length === 0 ? <p className="t2">None.</p> : <ul>{h.failures.map((f) => <li key={f.id}>{f.application_id} · {f.status.replace("_", " ")} · {f.failure_code} · tries {f.attempts}</li>)}</ul>}
      </section>
    </div>
  );
}
