import { Suspense, lazy, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, errText, type OpsJob, type OpsOverview, type OpsRun, type Session } from "./api";
import { ACTION, EXC, MODE_LABEL, ago, fmtDate, titleCase, type Tone } from "./plain";
import { Bars, Card, Chip, EmptyState, ErrorState, Metric, ModeBadge, PageHead, Panel, Skeleton, SplitBar, Tabs, useLoad } from "./ds";

const Controls = lazy(() => import("./ManagerControls"));
type Tab = "overview" | "workflow" | "people" | "cases" | "governance";
const MODES = ["model", "deterministic", "sample", "unavailable", "human_review_required"] as const;
const jobTone = (st: string): Tone => (st === "succeeded" ? "ok" : st === "failed" ? "danger" : st === "needs_human" ? "warn" : st === "running" ? "info" : "neutral");

export default function Manager({ s, offline }: { s: Session; offline: boolean }) {
  const ov = useLoad((signal) => api.opsOverview(s, signal), [s], () => 10000);
  const [tab, setTab] = useState<Tab>("overview");
  const d = ov.data;
  return (
    <div className="k-stack">
      <PageHead title="AI operations" sub={d ? `Every figure is computed from stored records. Updated ${ago(d.generated_at)}.` : "Live view of the KYC workflow"}
        actions={<button className="btn sm" onClick={() => void ov.reload()} disabled={ov.loading}><RefreshCw size={14} aria-hidden="true" />Refresh</button>} />
      {ov.error && !d ? <ErrorState message={ov.error} onRetry={() => void ov.reload()} /> : !d ? <Skeleton lines={5} label="Loading operations" /> : (
        <>
          {ov.error && <ErrorState message={`Could not refresh: ${ov.error}`} onRetry={() => void ov.reload()} />}
          <Tabs label="Operations sections" value={tab} onChange={setTab} items={[
            { id: "overview", label: "Overview" }, { id: "workflow", label: "Workflow", count: d.exceptions.length || undefined },
            { id: "people", label: "Officers & access" }, { id: "cases", label: "Cases & overrides" }, { id: "governance", label: "Governance" }]} />
          {tab === "overview" && <Panel id="overview"><Overview d={d} /></Panel>}
          {tab === "workflow" && <Panel id="workflow"><Workflow s={s} d={d} offline={offline} reload={() => void ov.reload()} /></Panel>}
          {(tab === "people" || tab === "cases" || tab === "governance") && (
            <Panel id={tab}><Suspense fallback={<Skeleton lines={4} label="Loading controls" />}><Controls s={s} d={d} section={tab} offline={offline} reload={() => void ov.reload()} /></Suspense></Panel>
          )}
        </>
      )}
    </div>
  );
}

const runTone = (k: string): Tone => (k === "completed" ? "ok" : k === "failed" ? "danger" : k === "escalated" ? "warn" : "info");
const sum = (o: Record<string, number>) => Object.values(o).reduce((a, b) => a + b, 0);

