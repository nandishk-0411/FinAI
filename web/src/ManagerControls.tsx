import { Fragment, useState } from "react";
import { Check, Copy, KeyRound } from "lucide-react";
import { api, errText, type OpsOfficer, type OpsOverview, type RoleMigration, type Session } from "./api";
import { DECISION, ago, fmtDate, titleCase } from "./plain";
import { Card, Chip, EmptyState, ErrorState, ModeBadge, Skeleton, SplitBar, useLoad } from "./ds";

type Props = { s: Session; d: OpsOverview; section: "people" | "cases" | "governance"; offline: boolean; reload: () => void };
const MIN = 10;
/** One officer role: older access-level names are shown as KYC officer. */
const pol = (v: unknown) => [...new Set((Array.isArray(v) ? v : [v]).map((x) => String(x).replace(/credit_officer|junior_reviewer|auditor/g, "KYC officer")))].join(", ");

export default function Controls({ s, d, section, offline, reload }: Props) {
  return section === "people" ? <People s={s} d={d} offline={offline} reload={reload} />
    : section === "cases" ? <Cases s={s} d={d} offline={offline} reload={reload} />
    : <Governance s={s} d={d} offline={offline} reload={reload} />;
}

function Msg({ ok, err }: { ok: string; err: string }) {
  return <>{ok && <div className="okmsg" role="status">{ok}</div>}<div className="err" role="alert">{err}</div></>;
}

