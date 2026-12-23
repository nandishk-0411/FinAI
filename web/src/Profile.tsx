import { useEffect, useState } from "react";
import { CheckCircle2, LogOut, ShieldAlert } from "lucide-react";
import { api, errText, type Enrolment, type Session, type User } from "./api";
import { ROLE, fmtDate } from "./plain";
import { PageHead } from "./ds";

export default function Profile({ s, section, onUser, onSignOut }: { s: Session; section: "profile" | "security"; onUser: (u: User) => void; onSignOut: () => void }) {
  const [u, setU] = useState<User>(s.user);
  const [googleOnly, setGoogleOnly] = useState<boolean | null>(null);
  useEffect(() => { api.config().then((c) => setGoogleOnly(!!c.google_only)).catch(() => setGoogleOnly(null)); }, []);
  useEffect(() => { api.profile(s).then((x) => { setU(x); onUser(x); }).catch(() => undefined); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [section]);
  const upd = (x: User) => { setU(x); onUser(x); };
  const body = section === "profile" ? <Details s={s} u={u} onUser={upd} onSignOut={onSignOut} /> : googleOnly === null ? <p role="status">Loading security settings…</p> : googleOnly ? <section className="card" style={{ maxWidth: 620 }}><h2>Google account security</h2><p>KYCBOT uses Google sign-in. Manage password and two-step verification in your Google account.</p><a href="https://myaccount.google.com/security" target="_blank" rel="noopener noreferrer">Manage Google security</a></section> : <Security s={s} u={u} onUser={upd} />;
  return <div className="k-stack"><PageHead title={section === "profile" ? "Your profile" : "Security"} sub={section === "profile" ? "Your account details and how KYCBOT addresses you." : "How you sign in, and how to make it harder for someone else to."} />{body}</div>;
}

function Details({ s, u, onUser, onSignOut }: { s: Session; u: User; onUser: (u: User) => void; onSignOut: () => void }) {
  const [f, setF] = useState({ full_name: u.full_name, organization: u.organization, phone: u.phone ?? "" });
  const [note, setNote] = useState(""); const [err, setErr] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault(); setNote(""); setErr("");
    try { onUser({ ...u, ...(await api.updateProfile(s, f)) }); setNote("Saved."); } catch (x) { setErr(errText(x)); }
  }
  return (
    <div className="acct">
      <section>
        <span className="avatar" aria-hidden="true">{u.full_name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("")}</span>
        <h2>{u.full_name}</h2>
        <dl className="kv">
          <dt>Email</dt><dd>{u.email}</dd>
          <dt>Role</dt><dd>{ROLE[u.role]}</dd>
          {u.branch && <><dt>Branch</dt><dd>{u.branch}</dd></>}
          <dt>Member since</dt><dd>{fmtDate(u.member_since)}</dd>
          {u.role === "owner" && <><dt>Saved files</dt><dd>{u.files_saved ?? 0}</dd></>}
                  </dl>
        <button className="btn danger" onClick={onSignOut}><LogOut size={15} aria-hidden="true" /> Sign Out</button>
      </section>
      <form className="card" onSubmit={save}>
        <h2>Edit details</h2>
        <label htmlFor="pn">Full name</label><input id="pn" className="field" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required />
        <label htmlFor="po">{u.role === "owner" ? "Business name" : "Branch / organization"}</label><input id="po" className="field" value={f.organization} onChange={(e) => setF({ ...f, organization: e.target.value })} required />
        <label htmlFor="pp">Phone</label><input id="pp" className="field" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
        <div className="err" role="alert">{err}</div><div className="okmsg" role="status">{note}</div>
        <button className="btn primary">Save changes</button>
      </form>
    </div>
  );
}

function Security({ s, u, onUser }: { s: Session; u: User; onUser: (u: User) => void }) {
  const [cur, setCur] = useState(""); const [nw, setNw] = useState(""); const [pn, setPn] = useState({ ok: "", err: "" });
  const [enrol, setEnrol] = useState<Enrolment | null>(null);
  const [code, setCode] = useState(""); const [pwd, setPwd] = useState(""); const [tn, setTn] = useState({ ok: "", err: "" });
  async function change(e: React.FormEvent) {
    e.preventDefault(); setPn({ ok: "", err: "" });
    try { await api.changePassword(s, cur, nw); setCur(""); setNw(""); setPn({ ok: "Password changed.", err: "" }); } catch (x) { setPn({ ok: "", err: errText(x) }); }
  }
  async function start() { setTn({ ok: "", err: "" }); try { setEnrol(await api.totpSetup(s)); } catch (x) { setTn({ ok: "", err: errText(x) }); } }
  async function toggle(enable: boolean) {
    setTn({ ok: "", err: "" });
    try { await api.totpToggle(s, enable, code.trim(), pwd); onUser({ ...u, totp_enabled: enable }); setEnrol(null); setCode(""); setPwd(""); setTn({ ok: enable ? "Authenticator app is now on." : "Authenticator app is now off.", err: "" }); }
    catch (x) { setTn({ ok: "", err: errText(x) }); }
  }
  return (
    <div className="acct">
      <form className="card" onSubmit={change} style={{ order: 2 }}>
        <h2>Change password</h2>
        <label htmlFor="cp">Current password</label><input id="cp" className="field" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required />
        <label htmlFor="np">New password</label><input id="np" className="field" type="password" autoComplete="new-password" value={nw} onChange={(e) => setNw(e.target.value)} required />
        <p className="hint">10 or more characters with three of: upper case, lower case, digit, symbol.</p>
        <div className="err" role="alert">{pn.err}</div><div className="okmsg" role="status">{pn.ok}</div>
        <button className="btn primary" disabled={!cur || !nw}>Update password</button>
      </form>
      <section className="card">
        <h2>Authenticator app (two-step sign-in)</h2>
        <p className="t2">{u.totp_enabled ? <><CheckCircle2 size={16} aria-hidden="true" /> On. You will be asked for a code at every sign-in.</> : <><ShieldAlert size={16} aria-hidden="true" /> Off. Turn it on for extra protection.</>}</p>
        {!u.totp_enabled && !enrol && <button className="btn primary" onClick={start}>Set up authenticator</button>}
        {enrol && !u.totp_enabled && (<>
          <p>Scan this with Google Authenticator, Microsoft Authenticator or similar, then type the 6-digit code.</p>
          <img className="qr" src={enrol.qr} alt="QR code for your authenticator app" />
          <p className="hint">Can&apos;t scan? Type this key instead: <code>{enrol.secret}</code></p>
          <label htmlFor="tc">6-digit code</label><input id="tc" className="field num" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
          <button className="btn primary" style={{ marginTop: 10 }} disabled={code.length !== 6} onClick={() => toggle(true)}>Turn on</button>
        </>)}
        {u.totp_enabled && (<>
          <label htmlFor="dp">Password</label><input id="dp" className="field" type="password" autoComplete="current-password" value={pwd} onChange={(e) => setPwd(e.target.value)} />
          <label htmlFor="dc">6-digit code</label><input id="dc" className="field num" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
          <button className="btn danger" style={{ marginTop: 10 }} disabled={code.length !== 6 || !pwd} onClick={() => toggle(false)}>Turn off</button>
        </>)}
        <div className="err" role="alert">{tn.err}</div><div className="okmsg" role="status">{tn.ok}</div>
      </section>
    </div>
  );
}