function Overview({ d }: { d: OpsOverview }) {
  const ps = d.jobs.processing_seconds;
  const modeTotal = sum(d.supervisor.actions_by_mode);
  const sec = (n: number | null) => (n === null ? "n/a" : n < 60 ? `${n.toFixed(1)} s` : `${(n / 60).toFixed(1)} min`);
  return (
    <div className="k-stack">
      <div className="metrics" aria-label="Case totals">
        <Metric label="Cases" value={d.cases.total} />
        <Metric label="Completed" value={d.cases.completed} />
        <Metric label="Pending" value={d.cases.pending} />
        <Metric label="Awaiting an officer" value={d.cases.pending_assignment} tone={d.cases.pending_assignment ? "warn" : undefined} />
        <Metric label="Open exceptions" value={d.exceptions.length} tone={d.exceptions.length ? "warn" : undefined} />
        <Metric label="Workers alive" value={d.workers.alive} tone={d.workers.alive ? undefined : "warn"} hint={d.workers.alive ? undefined : "No worker has reported in"} />
      </div>
      <div className="ops">
        <Card title="Where cases stand" sub="By stored case status">
          <Bars label="Cases by status" items={Object.entries(d.cases.by_status).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ name: titleCase(k), value: v, of: d.cases.total }))} />
        </Card>
        <Card title="Officer workload" sub="Open cases against each officer's limit">
          {d.officers.length === 0 ? <EmptyState title="No officers yet">Invite one from Officers &amp; access.</EmptyState> : <Bars label="Open cases per officer" items={d.officers.map((o) => ({ name: <>{o.display_name}<small>{o.active ? titleCase(o.availability) : "Suspended"}</small></>, value: o.open_cases, of: o.max_open_cases, tone: o.open_cases >= o.max_open_cases ? "danger" : undefined, note: `Weighted load ${o.weighted_load}` }))} />}
        </Card>
      </div>
      <Card title="Document processing" sub="Every reading so far, including files replaced since">
        <div className="proc">
          <div><h3>Reading jobs by outcome</h3><SplitBar label="Reading jobs by outcome" parts={Object.entries(d.jobs.by_status).map(([k, v]) => ({ name: titleCase(k), value: v, tone: jobTone(k) }))} />
            {Object.keys(d.jobs.in_flight_by_stage).length > 0 && <p className="muted">In flight: {Object.entries(d.jobs.in_flight_by_stage).map(([k, v]) => `${titleCase(k)} ${v}`).join(", ")}</p>}</div>
          <div><h3>Time to read one document</h3>{ps.count === 0 ? <p className="muted">No finished job has been timed yet.</p> : <><ul className="bars times" aria-label="Processing time">{([["Median", ps.p50], ["95th percentile", ps.p95], ["Slowest", ps.max]] as const).map(([n, v]) => <li key={n}><span className="bar-n">{n}</span><span className="bar-t" aria-hidden="true"><i style={{ width: `${ps.max ? ((v ?? 0) / ps.max) * 100 : 0}%` }} /></span><b>{sec(v)}</b></li>)}</ul><p className="fine">Measured on {ps.count} finished job{ps.count === 1 ? "" : "s"}.</p></>}</div>
          <dl className="facts"><div><dt>Retries</dt><dd>{d.jobs.retries}</dd></div><div><dt>Expired leases</dt><dd>{d.jobs.expired_leases}</dd></div></dl>
        </div>
      </Card>
      <div className="ops">
        <Card title="What ran the agents" sub={`${modeTotal} supervisor action${modeTotal === 1 ? "" : "s"} recorded`}>
          {modeTotal === 0 ? <p className="muted">No supervisor actions have run yet.</p> : (
            <ul className="mode-list" aria-label="Supervisor actions by execution mode">{MODES.map((m) => (
              <li key={m}><ModeBadge mode={m} /><b>{d.supervisor.actions_by_mode[m] ?? 0}</b><span className="muted">{MODE_LABEL[m].hint}</span></li>))}</ul>
          )}
          {Object.keys(d.supervisor.model_fallbacks).length > 0 && <p className="muted">Model fallbacks: {Object.entries(d.supervisor.model_fallbacks).map(([k, v]) => `${titleCase(k)} ×${v}`).join(", ")}</p>}
          {Object.keys(d.supervisor.model_proposals_rejected).length > 0 && <p className="muted">Model proposals rejected: {Object.entries(d.supervisor.model_proposals_rejected).map(([k, v]) => `${titleCase(k)} ×${v}`).join(", ")}</p>}
          {d.supervisor.failed_actions > 0 && <p><Chip tone="danger">{d.supervisor.failed_actions} failed action{d.supervisor.failed_actions > 1 ? "s" : ""}</Chip></p>}
        </Card>
        <Card title="Supervisor activity">
          {Object.keys(d.supervisor.runs_by_status).length === 0 ? <p className="muted">No supervisor runs yet.</p> : <SplitBar label="Supervisor runs by status" parts={Object.entries(d.supervisor.runs_by_status).map(([k, v]) => ({ name: titleCase(k), value: v, tone: runTone(k) }))} />}
          {Object.keys(d.supervisor.succeeded_actions_by_type).length > 0 && <><h3>Completed actions</h3><Bars label="Completed supervisor actions" items={Object.entries(d.supervisor.succeeded_actions_by_type).sort((a, b) => b[1] - a[1]).map(([k, v]) => ({ name: ACTION[k] ?? titleCase(k), value: v }))} /></>}
        </Card>
      </div>
      <section className="sec"><header className="card-h"><div><h2>Evaluation</h2></div>{d.evaluation.status === "available" ? <Chip tone="ok">Results available</Chip> : <Chip tone="neutral">Not run</Chip>}</header>
        {d.evaluation.status === "available" ? <pre className="pre-box">{JSON.stringify(d.evaluation.results, null, 2)}</pre> : <p className="muted">No evaluation results are stored yet. They appear here after an evaluation run.</p>}</section>
      <Card title="Reader workers" sub={`Pipeline ${d.workers.pipeline_version}`}>
        {d.workers.workers.length === 0 ? <EmptyState title="No worker has reported">Documents cannot be read until a worker is running.</EmptyState> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Workers</caption><thead><tr><th>Worker</th><th>State</th><th>Last heartbeat</th><th>OCR engine</th><th>AI mode</th><th>Jobs done</th></tr></thead>
            <tbody>{d.workers.workers.map((w) => <tr key={w.worker_id}><td className="mono">{w.worker_id}</td><td><Chip tone={w.alive ? "ok" : "danger"}>{w.alive ? "Alive" : "Silent"}</Chip></td><td>{ago(w.last_seen)}</td><td>{w.ocr_engine}</td><td><ModeBadge mode={w.ai_mode} /></td><td>{w.jobs_done}</td></tr>)}</tbody></table></div>
        )}
      </Card>
      <Card title="Recent audit entries" sub="Newest first. Identifiers only; no business names or document text.">
        {d.recent_audit.length === 0 ? <p className="muted">No entries yet.</p> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Recent audit entries</caption><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Target</th></tr></thead>
            <tbody>{d.recent_audit.map((e) => <tr key={e.id}><td>{fmtDate(e.at)}</td><td>{e.actor_role ?? "system"}</td><td>{titleCase(e.action.replace(/\./g, " "))}</td><td className="mono">{e.target ?? "n/a"}</td></tr>)}</tbody></table></div>
        )}
      </Card>
    </div>
  );
}