/* ------------------------------------------------------------ officers & access */
function People({ s, d, offline, reload }: Omit<Props, "section">) {
  const staff = useLoad(() => api.staff(s), [s, d.generated_at]);
  const codes = useLoad(() => api.invites(s), [s]);
  const [branch, setBranch] = useState(""); const [days, setDays] = useState(7);
  const [fresh, setFresh] = useState(""); const [copied, setCopied] = useState("");
  const [ok, setOk] = useState(""); const [err, setErr] = useState("");
  const [cap, setCap] = useState<Record<string, string>>({});
  async function act(fn: () => Promise<string | void>) { setErr(""); setOk(""); try { const m = await fn(); if (m) setOk(m); reload(); } catch (x) { setErr(errText(x)); } }
  const copy = async (c: string) => { try { await navigator.clipboard.writeText(c); setCopied(c); window.setTimeout(() => setCopied(""), 1500); } catch { /* clipboard blocked */ } };
  return (
    <div className="k-stack">
      <Msg ok={ok} err={err} />
      <Card title="Officers" sub="Workload, availability and access. Auto-assignment uses availability and open cases.">
        {d.officers.length === 0 ? <EmptyState title="No officers yet">Generate an invitation code below and give it to a new officer.</EmptyState> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Officers</caption>
            <thead><tr><th>Officer</th><th>Access</th><th>Availability</th><th>Open</th><th>Load</th><th>Capacity</th><th>Last assigned</th></tr></thead>
            <tbody>{d.officers.map((o: OpsOfficer) => (
              <tr key={o.officer_id}>
                <td><b>{o.display_name}</b><br /><small className="muted">{o.branch ?? "No branch"}</small></td>
                <td>{o.active ? <Chip tone="ok">Active</Chip> : <Chip tone="danger">Suspended</Chip>}<br />
                  {o.active ? <button className="btn sm danger" disabled={offline} onClick={() => void act(async () => { await api.staffUpdate(s, o.officer_id, { is_active: false }); return `${o.display_name} suspended.`; })}>Suspend</button>
                    : <button className="btn sm" disabled={offline} onClick={() => void act(async () => { await api.staffUpdate(s, o.officer_id, { is_active: true }); return `${o.display_name} reactivated.`; })}>Activate</button>}</td>
                <td><label className="sr-only" htmlFor={`av-${o.officer_id}`}>Availability for {o.display_name}</label>
                  <select id={`av-${o.officer_id}`} className="field sm" value={o.availability} disabled={offline} onChange={(e) => void act(async () => { await api.opsAvailability(s, o.officer_id, e.target.value as OpsOfficer["availability"]); return `${o.display_name} is now ${e.target.value}.`; })}>
                    <option value="available">Available</option><option value="busy">Busy</option><option value="away">Away</option></select></td>
                <td>{o.open_cases} / {o.max_open_cases}</td><td>{o.weighted_load}</td>
                <td><div className="row-gap"><label className="sr-only" htmlFor={`cap-${o.officer_id}`}>Maximum open cases for {o.display_name}</label>
                  <input id={`cap-${o.officer_id}`} className="field sm num-in" type="number" min={1} max={100} value={cap[o.officer_id] ?? String(o.max_open_cases)} onChange={(e) => setCap({ ...cap, [o.officer_id]: e.target.value })} />
                  <button className="btn sm" disabled={offline || !cap[o.officer_id] || Number(cap[o.officer_id]) === o.max_open_cases} onClick={() => void act(async () => { await api.opsAvailability(s, o.officer_id, o.availability, Number(cap[o.officer_id])); return `Capacity for ${o.display_name} saved.`; })}>Save</button></div></td>
                <td>{o.last_assigned_at ? ago(o.last_assigned_at) : "never"}</td>
              </tr>))}</tbody></table></div>
        )}
        {staff.error && <ErrorState message={staff.error} onRetry={() => void staff.reload()} />}
      </Card>
      <Card title="Officer invitation codes" sub="A code works once, for the branch you choose, and expires. Every new officer gets the same KYC Officer access.">
        <form className="inline-form" onSubmit={(e) => { e.preventDefault(); void act(async () => { const c = await api.inviteCreate(s, branch.trim(), days); setFresh(c.code); await codes.reload(); }); }}>
          <div className="grow"><label htmlFor="cb">Branch</label><input id="cb" className="field" value={branch} onChange={(e) => setBranch(e.target.value)} required /></div>
          <div><label htmlFor="cd">Expires in</label><select id="cd" className="field" value={days} onChange={(e) => setDays(+e.target.value)}>{[1, 3, 7, 14, 30].map((n) => <option key={n} value={n}>{n} day{n > 1 ? "s" : ""}</option>)}</select></div>
          <button className="btn primary" disabled={offline || !branch.trim()}><KeyRound size={15} aria-hidden="true" />Generate code</button>
        </form>
        {fresh && <Callout2 code={fresh} copied={copied === fresh} onCopy={() => void copy(fresh)} />}
        {codes.error ? <ErrorState message={codes.error} onRetry={() => void codes.reload()} /> : !codes.data ? <Skeleton lines={2} label="Loading codes" /> : codes.data.length === 0 ? <p className="muted">No codes yet.</p> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Invitation codes</caption><thead><tr><th>Code</th><th>Branch</th><th>Expires</th><th>State</th><th /></tr></thead>
            <tbody>{codes.data.map((c) => (
              <tr key={c.code}><td className="mono">{c.code}</td><td>{c.branch ?? "n/a"}</td><td>{c.expires_at ? fmtDate(c.expires_at) : "Never"}</td>
                <td><Chip tone={c.state === "active" ? "ok" : c.state === "used" ? "info" : "neutral"}>{titleCase(c.state)}</Chip></td>
                <td>{c.state === "active" && <button className="btn sm danger" onClick={() => void act(async () => { await api.inviteRevoke(s, c.code); await codes.reload(); return "Code revoked."; })}>Revoke</button>}</td></tr>))}</tbody></table></div>
        )}
      </Card>
    </div>
  );
}
function Callout2({ code, copied, onCopy }: { code: string; copied: boolean; onCopy: () => void }) {
  return <div className="callout tone-info" role="status"><div>New code: <code className="big-code">{code}</code> <button type="button" className="btn sm" onClick={onCopy}>{copied ? <Check size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />} {copied ? "Copied" : "Copy"}</button></div></div>;
}

