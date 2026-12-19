import { useEffect, useState } from "react";
import { ArrowRight, Eye, EyeOff, FileCheck2, Landmark, Lock } from "lucide-react";
import { api, ApiError, OfflineError, type AuthConfig, type AuthStep, type Role, type Session } from "./api";

const strength = (p: string) => {
  const n = [/[a-z]/, /[A-Z]/, /\d/, /[^\w\s]|_/].filter((r) => r.test(p)).length;
  const ok = p.length >= 10 && n >= 3;
  return { ok, label: !p ? "" : ok ? (p.length >= 14 && n === 4 ? "Strong" : "Good") : "Too weak", pct: !p ? 0 : Math.min(100, p.length * 5 + n * 12) };
};
const msg = (x: unknown) => x instanceof OfflineError ? "Service offline. Start FastAPI and try again." : x instanceof ApiError ? x.message : "Something went wrong. Try again.";

export default function Auth({ onIn, offline }: { onIn: (s: Session) => void; offline: boolean }) {
  const [mode, setMode] = useState<"in" | "up">("in");
  const [cfg, setCfg] = useState<AuthConfig | null>(null);
  const [challenge, setChallenge] = useState<Extract<AuthStep, { challenge: string }> | null>(null);
  const [f, setF] = useState({ full_name: "", email: "", password: "", organization: "", phone: "", invite_code: "" });
  const [role, setRole] = useState<Role>("owner");
  const [show, setShow] = useState(false);
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const pw = strength(f.password);

  useEffect(() => { api.config().then(setCfg).catch(() => undefined); }, [offline]);

  function next(r: AuthStep) {
    if (r.step === "ok") return onIn({ token: r.token, user: r.user });
    setChallenge(r); setCode(""); setNote(r.step === "email_otp" ? (r.dev_note ?? "A 6-digit code was sent to your email.") : "");
  }
  async function run(fn: () => Promise<AuthStep>) {
    setErr(""); setBusy(true);
    try { next(await fn()); } catch (x) { setErr(msg(x)); } finally { setBusy(false); }
  }
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === "in") return run(() => api.login(f.email.trim(), f.password));
    if (!pw.ok) return setErr("Choose a stronger password: 10+ characters with three of upper, lower, digit, symbol.");
    return run(() => api.register({ full_name: f.full_name, email: f.email.trim(), password: f.password, account_type: role, organization: f.organization, phone: f.phone || undefined, invite_code: role === "officer" ? f.invite_code : undefined }));
  };
  const resend = async () => { if (challenge) { try { await api.resend(challenge.challenge); setNote("A new code was sent."); } catch (x) { setErr(msg(x)); } } };

  return (
    <div className="auth">
      <section className="auth-brand" aria-label="About PannaDesk">
        <div className="brand"><span className="logo">KB</span><span>PannaDesk<small>KYB onboarding checks</small></span></div>
        <h1>Business onboarding you can audit line by line.</h1>
        <ul>
          <li><FileCheck2 size={18} aria-hidden="true" />Every flag cites the source document and line.</li>
          <li><Landmark size={18} aria-hidden="true" />Built for branch officers and MSME applicants.</li>
          <li><Lock size={18} aria-hidden="true" />Personal identifiers are masked before any review.</li>
        </ul>
        <p>{cfg?.banner ?? "DEMO ONLY: upload synthetic documents only."}</p>
      </section>
      <section className="auth-form">
        <div className="auth-card">
          {challenge ? (
            <form onSubmit={(e) => { e.preventDefault(); run(() => api.verify(challenge.challenge, code.trim())); }}>
              <h2>{challenge.step === "email_otp" ? "Verify your email" : "Authenticator code"}</h2>
              <p className="t2">{challenge.step === "email_otp" ? "Enter the 6-digit code we sent to your email." : "Enter the 6-digit code from your authenticator app."}</p>
              {note && <p className="note" role="status">{note}</p>}
              <label htmlFor="otp">6-digit code</label>
              <input id="otp" className="field num" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus />
              <div className="err" role="alert">{err}</div>
              <button className="btn primary block" disabled={code.length !== 6 || busy}>{busy ? "Checking…" : "Verify"} <ArrowRight size={15} aria-hidden="true" /></button>
              <div className="row-links">
                {challenge.step === "email_otp" && <button type="button" className="link" onClick={resend}>Resend code</button>}
                <button type="button" className="link" onClick={() => { setChallenge(null); setErr(""); }}>Back to sign in</button>
              </div>
            </form>
          ) : (
            <form onSubmit={submit} noValidate>
              <div className="tabs" role="tablist" aria-label="Account">
                <button type="button" role="tab" aria-selected={mode === "in"} onClick={() => { setMode("in"); setErr(""); }}>Sign In</button>
                <button type="button" role="tab" aria-selected={mode === "up"} onClick={() => { setMode("up"); setErr(""); }}>Create Account</button>
              </div>
              {mode === "up" && (<>
                <div className="seg" role="group" aria-label="Account type">
                  <button type="button" aria-pressed={role === "owner"} onClick={() => setRole("owner")}>MSME Owner</button>
                  <button type="button" aria-pressed={role === "officer"} onClick={() => setRole("officer")} disabled={cfg ? !cfg.officer_registration : false} title={cfg && !cfg.officer_registration ? "Officer sign-up is invite-only and closed here" : undefined}>Bank Officer</button>
                </div>
                <label htmlFor="fn">Full name</label>
                <input id="fn" className="field" autoComplete="name" value={f.full_name} onChange={set("full_name")} required />
              </>)}
              <label htmlFor="em">Email</label>
              <input id="em" className="field" type="email" autoComplete="email" value={f.email} onChange={set("email")} required />
              <label htmlFor="pw">Password</label>
              <div className="pwrow">
                <input id="pw" className="field" type={show ? "text" : "password"} autoComplete={mode === "in" ? "current-password" : "new-password"} value={f.password} onChange={set("password")} required />
                <button type="button" className="itile" aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>{show ? <EyeOff size={16} /> : <Eye size={16} />}</button>
              </div>
              {mode === "up" && (<>
                <div className="meter" aria-hidden="true"><i style={{ width: `${pw.pct}%` }} className={pw.ok ? "ok" : "bad"} /></div>
                <p className="hint" role="status">{pw.label || "At least 10 characters, with three of: upper, lower, digit, symbol."}</p>
                <label htmlFor="org">Organization / Branch</label>
                <input id="org" className="field" autoComplete="organization" value={f.organization} onChange={set("organization")} required />
                <label htmlFor="ph">Phone <span className="t3">(optional)</span></label>
                <input id="ph" className="field" type="tel" autoComplete="tel" value={f.phone} onChange={set("phone")} />
                {role === "officer" && (<>
                  <label htmlFor="inv">Officer invite code</label>
                  <input id="inv" className="field num" value={f.invite_code} onChange={set("invite_code")} autoComplete="off" />
                  <p className="hint">Ask your branch manager for an invite code.{cfg?.demo_mode ? <> Demo mode also accepts <code>OFFICER-INVITE-DEV</code>.</> : null}</p>
                </>)}
              </>)}
              <div className="err" role="alert">{err}</div>
              <button className="btn primary block" disabled={busy || !f.email || !f.password || (mode === "up" && (!f.full_name || !f.organization))}>
                {busy ? "Please wait…" : mode === "in" ? "Sign In" : "Create Account"} <ArrowRight size={15} aria-hidden="true" />
              </button>
              <p className="demo">Demo environment: synthetic data only.{cfg?.email_otp && cfg.otp_dev_note ? ` ${cfg.otp_dev_note}.` : ""}</p>
            </form>
          )}
        </div>
      </section>
    </div>
  );
}