function Workflow({ s, d, offline, reload }: { s: Session; d: OpsOverview; offline: boolean; reload: () => void }) {
  const [status, setStatus] = useState("");
  const jobs = useLoad(() => api.opsJobs(s, status), [s, status, d.generated_at]);
  const runs = useLoad(() => api.opsRuns(s), [s, d.generated_at]);
  const [msg, setMsg] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  async function run(fn: () => Promise<string>) { setBusy(true); setErr(""); setMsg(""); try { setMsg(await fn()); reload(); } catch (x) { setErr(errText(x)); } finally { setBusy(false); } }
  return (
    <div className="k-stack">
      <Card title="Exceptions" sub="Cases that need a person's attention" actions={
        <><button className="btn sm" disabled={offline || busy} onClick={() => void run(async () => { const r = await api.opsTick(s); return `Supervisor ran: ${r.runs_with_actions} run(s) acted, ${r.pending_assignments_assigned} assignment(s) made.`; })}>Run supervisor now</button>
          <button className="btn sm" disabled={offline || busy} onClick={() => void run(async () => `${(await api.opsRetryAssignments(s)).assigned} pending case(s) assigned.`)}>Retry assignments</button></>}>
        {msg && <div className="okmsg" role="status">{msg}</div>}<div className="err" role="alert">{err}</div>
        {d.exceptions.length === 0 ? <EmptyState title="No exceptions">Every case is moving or waiting on its owner.</EmptyState> : (
          <ul className="plain-list" aria-label="Exceptions">{d.exceptions.map((e, i) => <li key={i}><Chip tone="warn">{EXC[e.type] ?? titleCase(e.type)}</Chip> <code>{e.application_id}</code>{e.stage ? ` · ${titleCase(e.stage)}` : ""}{e.code ? ` · ${e.code}` : ""} · {ago(e.at)}</li>)}</ul>
        )}
      </Card>
      <Card title="Reading jobs" actions={<><label htmlFor="jf" className="sr-only">Filter by status</label><select id="jf" className="field sm" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">All statuses</option>{["queued", "running", "succeeded", "needs_human", "failed"].map((x) => <option key={x} value={x}>{titleCase(x)}</option>)}</select></>}>
        {jobs.error ? <ErrorState message={jobs.error} onRetry={() => void jobs.reload()} /> : !jobs.data ? <Skeleton lines={3} label="Loading jobs" /> : jobs.data.jobs.length === 0 ? <EmptyState title="No jobs match" /> : <JobTable jobs={jobs.data.jobs} />}
      </Card>
      <Card title="Supervisor runs">
        {runs.error ? <ErrorState message={runs.error} onRetry={() => void runs.reload()} /> : !runs.data ? <Skeleton lines={3} label="Loading runs" /> : runs.data.runs.length === 0 ? <EmptyState title="No runs yet" /> : <RunTable runs={runs.data.runs} />}
      </Card>
      <Card title="Automatic assignments" sub={`${sum(d.assignments.by_kind)} recorded: ${Object.entries(d.assignments.by_kind).map(([k, v]) => `${titleCase(k)} ${v}`).join(", ") || "none"}`}>
        {d.assignments.recent.length === 0 ? <p className="muted">No assignments yet.</p> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Recent assignments</caption><thead><tr><th>When</th><th>Application</th><th>Kind</th><th>Mode</th><th>Officer</th><th>Reason</th></tr></thead>
            <tbody>{d.assignments.recent.map((a, i) => <tr key={i}><td>{fmtDate(a.at)}</td><td className="mono">{a.application_id}</td><td>{titleCase(a.kind)}</td><td><ModeBadge mode={a.mode} /></td>
              <td>{d.officers.find((o) => o.officer_id === a.new_officer_id)?.display_name ?? "Not assigned"}</td><td>{a.reason ?? "n/a"}</td></tr>)}</tbody></table></div>
        )}
      </Card>
    </div>
  );
}

