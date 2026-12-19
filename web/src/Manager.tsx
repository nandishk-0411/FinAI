import { useCallback, useEffect, useState } from "react";
import { api, ApiError, OfflineError, type App, type AuditRow, type Invite, type Session, type User } from "./api";
import { fmtDate } from "./ui";

const err = (x: unknown) => x instanceof OfflineError ? "Service offline." : x instanceof ApiError ? x.message : "Request failed.";
const LEVELS = ["credit_officer", "junior_reviewer", "auditor"];
const TABS = [["codes", "Invite codes"], ["staff", "Staff"], ["routing", "Routing"], ["system", "System"], ["audit", "Audit log"]] as const;

export default function Manager({ s }: { s: Session }) {
  const [tab, setTab] = useState<(typeof TABS)[number][0]>("codes");
  const [e, setE] = useState("");
  const [codes, setCodes] = useState<Invite[]>([]);
  const [staff, setStaff] = useState<User[]>([]);
  const [apps, setApps] = useState<App[]>([]);
  const [sys, setSys] = useState<Awaited<ReturnType<typeof api.system>> | null>(null);
  const [audit, setAudit] = useState<{ entries: AuditRow[]; chain: { ok: boolean; entries: number; first_bad_id: number | null } } | null>(null);
  const [f, setF] = useState({ branch: "", level: "credit_officer", days: 7 });
  const [newCode, setNewCode] = useState("");
  const [route, setRoute] = useState({ app: "", branch: "", officer: "" });

  const load = useCallback(async () => {
    try {
      const [c, st, a, sy, au] = await Promise.all([api.invites(s), api.staff(s), api.appList(s), api.system(s), api.audit(s)]);
      setCodes(c); setStaff(st); setApps(a); setSys(sy); setAudit(au);
    } catch (x) { setE(err(x)); }
  }, [s]);
  useEffect(() => { load(); }, [load]);
  const act = async (fn: () => Promise<unknown>) => { setE(""); try { await fn(); await load(); } catch (x) { setE(err(x)); } };

  return (
    <div className="stack">
      <div className="tabs wide" role="tablist" aria-label="Manager console">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>)}
      </div>
      <div className="err" role="alert">{e}</div>
      <p className="t2">Managers control access, routing and system switches. They never review or approve applications.</p>

      {tab === "codes" && <section className="card"><h2>Officer invite codes</h2>
        <form className="row wrap" onSubmit={(ev) => { ev.preventDefault(); act(async () => { setNewCode((await api.inviteCreate(s, f.branch, f.level, f.days)).code); }); }}>
          <div><label htmlFor="ib">Branch</label><input id="ib" className="field" value={f.branch} onChange={(ev) => setF({ ...f, branch: ev.target.value })} /></div>
          <div><label htmlFor="il">Staff level</label><select id="il" className="field" value={f.level} onChange={(ev) => setF({ ...f, level: ev.target.value })}>{LEVELS.map((l) => <option key={l}>{l}</option>)}</select></div>
          <div><label htmlFor="id">Valid for (days)</label><input id="id" className="field num" type="number" min={1} max={30} value={f.days} onChange={(ev) => setF({ ...f, days: Number(ev.target.value) })} /></div>
          <button className="btn primary">Create code</button>
        </form>
        {newCode && <p className="okmsg" role="status">New code: <code>{newCode}</code>. Share it once; it works for one sign-up.</p>}
        <div className="tscroll"><table><thead><tr><th>Code</th><th>Branch</th><th>Level</th><th>State</th><th>Expires</th><th /></tr></thead><tbody>
          {codes.map((c) => <tr key={c.code}><td className="num">{c.code}</td><td>{c.branch ?? "any"}</td><td>{c.staff_level}</td><td><span className="stat s-NEUTRAL">{c.state}</span></td><td>{c.expires_at ? fmtDate(c.expires_at) : "none"}</td>
            <td>{c.state === "active" && <button className="btn sm" onClick={() => act(() => api.inviteRevoke(s, c.code))}>Revoke</button>}</td></tr>)}
          {!codes.length && <tr><td colSpan={6} className="t2">No codes yet.</td></tr>}</tbody></table></div></section>}

      {tab === "staff" && <section className="card"><h2>Staff accounts</h2><div className="tscroll"><table>
        <thead><tr><th>Name</th><th>Email</th><th>Branch</th><th>Level</th><th>Status</th><th /></tr></thead><tbody>
          {staff.map((u) => <tr key={u.id}><td>{u.full_name}</td><td>{u.email}</td><td>{u.branch ?? "-"}</td>
            <td><select className="field" aria-label={`Level for ${u.full_name}`} value={u.staff_level ?? ""} onChange={(ev) => act(() => api.staffUpdate(s, u.id, { staff_level: ev.target.value }))}>{LEVELS.map((l) => <option key={l}>{l}</option>)}</select></td>
            <td>{u.is_active ? "Active" : "Suspended"}</td>
            <td><button className="btn sm" onClick={() => act(() => api.staffUpdate(s, u.id, { is_active: !u.is_active }))}>{u.is_active ? "Suspend" : "Reinstate"}</button></td></tr>)}
          {!staff.length && <tr><td colSpan={6} className="t2">No staff yet. Create an invite code.</td></tr>}</tbody></table></div></section>}

      {tab === "routing" && <section className="card"><h2>Assign applications</h2>
        <form className="row wrap" onSubmit={(ev) => { ev.preventDefault(); act(() => api.assign(s, route.app, route.branch || null, route.officer || null)); }}>
          <div><label htmlFor="ra">Application</label><select id="ra" className="field" value={route.app} onChange={(ev) => setRoute({ ...route, app: ev.target.value })} required><option value="">Choose…</option>{apps.map((a) => <option key={a.id} value={a.id}>{a.business_name} ({a.id})</option>)}</select></div>
          <div><label htmlFor="rb">Branch</label><input id="rb" className="field" value={route.branch} onChange={(ev) => setRoute({ ...route, branch: ev.target.value })} /></div>
          <div><label htmlFor="ro">Officer</label><select id="ro" className="field" value={route.officer} onChange={(ev) => setRoute({ ...route, officer: ev.target.value })}><option value="">Any in branch</option>{staff.filter((u) => u.is_active).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select></div>
          <button className="btn primary" disabled={!route.app}>Assign</button></form>
        <div className="tscroll"><table><thead><tr><th>Application</th><th>Status</th><th>Branch</th><th>Officer</th></tr></thead><tbody>
          {apps.map((a) => <tr key={a.id}><td>{a.business_name}</td><td>{a.status}</td><td>{a.assigned_branch ?? "unassigned"}</td><td>{staff.find((u) => u.id === a.assigned_officer_id)?.full_name ?? "-"}</td></tr>)}</tbody></table></div></section>}

      {tab === "system" && sys && <section className="card"><h2>System switches and storage</h2>
        <label className="check"><input type="checkbox" checked={sys.ai_mode} onChange={(ev) => act(() => api.systemSet(s, { ai_mode: ev.target.checked }))} /> AI mode (Investigator and Case Partner run after each check)</label>
        <label className="check"><input type="checkbox" checked={sys.chat_enabled} onChange={(ev) => act(() => api.systemSet(s, { chat_enabled: ev.target.checked }))} /> Chat enabled</label>
        <dl className="kv"><dt>Storage</dt><dd>{sys.usage.storage.backend}{sys.usage.bucket ? ` (private bucket ${sys.usage.bucket})` : " (local vault, offline mode)"}</dd>
          <dt>Documents</dt><dd>{sys.usage.documents}</dd><dt>Size</dt><dd>{(sys.usage.bytes / 1024 / 1024).toFixed(2)} MB</dd></dl></section>}

      {tab === "audit" && audit && <section className="card"><h2>Audit log</h2>
        <p className={audit.chain.ok ? "okmsg" : "err"} role="status">{audit.chain.ok ? `Hash chain verified: ${audit.chain.entries} entries intact.` : `Chain broken at entry ${audit.chain.first_bad_id}.`}</p>
        <div className="tscroll"><table><thead><tr><th>#</th><th>When</th><th>Role</th><th>Action</th><th>Target</th><th>Hash</th></tr></thead><tbody>
          {audit.entries.map((a) => <tr key={a.id}><td className="num">{a.id}</td><td>{fmtDate(a.created_at)}</td><td>{a.actor_role ?? "-"}</td><td>{a.action}</td><td className="num">{a.target_id ?? "-"}</td><td className="num">{a.entry_hash.slice(0, 10)}</td></tr>)}</tbody></table></div></section>}
    </div>
  );
}
