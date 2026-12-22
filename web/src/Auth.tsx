import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Eye, EyeOff, FileCheck2, Landmark, Lock } from "lucide-react";
import { api, errText, type AuthConfig, type AuthStep, type Role } from "./api";

const strength = (p: string) => {
  const n = [/[a-z]/, /[A-Z]/, /\d/, /[^\w\s]|_/].filter((r) => r.test(p)).length;
  const ok = p.length >= 10 && n >= 3;
  return { ok, label: !p ? "" : ok ? (p.length >= 14 && n === 4 ? "Strong" : "Good") : "Too weak", pct: !p ? 0 : Math.min(100, p.length * 5 + n * 12) };
};

const SAY: Record<Role, { who: string; h: string; pts: string[] }> = {
  owner: { who: "Business Owner portal", h: "Know what is needed. Know where it stands.", pts: ["Replace only the file that needs another copy.", "See each step when it really happens.", "Officers work from a copy with personal details covered."] },
  officer: { who: "KYC Officer portal", h: "Every finding, beside the line it came from.", pts: ["Exact checks and AI reasoning, kept apart.", "Evidence you can open with one click.", "The decision and its reason are yours."] },
  manager: { who: "Manager portal", h: "See what ran, what failed and who decided.", pts: ["Every figure comes from stored records.", "Balance officer workload and review overrides.", "An audit history that shows if it was changed."] },
};

type Props = { mode: "in" | "up"; role: Role; onIn: (r: Extract<AuthStep, { step: "ok" }>) => void; onBack: () => void; offline: boolean };

