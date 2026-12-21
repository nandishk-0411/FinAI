import { useCallback, useEffect, useState } from "react";
import { BadgeCheck, Check, Copy, Folder, KeyRound, PauseCircle, ShieldAlert, Users } from "lucide-react";
import { api, errText, type App, type AuditRow, type Chain, type Invite, type Session, type SystemInfo, type User } from "./api";
import { ACTION, JOURNEY, LEVEL, fmtDate, fmtSize, pillFor } from "./plain";
import { pretty } from "./text";
import { Hero, Pill, Stat } from "./ui";
import { ManagerPipeline } from "./AiPanels";

const TABS = ["Officer Login Codes", "Staff", "Assign Files", "System & AI", "AI Pipeline", "Oversight Log"] as const;
type Tab = (typeof TABS)[number];

export default function Manager({ s }: { s: Session }) {
  const [tab, setTab] = useState<Tab>("Officer Login Codes");
  const [n, setN] = useState({ files: 0, codes: 0, blocked: 0, decided: 0 });
  useEffect(() => {
    Promise.allSettled([api.appList(s), api.invites(s)]).then(([a, i]) => setN({
      files: a.status === "fulfilled" ? a.value.length : 0,
      blocked: a.status === "fulfilled" ? a.value.filter((x) => x.verdict === "HARD_FAIL").length : 0,
      decided: a.status === "fulfilled" ? a.value.filter((x) => x.status === "decided").length : 0,
      codes: i.status === "fulfilled" ? i.value.filter((x) => x.state === "active").length : 0,
    }));
  }, [s, tab]);
  return (
    <div className="stack">
      <Hero eyebrow="Branch Manager" title="Run the branch with confidence" sub="Issue expiring officer login codes, manage who has access, hand out files and read exactly who did what." kind="mint" />
      <div className="stat-row">
        <Stat Icon={Folder} n={n.files} label="Files in the branch" tone="blue" />
        <Stat Icon={KeyRound} n={n.codes} label="Active login codes" tone="lilac" />
        <Stat Icon={ShieldAlert} n={n.blocked} label="Blocked, fix needed" tone="rose" />
        <Stat Icon={BadgeCheck} n={n.decided} label="Decisions signed off" tone="mint" />
      </div>
      <div className="tabs" role="tablist" aria-label="Manager console">{TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>{t}</button>)}</div>
      {tab === "Officer Login Codes" && <Codes s={s} />}
      {tab === "Staff" && <Staff s={s} />}
      {tab === "Assign Files" && <Assign s={s} />}
      {tab === "System & AI" && <System s={s} />}
      {tab === "AI Pipeline" && <ManagerPipeline s={s} />}
      {tab === "Oversight Log" && <Oversight s={s} />}
    </div>
  );
}

