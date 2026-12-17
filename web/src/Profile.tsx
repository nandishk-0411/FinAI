import { useEffect, useState } from "react";
import { CheckCircle2, ShieldAlert } from "lucide-react";
import { api, ApiError, type Enrolment, type Session, type User } from "./api";
import { fmtDate } from "./ui";
import { roleLabel } from "./Layout";

const msg = (x: unknown) => (x instanceof ApiError ? x.message : "Service offline or request failed.");

export default function Profile({ s, section, onUser }: { s: Session; section: "profile" | "security"; onUser: (u: User) => void }) {
  const [u, setU] = useState<User>(s.user);
  useEffect(() => { api.profile(s).then((x) => { setU(x); onUser(x); }).catch(() => undefined); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [section]);
  const upd = (x: User) => { setU(x); onUser(x); };
  return section === "profile" ? <Details s={s} u={u} onUser={upd} /> : <Security s={s} u={u} onUser={upd} />;
}

function Details({ s, u, onUser }: { s: Session; u: User; onUser: (u: User) => void }) {
  const [f, setF] = useState({ full_name: u.full_name, organization: u.organization, phone: u.phone ?? "" });
  const [note, setNote] = useState(""); const [err, setErr] = useState("");
  async function save(e: React.FormEvent) {
    e.preventDefault(); setNote(""); setErr("");
    try { onUser({ ...u, ...(await api.updateProfile(s, f)) }); setNote("Profile saved."); } catch (x) { setErr(msg(x)); }
  }
  return (
    <div className="grid2">
      <section className="card">
        <h2>Account</h2>
        <dl className="kv">
          <dt>Full name</dt><dd>{u.full_name}</dd>
          <dt>Email</dt><dd>{u.email}</dd>
          <dt>Role</dt><dd><span className="stat s-NEUTRAL">{roleLabel(u.role)}</span></dd>
          <dt>Organization / Branch</dt><dd>{u.organization}</dd>
          <dt>Member since</dt><dd>{fmtDate(u.member_since)}</dd>
          <dt>Verification</dt><dd>{u.email_verified ? <span className="ok-t"><CheckCircle2 size={15} aria-hidden="true" /> Email verified</span> : "Email not verified"}</dd>
          <dt>Authenticator 2FA</dt><dd>{u.totp_enabled ? <span className="ok-t"><CheckCircle2 size={15} aria-hidden="true" /> Enabled</span> : "Off"}</dd>
        </dl>
      </section>
      <section className="card">
        <h2>Account activity</h2>
        <p className="kpi-big num">{u.packets_uploaded ?? 0}</p>
        <p className="t2">{u.role === "client" ? "Packets you have uploaded" : "Packets uploaded by this account (officers review client packets)"}</p>
      </section>
      <form className="card span2" onSubmit={save}>
        <h2>Edit profile</h2>
        <div className="formgrid">
          <div><label htmlFor="pn">Full name</label><input id="pn" className="field" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required /></div>
          <div><label htmlFor="po">Organization / Branch</label><input id="po" className="field" value={f.organization} onChange={(e) => setF({ ...f, organization: e.target.value })} required /></div>
          <div><label htmlFor="pp">Phone (optional)</label><input id="pp" className="field" type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} /></div>
        </div>
        <div className="err" role="alert">{err}</div>
        <button className="btn primary">Save changes</button> <span className="t2" role="status">{note}</span>
      </form>
    </div>
  );
}

function Security({ s, u, onUser }: { s: Session; u: User; onUser: (u: User) => void }) {
  const [pw, setPw] = useState({ cur: "", next: "" }); const [pn, setPn] = useState(""); const [pe, setPe] = useState("");
  const [en, setEn] = useState<Enrolment | null>(null); const [code, setCode] = useState(""); const [dpw, setDpw] = useState("");
  const [te, setTe] = useState(""); const [tn, setTn] = useState("");

  async function change(e: React.FormEvent) {
    e.preventDefault(); setPn(""); setPe("");
    try { await api.changePassword(s, pw.cur, pw.next); setPw({ cur: "", next: "" }); setPn("Password changed."); } catch (x) { setPe(msg(x)); }
  }
  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setTe(""); setTn("");
    try { await fn(); setTn(ok); setCode(""); setDpw(""); setEn(null); onUser({ ...u, ...(await api.profile(s)) }); } catch (x) { setTe(msg(x)); }
  };
  return (
    <div className="grid2">
      <form className="card" onSubmit={change}>
        <h2>Change password</h2>
        <label htmlFor="cp">Current password</label><input id="cp" className="field" type="password" autoComplete="current-password" value={pw.cur} onChange={(e) => setPw({ ...pw, cur: e.target.value })} required />
        <label htmlFor="np">New password</label><input id="np" className="field" type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} required />
        <p className="hint">10+ characters with three of: upper, lower, digit, symbol.</p>
        <div className="err" role="alert">{pe}</div>
        <button className="btn primary" disabled={!pw.cur || !pw.next}>Update password</button> <span className="t2" role="status">{pn}</span>
      </form>
      <section className="card">
        <h2>Authenticator app (2FA)</h2>
        <p className="t2">{u.totp_enabled ? "Enabled: sign-in asks for a 6-digit code after your password." : "Add a second step at sign-in using an authenticator app."}</p>
        {!u.totp_enabled && !en && <button className="btn primary" onClick={() => run(async () => setEn(await api.totpSetup(s)), "")}><ShieldAlert size={15} aria-hidden="true" /> Set up authenticator</button>}
        {en && (
          <form onSubmit={(e) => { e.preventDefault(); run(() => api.totpEnable(s, code.trim()), "Authenticator 2FA enabled."); }}>
            <img className="qr" src={en.qr} alt="QR code to add KYCBOT to your authenticator app" />
            <p className="hint">Can&apos;t scan? Enter this key manually: <code className="num">{en.secret}</code></p>
            <label htmlFor="ec">6-digit code</label>
            <input id="ec" className="field num" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            <button className="btn primary" disabled={code.length !== 6}>Confirm and enable</button>
          </form>
        )}
        {u.totp_enabled && (
          <form onSubmit={(e) => { e.preventDefault(); run(() => api.totpDisable(s, dpw, code.trim()), "Authenticator 2FA disabled."); }}>
            <label htmlFor="dp">Password</label><input id="dp" className="field" type="password" autoComplete="current-password" value={dpw} onChange={(e) => setDpw(e.target.value)} />
            <label htmlFor="dc">Current 6-digit code</label><input id="dc" className="field num" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} />
            <button className="btn" disabled={!dpw || code.length !== 6}>Disable 2FA</button>
          </form>
        )}
        <div className="err" role="alert">{te}</div><p className="t2" role="status">{tn}</p>
      </section>
    </div>
  );
}