export default function Auth({ mode: m0, role: r0, onIn, onBack, offline }: Props) {
  const [mode, setMode] = useState<"in" | "up">(r0 === "manager" ? "in" : m0);
  const [cfg, setCfg] = useState<AuthConfig | null>(null);
  const [challenge, setChallenge] = useState<Extract<AuthStep, { challenge: string }> | null>(null);
  const [f, setF] = useState({ full_name: "", email: "", password: "", organization: "", phone: "", invite_code: "" });
  const [role, setRole] = useState<"owner" | "officer">(r0 === "officer" ? "officer" : "owner");
  const [show, setShow] = useState(false);
  const [code, setCode] = useState("");
  const [err, setErr] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const pw = strength(f.password);
  useEffect(() => { api.config().then(setCfg).catch(() => setErr("Cannot load sign-in settings. Reload to try again.")); }, [offline]);
  const [googleError] = useState(() => new URLSearchParams(window.location.search).get("auth_error") ?? "");
  useEffect(() => { if (googleError) window.history.replaceState(null, "", window.location.pathname + window.location.hash); }, [googleError]);
  async function google() {
    setErr(""); setBusy(true);
    try {
      const result = await api.googleStart({ role: r0, organization: f.organization.trim(), invite_code: f.invite_code.trim() });
      window.location.assign(result.url);
    } catch (x) { setErr(errText(x)); setBusy(false); }
  }

  function next(r: AuthStep) {
    if (r.step === "ok") return onIn(r);
    setChallenge(r); setCode(""); setNote(r.step === "email_otp" ? (r.dev_note ?? "We emailed you a 6-digit code.") : "");
  }
  async function run(fn: () => Promise<AuthStep>) {
    setErr(""); setBusy(true);
    try { next(await fn()); } catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (mode === "in") return run(() => api.login(f.email.trim(), f.password));
    if (!pw.ok) return setErr("Please choose a stronger password: 10 or more characters with three of upper case, lower case, digits, symbols.");
    return run(() => api.register({ full_name: f.full_name, email: f.email.trim(), password: f.password, account_type: role, organization: f.organization, phone: f.phone || undefined, invite_code: role === "officer" ? f.invite_code : undefined }));
  };
  const resend = async () => { if (challenge) { try { await api.resend(challenge.challenge); setNote("A new code is on its way."); } catch (x) { setErr(errText(x)); } } };

  return (
    <div className="auth">
      <section className="auth-brand" aria-label="About KYCBOT">
        <div className="brand" style={{ padding: 0 }}><span className="mark" aria-hidden="true" /><span>KYCBOT<small>{SAY[r0].who}</small></span></div>
        <h1>{SAY[r0].h}</h1>
        <ul>{SAY[r0].pts.map((t, i) => { const Icon = [FileCheck2, Landmark, Lock][i]; return <li key={t}><Icon size={18} aria-hidden="true" />{t}</li>; })}</ul>
        <p className="t3">{cfg?.banner ?? "Demo only: please use made-up documents."}</p>
      </section>
      <section className="auth-form">
        <div className="auth-card">
          <button type="button" className="link" onClick={onBack} style={{ marginBottom: 8 }}><ArrowLeft size={14} aria-hidden="true" /> Back to home</button>
          {!cfg ? <p role="status">{err || "Loading sign-in options…"}</p> : cfg.google_only ? (
            <form onSubmit={(e) => { e.preventDefault(); void google(); }}>
              <h2>Continue with Google</h2>
              <p className="t2">{r0 === "manager" ? "Manager access requires your authorized Google account." : r0 === "officer" ? "KYC officers need a one-time invitation for their first sign-in." : "Sign in or create your business owner account using Google."}</p>
              {r0 === "owner" && <><label htmlFor="google-org">Business name (required for new accounts)</label><input id="google-org" className="field" value={f.organization} onChange={set("organization")} maxLength={120} /></>}
              {r0 === "officer" && <><label htmlFor="google-invite">Invitation code (first sign-in only)</label><input id="google-invite" className="field" value={f.invite_code} onChange={set("invite_code")} autoComplete="off" maxLength={100} /></>}
              {(err || googleError) && <p className="err" role="alert">{err || googleError}</p>}
              <button type="submit" className="btn primary block" disabled={busy || offline}>{busy ? "Opening Google…" : "Continue with Google"} <ArrowRight size={15} aria-hidden="true" /></button>
              <p className="hint">No KYCBOT password needed. Your account role is verified by the server.</p>
            </form>
          ) : challenge ? (
            <form onSubmit={(e) => { e.preventDefault(); run(() => api.verify(challenge.challenge, code.trim())); }}>
              <h2>{challenge.step === "email_otp" ? "Check your email" : "Authenticator code"}</h2>
              <p className="t2">{challenge.step === "email_otp" ? "Enter the 6-digit code we emailed you." : "Open your authenticator app and enter the 6-digit code."}</p>
              {note && <p className="note" role="status">{note}</p>}
              <label htmlFor="otp">6-digit code</label>
              <input id="otp" className="field num" inputMode="numeric" autoComplete="one-time-code" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus />
              <div className="err" role="alert">{err}</div>
              <button className="btn primary block" disabled={code.length !== 6 || busy}>{busy ? "Checking…" : "Verify"} <ArrowRight size={15} aria-hidden="true" /></button>
              <div className="row-links">
                {challenge.step === "email_otp" ? <button type="button" className="link" onClick={resend}>Send a new code</button> : <span />}
                <button type="button" className="link" onClick={() => { setChallenge(null); setErr(""); }}>Back to sign in</button>
              </div>
            </form>
          ) : (
            <form onSubmit={submit} noValidate>
              {r0 === "manager" && <p className="note">Manager sign-in. Manager accounts are created by your bank, not through public sign-up.</p>}
              <div className="tabs" role="tablist" aria-label="Account">
                <button type="button" role="tab" aria-selected={mode === "in"} onClick={() => { setMode("in"); setErr(""); }}>Sign In</button>
                {r0 !== "manager" && <button type="button" role="tab" aria-selected={mode === "up"} onClick={() => { setMode("up"); setErr(""); }}>Create Account</button>}
              </div>
              {mode === "up" && (<>
                <div className="seg" role="group" aria-label="Account type">
                  <button type="button" aria-pressed={role === "owner"} onClick={() => setRole("owner")}>Business Owner</button>
                  <button type="button" aria-pressed={role === "officer"} onClick={() => setRole("officer")}>KYC Officer</button>
                </div>
                <label htmlFor="fn">Full name</label>
                <input id="fn" className="field" autoComplete="name" value={f.full_name} onChange={set("full_name")} required />
              </>)}
              <label htmlFor="em">Email</label>
              <input id="em" className="field" type="email" autoComplete="email" value={f.email} onChange={set("email")} required />
              <label htmlFor="pw">Password</label>
              <div className="pwrow">
                <input id="pw" className="field" type={show ? "text" : "password"} autoComplete={mode === "in" ? "current-password" : "new-password"} value={f.password} onChange={set("password")} required />
                <button type="button" className="itile" style={{ width: 44, height: 44 }} aria-label={show ? "Hide password" : "Show password"} onClick={() => setShow(!show)}>{show ? <EyeOff size={16} /> : <Eye size={16} />}</button>
              </div>
              {mode === "up" && (<>
                <div className="meter" aria-hidden="true"><i style={{ width: `${pw.pct}%` }} className={pw.ok ? "ok" : "bad"} /></div>
                <p className="hint" role="status">{pw.label || "At least 10 characters, with three of: upper case, lower case, digit, symbol."}</p>
                <label htmlFor="org">{role === "officer" ? "Branch" : "Business name"}</label>
                <input id="org" className="field" autoComplete="organization" value={f.organization} onChange={set("organization")} required />
                <label htmlFor="ph">Phone <span className="t3">(optional)</span></label>
                <input id="ph" className="field" type="tel" autoComplete="tel" value={f.phone} onChange={set("phone")} />
                {role === "officer" && (<>
                  <label htmlFor="inv">Officer invite code</label>
                  <input id="inv" className="field num" value={f.invite_code} onChange={set("invite_code")} autoComplete="off" required />
                  <p className="hint">Your branch manager gives you this code. It works once and expires.</p>
                </>)}
              </>)}
              <div className="err" role="alert">{err}</div>
              <button className="btn primary block" disabled={busy || !f.email || !f.password || (mode === "up" && (!f.full_name || !f.organization || (role === "officer" && !f.invite_code)))}>
                {busy ? "One moment…" : mode === "in" ? "Sign In" : "Create Account"} <ArrowRight size={15} aria-hidden="true" />
              </button>
              <p className="demo">Demo environment.{cfg?.email_otp && cfg.otp_dev_note ? ` ${cfg.otp_dev_note}.` : ""}</p>
            </form>
          )}
        </div>
      </section>
    </div>
  );
}