function Codes({ s }: { s: Session }) {
  const [list, setList] = useState<Invite[]>([]);
  const [branch, setBranch] = useState("");
  const [level, setLevel] = useState("junior_reviewer");
  const [days, setDays] = useState(7);
  const [err, setErr] = useState("");
  const [fresh, setFresh] = useState<Invite | null>(null);
  const [copied, setCopied] = useState("");
  const load = useCallback(() => api.invites(s).then(setList).catch((x) => setErr(errText(x))), [s]);
  useEffect(() => { load(); }, [load]);
  async function make(e: React.FormEvent) {
    e.preventDefault(); setErr("");
    try { setFresh(await api.inviteCreate(s, branch.trim(), level, days)); await load(); } catch (x) { setErr(errText(x)); }
  }
  const copy = async (c: string) => { await navigator.clipboard.writeText(c); setCopied(c); setTimeout(() => setCopied(""), 1800); };
  async function revoke(c: string) { setErr(""); try { await api.inviteRevoke(s, c); await load(); } catch (x) { setErr(errText(x)); } }
  return (
    <>
      <form className="card" onSubmit={make}>
        <h2><KeyRound size={18} aria-hidden="true" /> Create an Officer Login Code</h2>
        <p className="t2">Give the code to a new officer. It works once, for the branch and access level you choose, and expires.</p>
        <div className="row wrap">
          <div className="grow"><label htmlFor="cb">Branch</label><input id="cb" className="field" value={branch} onChange={(e) => setBranch(e.target.value)} required /></div>
          <div><label htmlFor="cl">Access level</label><select id="cl" className="field" value={level} onChange={(e) => setLevel(e.target.value)}>{Object.entries(LEVEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></div>
          <div><label htmlFor="cd">Expires in</label><select id="cd" className="field" value={days} onChange={(e) => setDays(+e.target.value)}>{[1, 3, 7, 14, 30].map((n) => <option key={n} value={n}>{n} day{n > 1 ? "s" : ""}</option>)}</select></div>
          <button className="btn primary" disabled={!branch.trim()}>Generate code</button>
        </div>
        <div className="err" role="alert">{err}</div>
        {fresh && <div className="note" role="status">New code: <code style={{ fontSize: 16 }}>{fresh.code}</code> <button type="button" className="btn sm" onClick={() => copy(fresh.code)}>{copied === fresh.code ? <Check size={14} /> : <Copy size={14} />} Copy</button></div>}
      </form>
      <section className="card"><h2>Codes</h2>
        {list.length === 0 ? <p className="t2">No codes yet.</p> : (
          <div className="tscroll"><table><thead><tr><th>Code</th><th>Branch</th><th>Access</th><th>Expires</th><th>State</th><th /></tr></thead>
            <tbody>{list.map((c) => (
              <tr key={c.code}><td className="num">{c.code}</td><td>{c.branch ?? "—"}</td><td>{LEVEL[c.staff_level] ?? c.staff_level}</td><td>{c.expires_at ? fmtDate(c.expires_at) : "Never"}</td>
                <td><span className={`pill ${c.state === "active" ? "ok" : c.state === "used" ? "info" : "idle"}`}>{pretty(c.state)}</span></td>
                <td><div className="row"><button className="btn sm" onClick={() => copy(c.code)}>{copied === c.code ? "Copied" : "Copy"}</button>{c.state === "active" && <button className="btn sm danger" onClick={() => revoke(c.code)}>Revoke</button>}</div></td></tr>))}</tbody></table></div>)}
      </section>
    </>
  );
}

function Staff({ s }: { s: Session }) {
  const [list, setList] = useState<User[] | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.staff(s).then(setList).catch((x) => setErr(errText(x))), [s]);
  useEffect(() => { load(); }, [load]);
  async function upd(id: string, b: { staff_level?: string; is_active?: boolean }) { setErr(""); try { await api.staffUpdate(s, id, b); await load(); } catch (x) { setErr(errText(x)); } }
  return (
    <section className="card"><h2><Users size={18} aria-hidden="true" /> Staff</h2>
      <div className="err" role="alert">{err}</div>
      {list === null ? <p className="t2">Loading…</p> : list.length === 0 ? <p className="t2">No officers have joined yet. Create a login code first.</p> : (
        <div className="tscroll"><table><thead><tr><th>Name</th><th>Branch</th><th>Access level</th><th>Status</th><th /></tr></thead>
          <tbody>{list.map((u) => (
            <tr key={u.id}><td><b>{u.full_name}</b><br /><small className="t3">{u.email}</small></td><td>{u.branch ?? u.organization}</td>
              <td><select className="field" style={{ minHeight: 36, padding: "4px 8px" }} aria-label={`Access level for ${u.full_name}`} value={u.staff_level ?? "junior_reviewer"} onChange={(e) => upd(u.id, { staff_level: e.target.value })}>{Object.entries(LEVEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></td>
              <td>{u.is_active === false ? <span className="pill blocked">Suspended</span> : <span className="pill ok">Active</span>}</td>
              <td>{u.is_active === false ? <button className="btn sm" onClick={() => upd(u.id, { is_active: true })}>Reactivate</button> : <button className="btn sm danger" onClick={() => upd(u.id, { is_active: false })}>Suspend</button>}</td></tr>))}</tbody></table></div>)}
    </section>
  );
}

function Assign({ s }: { s: Session }) {
  const [apps, setApps] = useState<App[] | null>(null);
  const [staff, setStaff] = useState<User[]>([]);
  const [err, setErr] = useState("");
  const [ok, setOk] = useState("");
  const load = useCallback(() => { api.appList(s).then(setApps).catch((x) => setErr(errText(x))); api.staff(s).then(setStaff).catch(() => undefined); }, [s]);
  useEffect(() => { load(); }, [load]);
  const branches = [...new Set(staff.map((u) => u.branch ?? u.organization).filter(Boolean))] as string[];
  async function set(a: App, branch: string | null, officer: string | null) {
    setErr(""); setOk("");
    try { await api.assign(s, a.id, branch, officer); setOk(`${a.business_name} updated.`); await load(); } catch (x) { setErr(errText(x)); }
  }
  return (
    <section className="card"><h2>Assign files to a branch or officer</h2>
      <div className="err" role="alert">{err}</div><div className="okmsg" role="status">{ok}</div>
      {apps === null ? <p className="t2">Loading…</p> : apps.length === 0 ? <p className="t2">No files yet.</p> : (
        <div className="tscroll"><table><thead><tr><th>Business</th><th>Journey</th><th>Status</th><th>Branch</th><th>Officer</th></tr></thead>
          <tbody>{apps.map((a) => (
            <tr key={a.id}><td><b>{a.business_name}</b><br /><small className="num t3">{a.id}</small></td><td>{JOURNEY[a.journey_type]}</td><td><Pill p={pillFor(a.verdict, a.unreadable)} /></td>
              <td><select className="field" style={{ minHeight: 36, padding: "4px 8px" }} aria-label={`Branch for ${a.business_name}`} value={a.assigned_branch ?? ""} onChange={(e) => set(a, e.target.value || null, a.assigned_officer_id)}><option value="">Not assigned</option>{branches.map((b) => <option key={b}>{b}</option>)}</select></td>
              <td><select className="field" style={{ minHeight: 36, padding: "4px 8px" }} aria-label={`Officer for ${a.business_name}`} value={a.assigned_officer_id ?? ""} onChange={(e) => set(a, a.assigned_branch, e.target.value || null)}><option value="">Any officer</option>{staff.filter((u) => u.is_active !== false).map((u) => <option key={u.id} value={u.id}>{u.full_name}</option>)}</select></td></tr>))}</tbody></table></div>)}
    </section>
  );
}

function System({ s }: { s: Session }) {
  const [sys, setSys] = useState<SystemInfo | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.system(s).then(setSys).catch((x) => setErr(errText(x))), [s]);
  useEffect(() => { load(); }, [load]);
  async function set(b: { ai_mode?: "sample" | "live"; chat_enabled?: boolean }) { setErr(""); try { await api.systemSet(s, b); await load(); } catch (x) { setErr(errText(x)); } }
  if (!sys) return <p className="t2" role="status">{err || "Loading…"}</p>;
  return (
    <div className="grid2">
      <section className="card"><h2>Storage</h2>
        <div className="stats"><div className="stat"><b>{sys.usage.documents}</b>Documents saved</div><div className="stat"><b>{fmtSize(sys.usage.bytes)}</b>Space used</div></div>
        <p className="hint">{sys.usage.storage.backend === "supabase" ? "Private cloud vault" : "Private local vault (offline mode)"}{sys.usage.bucket ? ` · ${sys.usage.bucket}` : ""}</p>
      </section>
      <section className="card"><h2>AI mode</h2>
        <div className="seg" role="group" aria-label="AI mode">
          <button aria-pressed={sys.ai_mode === "sample"} onClick={() => set({ ai_mode: "sample" })}>Sample</button>
          <button aria-pressed={sys.ai_mode === "live"} disabled={!sys.live_available} onClick={() => set({ ai_mode: "live" })}>Live</button>
        </div>
        <p className="t2">{sys.ai_mode === "live" ? "Live: the helpers use the connected AI service." : "Sample: the helpers use built-in sample answers. Nothing leaves this server."}</p>
        {!sys.live_available && <p className="hint">Live is unavailable until an AI service is connected on the server.</p>}
        <div className="err" role="alert">{err}</div>
      </section>
      <section className="card"><h2><PauseCircle size={18} aria-hidden="true" /> Pause AI Chat</h2>
        <label className="switch" style={{ margin: 0 }}><input type="checkbox" role="switch" checked={!sys.chat_enabled} onChange={(e) => set({ chat_enabled: !e.target.checked })} /> {sys.chat_enabled ? "Chat is on" : "Chat is paused"}</label>
        <p className="t2">When paused, owners and officers cannot start new AI chats. Everything else keeps working.</p></section>
    </div>
  );
}

function Oversight({ s }: { s: Session }) {
  const [d, setD] = useState<{ entries: AuditRow[]; chain: Chain } | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => { api.audit(s).then(setD).catch((x) => setErr(errText(x))); }, [s]);
  if (!d) return <p className="t2" role="status">{err || "Loading…"}</p>;
  return (
    <section className="card"><div className="row center wrap"><h2 style={{ margin: 0, flex: 1 }}>Oversight Log</h2>
      {d.chain.ok ? <span className="pill ok">History unbroken · {d.chain.entries} entries</span> : <span className="pill blocked">History broken at entry {d.chain.first_bad_id}</span>}</div>
      <p className="t2">Read only. Every action is chained to the one before it, so changes cannot be hidden.</p>
      <div className="tscroll"><table><thead><tr><th>When</th><th>Who</th><th>What happened</th><th>File</th></tr></thead>
        <tbody>{d.entries.map((e) => <tr key={e.id}><td>{fmtDate(e.created_at)}</td><td>{e.actor_role ?? "system"}</td><td>{ACTION[e.action] ?? pretty(e.action.replace(".", " "))}</td><td className="num">{e.target_id ?? "—"}</td></tr>)}</tbody></table></div>
    </section>
  );
}
