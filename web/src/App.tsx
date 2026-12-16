import { useState } from "react";
import { LayoutDashboard, ShieldCheck, Scale, FileText, Wrench, Building2, X, FileSearch } from "lucide-react";
import { packets, Cite } from "./data";
import { Badge } from "./ui";
import { Overview, Inspector, Ledger, Brief, Governance, AuditEntry } from "./Screens";

const nav = [
  { id: "overview", label: "Overview & Packet Queue", icon: LayoutDashboard },
  { id: "inspector", label: "Document Inspector & PII Shield", icon: ShieldCheck },
  { id: "ledger", label: "Compliance Ledger & Forecast", icon: Scale },
  { id: "brief", label: "Case Brief & Sign-Off", icon: FileText },
  { id: "tools", label: "MCP Tools & Governance", icon: Wrench },
] as const;
type Screen = (typeof nav)[number]["id"];

export default function App() {
  const [screen, setScreen] = useState<Screen>("overview");
  const [pid, setPid] = useState("p04");
  const [cite, setCite] = useState<{ title: string; c: Cite } | null>(null);
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const packet = packets.find((p) => p.id === pid)!;
  const open = (p: string, s: Screen = "inspector") => { setPid(p); setScreen(s); };

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 flex h-screen w-72 shrink-0 flex-col bg-navy-900 text-slate-200">
        <div className="flex items-center gap-2 px-5 py-5">
          <div className="grid h-9 w-9 place-items-center rounded-lg bg-emerald-500 font-bold text-navy-900">K</div>
          <div>
            <div className="text-lg font-semibold leading-none text-white">KYCBOT</div>
            <div className="text-[11px] text-slate-400">MSME Onboarding &amp; Credit Pre-Check</div>
          </div>
        </div>
        <div className="mx-4 flex items-center gap-2 rounded-lg bg-navy-800 px-3 py-2 text-xs">
          <Building2 size={14} /> Ahmedabad MSME Hub
        </div>
        <div className="mx-4 mt-4">
          <label className="mb-1 block text-[11px] uppercase tracking-wide text-slate-400">Applicant packet</label>
          <select value={pid} onChange={(e) => setPid(e.target.value)} className="w-full rounded-lg border border-navy-700 bg-navy-800 px-2 py-2 text-xs text-white">
            {packets.map((p) => (
              <option key={p.id} value={p.id}>{`Packet ${p.no} — ${p.name} [${p.status}]`}</option>
            ))}
          </select>
          <div className="mt-2"><Badge s={packet.status} /></div>
        </div>
        <nav className="mt-5 flex-1 space-y-1 px-3">
          {nav.map((n) => (
            <button key={n.id} onClick={() => setScreen(n.id)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm ${screen === n.id ? "bg-navy-700 text-white" : "text-slate-300 hover:bg-navy-800"}`}>
              <n.icon size={16} /> {n.label}
            </button>
          ))}
        </nav>
        <div className="px-5 py-4 text-[11px] text-slate-500">Synthetic data only · Officer decides</div>
      </aside>

      <main className="min-w-0 flex-1 p-8">
        {screen === "overview" && <Overview onOpen={open} />}
        {screen === "inspector" && <Inspector p={packet} onCite={(t, c) => setCite({ title: t, c })} />}
        {screen === "ledger" && <Ledger p={packet} onCite={(t, c) => setCite({ title: t, c })} />}
        {screen === "brief" && <Brief p={packet} audit={audit} onCite={(t, c) => setCite({ title: t, c })}
          onDecide={(e) => setAudit((a) => [e, ...a])} />}
        {screen === "tools" && <Governance />}
      </main>

      {cite && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40" onClick={() => setCite(null)}>
          <aside className="h-full w-[420px] bg-white p-6 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-4 flex items-center justify-between">
              <h2 className="flex items-center gap-2 text-base font-semibold"><FileSearch size={18} /> Source citation</h2>
              <button onClick={() => setCite(null)} aria-label="Close"><X size={18} /></button>
            </div>
            <p className="mb-3 text-sm text-slate-500">{cite.title}</p>
            <dl className="space-y-2 rounded-lg bg-slate-50 p-3 font-mono text-xs">
              <div><dt className="inline text-slate-500">source_file: </dt><dd className="inline">{cite.c.file}</dd></div>
              <div><dt className="inline text-slate-500">page: </dt><dd className="inline">{cite.c.page}</dd></div>
              <div><dt className="inline text-slate-500">{cite.c.ref.startsWith("/") ? "json_pointer" : "line"}: </dt><dd className="inline">{cite.c.ref}</dd></div>
            </dl>
            <h3 className="mb-1 mt-5 text-xs font-semibold uppercase text-slate-500">Cited text (redacted)</h3>
            <pre className="whitespace-pre-wrap rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs">{cite.c.excerpt}</pre>
            <p className="mt-4 text-xs text-slate-500">Raw personal identifiers are never shown here. Open the original file in the secure viewer to read the full page.</p>
          </aside>
        </div>
      )}
    </div>
  );
}