function JobTable({ jobs }: { jobs: OpsJob[] }) {
  return (
    <div className="tscroll"><table className="tbl"><caption className="sr-only">Reading jobs</caption><thead><tr><th>Application</th><th>Stage</th><th>Status</th><th>Attempts</th><th>Failure</th><th>Updated</th></tr></thead>
      <tbody>{jobs.map((j) => <tr key={j.id}><td className="mono">{j.application_id}</td><td>{titleCase(j.stage)}</td><td><Chip tone={jobTone(j.status)}>{titleCase(j.status)}</Chip></td><td>{j.attempts} / {j.max_attempts}{j.attempts > 1 ? " (retried)" : ""}</td><td>{j.failure_code ?? "n/a"}</td><td>{ago(j.updated_at)}</td></tr>)}</tbody></table></div>
  );
}
function RunTable({ runs }: { runs: OpsRun[] }) {
  return (
    <div className="tscroll"><table className="tbl"><caption className="sr-only">Supervisor runs</caption><thead><tr><th>Application</th><th>Status</th><th>Iterations</th><th>Retries</th><th>Stop reason</th></tr></thead>
      <tbody>{runs.map((r) => <tr key={r.id}><td className="mono">{r.application_id}</td><td><Chip tone={runTone(r.status)}>{titleCase(r.status)}</Chip></td><td>{r.iteration} / {r.max_iterations}</td><td>{r.retries_used} / {r.retry_budget}</td><td>{r.stop_reason ?? "n/a"}</td></tr>)}</tbody></table></div>
  );
}
