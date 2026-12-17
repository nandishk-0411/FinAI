import { useState } from "react";
import { ArrowRight } from "lucide-react";
import { api, ApiError, OfflineError, type Role, type Session } from "./api";
import { GlassOrb } from "./ui";
import Shell from "./Shell";
import { useEntrance } from "./anim";

const DEMO: Record<Role, string> = { client: "CLIENT-DEMO-01", officer: "OFFICER-DEMO-01" };

export default function Login({ onIn, offline }: { onIn: (s: Session) => void; offline: boolean }) {
  const ref = useEntrance("login");
  const [role, setRole] = useState<Role>("client");
  const [id, setId] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  async function go(e: React.FormEvent) {
    e.preventDefault();
    setErr(""); setBusy(true);
    try {
      const r = await api.login(id.trim());
      if (r.role !== role) setErr(`That ID belongs to the ${r.role === "client" ? "MSME Client" : "Bank Officer"} portal. Switch the role above.`);
      else onIn({ role: r.role, label: r.session_label });
    } catch (x) {
      setErr(x instanceof OfflineError ? "Service offline. Start FastAPI and try again." : x instanceof ApiError && x.status === 401 ? "Unknown demo ID. Use one of the demo chips." : "Sign-in failed.");
    } finally { setBusy(false); }
  }

  return (
    <Shell entranceRef={ref} view="Sign in" agents={0} agentLabel="AI Agents Running" offline={offline}
      tabs={[{ id: "gate", label: "Login Gate" }]} tab="gate">
      <div className="hero" style={{ paddingTop: 8 }}>
        <GlassOrb />
        <div className="greet" data-a="fade">Welcome to KYCBOT</div>
        <h1 className="headline" aria-label="Verify with confidence">
          {["Verify", "with", "confidence"].map((w) => <span className="m" key={w}><span data-a="word">{w}</span></span>)}
        </h1>
        <p className="sub" data-a="settle">Sign in with your demo ID to upload documents or review packets. Every flag you see is traceable to its source.</p>
        <form className="hair lcard" data-a="settle" onSubmit={go}>
          <div className="seg" role="group" aria-label="Role" style={{ alignSelf: "stretch", display: "flex" }}>
            {(["client", "officer"] as Role[]).map((r) => (
              <button type="button" key={r} style={{ flex: 1 }} aria-pressed={role === r} onClick={() => { setRole(r); setErr(""); }}>
                {r === "client" ? "MSME Client" : "Bank Officer"}
              </button>
            ))}
          </div>
          <div>
            <label htmlFor="lid">Login ID</label>
            <input id="lid" className="field" value={id} onChange={(e) => setId(e.target.value)} autoComplete="off" spellCheck={false} placeholder={DEMO[role]} aria-describedby="lerr" />
          </div>
          <div className="crow" aria-label="Quick fill demo IDs">
            {Object.values(DEMO).map((d) => (
              <button type="button" key={d} className="chip" onClick={() => { setId(d); setRole(d.startsWith("CLIENT") ? "client" : "officer"); setErr(""); }}>{d}</button>
            ))}
          </div>
          <div id="lerr" className="err" role="alert">{err}</div>
          <button className="btn primary" disabled={!id.trim() || busy}>{busy ? "Checking…" : "Continue"} <ArrowRight size={15} /></button>
          <div className="demo">Demo Environment — Synthetic IDs Only. Encrypted storage &amp; production auth scheduled in Security Hardening pass.</div>
        </form>
      </div>
    </Shell>
  );
}
