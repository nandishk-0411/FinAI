import { Ban, ShieldCheck } from "lucide-react";
import { api, type CaseAgentic, type GateTrace, type Safety as SafetyInfo, type Session } from "./api";
import { ACTION, fmtTime, titleCase } from "./plain";
import { Card, Chip, EmptyState, ErrorState, ModeBadge, Skeleton, Timeline, useLoad } from "./ds";

const LAYERS = [
  ["Input check", "Every tool request is checked before it runs: known tool, valid case, no personal data."],
  ["Restricted tools", "Specialists can only read this case. None of them can record a decision."],
  ["Output check", "What comes back is scanned again before anyone sees it."],
  ["Human decision", "Approval stays with the assigned KYC officer."],
];

/** Genuine records only: gate checks, the case audit trail and supervisor steps, exactly as the server stored them. */
export default function CaseSafety({ s, id }: { s: Session; id: string }) {
  const x = useLoad<[SafetyInfo, GateTrace[], CaseAgentic]>(() => Promise.all([api.safety(s, id), api.gateTraces(s, id), api.agentic(s, id)]), [s, id]);
  if (x.error && !x.data) return <ErrorState message={x.error} onRetry={() => void x.reload()} />;
  if (!x.data) return <Skeleton lines={6} label="Loading safety records" />;
  const [safe, traces, run] = x.data;
  const blocked = traces.filter((t) => t.status.startsWith("BLOCKED"));
  const steps = run.supervisor?.actions ?? [];
  return (
    <div className="k-stack">
      <Card title={<><ShieldCheck size={17} aria-hidden="true" /> Safety and activity</>} sub="Recorded by the server for this case. Nothing on this page is simulated."
        actions={<Chip tone={safe.chain.ok ? "ok" : "danger"}>{safe.chain.ok ? "Audit history unbroken" : "Audit history broken"}</Chip>}>
        <ol className="layers">{LAYERS.map(([t, p]) => <li key={t}><b>{t}</b><span>{p}</span></li>)}</ol>
        <dl className="facts"><div><dt>Checks recorded</dt><dd>{traces.length}</dd></div><div><dt>Actions blocked</dt><dd>{blocked.length}</dd></div><div><dt>File storage</dt><dd>{safe.vault.kind === "local" ? "Private local storage" : `Private ${titleCase(safe.vault.kind)} storage`}</dd></div><div><dt>AI mode</dt><dd>{titleCase(safe.ai_mode)}</dd></div></dl>
      </Card>
      {blocked.length > 0 && <section className="sec" aria-label="Blocked actions"><h2>Blocked actions</h2><ul className="check-list">{blocked.map((t) => <li key={t.id} className="check-row edge-danger"><div className="check-h"><b><Ban size={14} aria-hidden="true" /> {titleCase(t.tool_name)}</b><time className="muted">{fmtTime(t.created_at)}</time></div><p>{(t.gate_1_result.startsWith("BLOCKED") ? t.gate_1_result : t.gate_2_result).replace(/^BLOCKED:\s*/, "").replace("A HARD_FAIL cannot", "A case with a failed check cannot")}</p></li>)}</ul></section>}
      <section className="sec"><h2>Safety checks</h2>
        {traces.length === 0 ? <EmptyState title="No checks recorded yet">Checks appear here when a specialist or the Copilot uses a tool on this case.</EmptyState> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Safety checks</caption><thead><tr><th>When</th><th>Action</th><th>Input check</th><th>Output check</th><th>Result</th></tr></thead>
            <tbody>{traces.map((t) => <tr key={t.id}><td>{fmtTime(t.created_at)}</td><td>{titleCase(t.tool_name)}</td><td>{t.gate_1_result.startsWith("BLOCKED") ? "Stopped" : titleCase(t.gate_1_result.toLowerCase())}</td><td>{t.gate_2_result === "N/A" ? "Not reached" : t.gate_2_result.startsWith("BLOCKED") ? "Stopped" : titleCase(t.gate_2_result.toLowerCase())}</td><td><Chip tone={t.status === "OK" ? "ok" : t.status.startsWith("BLOCKED") ? "danger" : "warn"}>{t.status === "OK" ? "Allowed" : t.status.startsWith("BLOCKED") ? "Blocked" : titleCase(t.status.toLowerCase())}</Chip></td></tr>)}</tbody></table></div>
        )}
      </section>
      <div className="grid-2">
        <section className="sec"><h2>Supervisor steps</h2>{steps.length === 0 ? <p className="muted">No supervisor steps recorded.</p> : <Timeline label="Supervisor steps" items={[...steps].reverse().map((a) => ({ at: a.created_at, title: ACTION[a.action] ?? titleCase(a.action), detail: a.explanation, tone: a.status === "succeeded" ? "ok" : "warn", meta: <ModeBadge mode={a.mode} /> }))} />}</section>
        <section className="sec"><h2>Case history</h2>{safe.history.length === 0 ? <p className="muted">No entries yet.</p> : <Timeline label="Case history" items={safe.history.map((h) => ({ at: h.created_at, title: titleCase(h.action.replace(/\./g, " ")), detail: titleCase(h.actor_role ?? "system") }))} />}</section>
      </div>
    </div>
  );
}