/* ------------------------------------------------------------ cases & overrides */
function Cases({ s, d, offline, reload }: Omit<Props, "section">) {
  const apps = useLoad(() => api.appList(s), [s, d.generated_at]);
  const decisions = useLoad(() => api.opsDecisions(s), [s, d.generated_at]);
  const open = (apps.data ?? []).filter((a) => a.status !== "decided");
  const active = d.officers.filter((o) => o.active);
  const nameOf = (id: string | null) => d.officers.find((o) => o.officer_id === id)?.display_name ?? "Unassigned";
  const [ra, setRa] = useState({ app: "", officer: "", reason: "" });
  const [ov, setOv] = useState({ app: "", agent: "supervisor" as "supervisor" | "investigator" | "case_partner", value: "", reason: "" });
  const [ok, setOk] = useState(""); const [err, setErr] = useState(""); const [busy, setBusy] = useState(false);
  async function act(fn: () => Promise<string>) { setErr(""); setOk(""); setBusy(true); try { setOk(await fn()); reload(); } catch (x) { setErr(errText(x)); } finally { setBusy(false); } }
  return (
    <div className="k-stack">
      <Msg ok={ok} err={err} />
      <div className="grid-2">
        <Card title="Assignment override" sub="Move an open case to another officer. A reason is required and recorded in the audit history.">
          <form onSubmit={(e) => { e.preventDefault(); void act(async () => { await api.opsReassign(s, ra.app, ra.officer, ra.reason.trim()); setRa({ app: "", officer: "", reason: "" }); return "Case reassigned. The reason is in the audit history."; }); }}>
            <label htmlFor="ra-app">Case</label>
            <select id="ra-app" className="field" value={ra.app} onChange={(e) => setRa({ ...ra, app: e.target.value })} required><option value="">Choose a case</option>{open.map((a) => <option key={a.id} value={a.id}>{a.id} · {nameOf(a.assigned_officer_id)}</option>)}</select>
            <label htmlFor="ra-off">New officer</label>
            <select id="ra-off" className="field" value={ra.officer} onChange={(e) => setRa({ ...ra, officer: e.target.value })} required><option value="">Choose an officer</option>{active.map((o) => <option key={o.officer_id} value={o.officer_id}>{o.display_name} ({o.open_cases}/{o.max_open_cases} open)</option>)}</select>
            <label htmlFor="ra-reason">Reason (required, at least {MIN} characters)</label>
            <textarea id="ra-reason" className="field" rows={2} value={ra.reason} onChange={(e) => setRa({ ...ra, reason: e.target.value })} />
            <button className="btn primary" disabled={offline || busy || !ra.app || !ra.officer || ra.reason.trim().length < MIN}>Reassign case</button>
          </form>
        </Card>
        <Card title="Recommendation override" sub="Record a manager's different recommendation. The agent's own record is never changed.">
          <form onSubmit={(e) => { e.preventDefault(); void act(async () => { await api.opsRecOverride(s, ov.app, ov.agent, ov.value.trim(), ov.reason.trim()); setOv({ ...ov, value: "", reason: "" }); return "Override recorded next to the agent's recommendation."; }); }}>
            <label htmlFor="ro-app">Case</label>
            <select id="ro-app" className="field" value={ov.app} onChange={(e) => setOv({ ...ov, app: e.target.value })} required><option value="">Choose a case</option>{(apps.data ?? []).map((a) => <option key={a.id} value={a.id}>{a.id} · {titleCase(a.status)}</option>)}</select>
            <label htmlFor="ro-agent">Agent</label>
            <select id="ro-agent" className="field" value={ov.agent} onChange={(e) => setOv({ ...ov, agent: e.target.value as typeof ov.agent })}><option value="supervisor">Supervisor</option><option value="investigator">Investigator</option><option value="case_partner">Case partner</option></select>
            <label htmlFor="ro-val">Your recommendation</label>
            <input id="ro-val" className="field" value={ov.value} maxLength={200} onChange={(e) => setOv({ ...ov, value: e.target.value })} />
            <label htmlFor="ro-reason">Reason (required, at least {MIN} characters)</label>
            <textarea id="ro-reason" className="field" rows={2} value={ov.reason} onChange={(e) => setOv({ ...ov, reason: e.target.value })} />
            <button className="btn primary" disabled={offline || busy || !ov.app || !ov.value.trim() || ov.reason.trim().length < MIN}>Record override</button>
          </form>
        </Card>
      </div>
      <Card title="Decision review" sub="Decisions recorded by officers. Identifiers only.">
        {!!decisions.data?.decisions.length && <div style={{ marginBottom: 16 }}><SplitBar label="Decisions by outcome" parts={Object.entries(decisions.data.decisions.reduce<Record<string, number>>((n, x) => ({ ...n, [x.decision]: (n[x.decision] ?? 0) + 1 }), {})).map(([k, v]) => ({ name: DECISION[k] ?? k, value: v, tone: k === "APPROVE" ? "ok" : k === "REQUEST_RESCAN" ? "warn" : "danger" }))} /></div>}
        {decisions.error ? <ErrorState message={decisions.error} onRetry={() => void decisions.reload()} /> : !decisions.data ? <Skeleton lines={3} label="Loading decisions" /> : decisions.data.decisions.length === 0 ? <EmptyState title="No decisions yet" /> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Decisions</caption><thead><tr><th>Application</th><th>Decision</th><th>Decided by</th><th>Assigned officer</th><th>Reason</th><th>When</th></tr></thead>
            <tbody>{decisions.data.decisions.map((x) => (
              <tr key={`${x.application_id}-${x.seq}`}><td className="mono">{x.application_id}</td><td><Chip tone={x.decision === "APPROVE" ? "ok" : "warn"}>{DECISION[x.decision] ?? x.decision}</Chip></td>
                <td>{x.decided_by}{!x.decided_by_assigned_officer && <> <Chip tone="warn">Not the assigned officer</Chip></>}</td><td>{x.assigned_officer ?? "n/a"}</td><td>{x.reason}</td><td>{fmtDate(x.recorded_at)}</td></tr>))}</tbody></table></div>
        )}
      </Card>
      <Card title="Assignment policy"><dl className="kv">{Object.entries(d.assignment_policy).map(([k, v]) => <Fragment key={k}><dt>{titleCase(k)}</dt><dd>{pol(v)}</dd></Fragment>)}</dl>
        <p className="fine">Assignment recorded by: <ModeBadge mode={Object.entries(d.assignments.auto_by_mode).sort((a, b) => b[1] - a[1])[0]?.[0] ?? null} /></p></Card>
    </div>
  );
}

/* ----------------------------------------------------------------- governance */
function Governance({ s, offline, reload }: { s: Session; d: OpsOverview; offline: boolean; reload: () => void }) {
  const mig = useLoad(() => api.opsMigrations(s), [s]);
  const audit = useLoad(() => api.opsAudit(s, 40), [s]);
  const sys = useLoad(() => api.system(s), [s]);
  const [reasons, setReasons] = useState<Record<string, string>>({});
  const [ok, setOk] = useState(""); const [err, setErr] = useState("");
  async function act(fn: () => Promise<string>) { setErr(""); setOk(""); try { setOk(await fn()); await mig.reload(); await audit.reload(); reload(); } catch (x) { setErr(errText(x)); } }
  const pending = (mig.data?.migrations ?? []).filter((m) => m.status === "pending");
  const decided = (mig.data?.migrations ?? []).filter((m) => m.status !== "pending");
  const row = (m: RoleMigration) => (
    <tr key={m.id}>
      <td>{m.user_name}</td><td>{titleCase(m.legacy_role)}</td><td>{m.proposed_role === "officer" ? "KYC Officer" : titleCase(m.proposed_role)}</td>
      <td>{m.status === "pending"
        ? <div className="row-gap"><label className="sr-only" htmlFor={`mr-${m.id}`}>Reason for {m.user_name}</label>
          <input id={`mr-${m.id}`} className="field sm" placeholder={`Reason (min ${MIN} characters)`} value={reasons[m.id] ?? ""} onChange={(e) => setReasons({ ...reasons, [m.id]: e.target.value })} />
          <button className="btn sm primary" disabled={offline || (reasons[m.id] ?? "").trim().length < MIN} onClick={() => void act(async () => { await api.opsMigrationDecide(s, m.id, true, reasons[m.id].trim()); return `Migration approved for ${m.user_name}.`; })}>Approve</button>
          <button className="btn sm danger" disabled={offline || (reasons[m.id] ?? "").trim().length < MIN} onClick={() => void act(async () => { await api.opsMigrationDecide(s, m.id, false, reasons[m.id].trim()); return `Migration rejected for ${m.user_name}.`; })}>Reject</button></div>
        : <Chip tone={m.status === "approved" ? "ok" : "neutral"}>{titleCase(m.status)}</Chip>}</td>
    </tr>
  );
  return (
    <div className="k-stack">
      <Msg ok={ok} err={err} />
      <Card title="Role migrations" sub="One officer role replaces the older access levels. Nobody is elevated without your approval and a reason."
        actions={<button className="btn sm" disabled={offline} onClick={() => void act(async () => { const r = await api.opsMigrationPlan(s); return `${r.created.length} new migration(s) planned.`; })}>Plan migrations</button>}>
        {mig.error ? <ErrorState message={mig.error} onRetry={() => void mig.reload()} /> : !mig.data ? <Skeleton lines={3} label="Loading migrations" /> : mig.data.migrations.length === 0 ? <EmptyState title="Nothing to migrate">Plan migrations to check for officers on older access levels.</EmptyState> : (
          <div className="tscroll"><table className="tbl"><caption className="sr-only">Role migrations</caption><thead><tr><th>Person</th><th>Legacy access</th><th>Proposed</th><th>Decision</th></tr></thead>
            <tbody>{[...pending, ...decided].map(row)}</tbody></table></div>
        )}
      </Card>
      <div className="grid-2">
        <Card title="System" sub="Platform-wide switches">
          {sys.error ? <ErrorState message={sys.error} onRetry={() => void sys.reload()} /> : !sys.data ? <Skeleton lines={2} label="Loading system" /> : (
            <>
              <div className="seg2" role="group" aria-label="AI mode">
                <button aria-pressed={sys.data.ai_mode === "sample"} disabled={offline} onClick={() => void act(async () => { await api.systemSet(s, { ai_mode: "sample" }); await sys.reload(); return "AI mode set to sample."; })}>Sample</button>
                <button aria-pressed={sys.data.ai_mode === "live"} disabled={offline || !sys.data.live_available} onClick={() => void act(async () => { await api.systemSet(s, { ai_mode: "live" }); await sys.reload(); return "AI mode set to live."; })}>Live</button>
              </div>
              <p className="muted">{sys.data.ai_mode === "live" ? "Live: the agents may use the connected AI service." : "Sample: built-in sample logic only. No AI model is asked."}{!sys.data.live_available ? " Live is unavailable until an AI service is connected." : ""}</p>
              <label className="switch"><input type="checkbox" role="switch" checked={!sys.data.chat_enabled} disabled={offline} onChange={(e) => void act(async () => { await api.systemSet(s, { chat_enabled: !e.target.checked }); await sys.reload(); return e.target.checked ? "AI chat paused." : "AI chat resumed."; })} /> {sys.data.chat_enabled ? "AI chat is on" : "AI chat is paused"}</label>
            </>
          )}
        </Card>
        <Card title="Audit history" actions={audit.data && <Chip tone={audit.data.chain.ok ? "ok" : "danger"}>{audit.data.chain.ok ? "History unbroken" : "History broken"}</Chip>}>
          {audit.error ? <ErrorState message={audit.error} onRetry={() => void audit.reload()} /> : !audit.data ? <Skeleton lines={3} label="Loading audit" /> : audit.data.entries.length === 0 ? <p className="muted">No entries yet.</p> : (
            <ul className="plain-list scroll-y" aria-label="Audit entries">{audit.data.entries.map((e) => <li key={e.id}><b>{titleCase(e.action.replace(/\./g, " "))}</b> · {e.actor_role ?? "system"}{e.target ? ` · ${e.target}` : ""}<br /><small className="muted">{fmtDate(e.at)}</small></li>)}</ul>
          )}
        </Card>
      </div>
    </div>
  );
}
