import { useState, DragEvent, Fragment } from "react";
import { Upload, Search, Lock, Copy, Check, AlertTriangle, ShieldCheck, Files, Timer, EyeOff, Ban } from "lucide-react";
import { ComposedChart, Area, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceDot } from "recharts";
import { packets, tools, Packet, Cite, Status } from "./data";
import { Badge, Card, PageTitle } from "./ui";

type OnCite = (title: string, c: Cite) => void;
export interface AuditEntry { ts: string; packet: string; decision: string; reason: string }

export function Overview({ onOpen }: { onOpen: (id: string) => void }) {
  const [q, setQ] = useState("");
  const [f, setF] = useState("ALL");
  const [files, setFiles] = useState<string[]>([]);
  const [over, setOver] = useState(false);
  const masked = packets.reduce((n, p) => n + Object.values(p.redact).reduce((a, b) => a + b, 0), 0);
  const blockers = packets.reduce((n, p) => n + p.rules.filter((r) => r.status === "HARD_FAIL").length, 0);
  const rows = packets.filter((p) => (f === "ALL" || p.status === f) && p.name.toLowerCase().includes(q.toLowerCase()));
  const drop = (e: DragEvent) => {
    e.preventDefault(); setOver(false);
    setFiles((x) => [...x, ...Array.from(e.dataTransfer.files).map((file) => file.name)]);
  };
  const kpis = [
    { l: "Active MSME Packets", v: String(packets.length), i: Files },
    { l: "Avg. Review Time", v: "4m 12s", i: Timer },
    { l: "PII Fields Masked", v: String(masked), i: EyeOff },
    { l: "Compliance Blockers", v: String(blockers), i: Ban },
  ];
  return (
    <>
      <PageTitle title="Overview & Packet Queue" sub="Ahmedabad MSME Hub · all applicant packets awaiting officer review" />
      <div className="mb-6 grid grid-cols-4 gap-4">
        {kpis.map((k) => (
          <Card key={k.l}>
            <div className="flex items-center justify-between text-slate-500"><span className="text-xs">{k.l}</span><k.i size={16} /></div>
            <div className="mt-2 text-3xl font-semibold text-slate-900">{k.v}</div>
          </Card>
        ))}
      </div>
      <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}
        className={`mb-6 flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed px-6 py-8 text-center ${over ? "border-emerald-500 bg-emerald-50" : "border-slate-300 bg-white"}`}>
        <Upload className="mb-2 text-slate-500" />
        <span className="text-sm font-medium">Drag and drop applicant documents, or click to browse</span>
        <span className="text-xs text-slate-500">.pdf · .json · .txt · redaction runs locally before anything is sent for extraction</span>
        <input type="file" multiple accept=".pdf,.json,.txt" className="hidden"
          onChange={(e) => setFiles((x) => [...x, ...Array.from(e.target.files ?? []).map((file) => file.name)])} />
        {files.length > 0 && <span className="mt-3 text-xs text-emerald-700">Queued for the PII Shield (demo, not uploaded): {files.join(", ")}</span>}
      </label>
      <Card title="Applicant queue" right={
        <div className="flex items-center gap-2">
          <div className="relative"><Search size={14} className="absolute left-2 top-2 text-slate-400" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search applicant" className="rounded-lg border border-slate-200 py-1.5 pl-7 pr-2 text-sm" /></div>
          <select value={f} onChange={(e) => setF(e.target.value)} className="rounded-lg border border-slate-200 px-2 py-1.5 text-sm">
            {["ALL", "PASS", "SOFT_FLAG", "HARD_FAIL", "NEEDS_ATTENTION"].map((s) => <option key={s}>{s}</option>)}
          </select>
        </div>}>
        <table className="w-full text-left text-sm">
          <thead className="text-xs uppercase text-slate-500"><tr><th className="py-2">Packet</th><th>Applicant</th><th>Received</th><th>Documents</th><th>Status</th></tr></thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.id} onClick={() => onOpen(p.id)} className="cursor-pointer border-t border-slate-100 hover:bg-slate-50">
                <td className="py-3 font-mono text-xs">PKT-{p.no}</td><td className="font-medium">{p.name}</td>
                <td className="text-slate-500">{p.received}</td><td>{p.docs.length}</td><td><Badge s={p.status} /></td>
              </tr>
            ))}
            {rows.length === 0 && <tr><td colSpan={5} className="py-6 text-center text-slate-500">No packets match.</td></tr>}
          </tbody>
        </table>
      </Card>
    </>
  );
}

export function Inspector({ p, onCite }: { p: Packet; onCite: OnCite }) {
  const [i, setI] = useState(0);
  const d = p.docs[Math.min(i, p.docs.length - 1)];
  const r = p.redact;
  const counts: [string, number][] = [["Aadhaar", r.aadhaar], ["Non-Business PAN", r.pan], ["Phones", r.phone], ["Emails", r.email], ["Pre-masked", r.preMasked]];
  return (
    <>
      <PageTitle title="Document Inspector & PII Shield" sub={`Packet ${p.no} — ${p.name}`} />
      <div className="mb-4 flex flex-wrap items-center gap-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3">
        <ShieldCheck className="text-emerald-700" />
        <div className="text-sm font-semibold text-emerald-900">PII Shield active · counts only, no raw identifiers shown</div>
        <div className="ml-auto flex gap-3 text-xs">
          {counts.map(([k, v]) => <span key={k} className="rounded-md bg-white px-2 py-1 ring-1 ring-emerald-200"><b>{v}</b> {k}</span>)}
        </div>
      </div>
      {p.injection && (
        <div className="mb-4 flex gap-3 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800">
          <AlertTriangle size={18} className="mt-0.5 shrink-0" />
          <div><b>SUSPECTED_INJECTION</b> on {p.injection.file}, page {p.injection.page}: instruction-like text ("{p.injection.phrase}") was flagged and ignored. It was not stripped from the record.</div>
        </div>
      )}
      <div className="grid grid-cols-[320px_1fr] gap-4">
        <div className="space-y-2">
          {p.docs.map((x, k) => (
            <button key={x.type} onClick={() => setI(k)}
              className={`w-full rounded-xl border bg-white p-3 text-left shadow-sm ${k === i ? "border-navy-700 ring-2 ring-navy-700/20" : "border-slate-200"}`}>
              <div className="flex items-center justify-between"><span className="text-sm font-semibold">{x.type}</span><Badge s={x.status} /></div>
              <div className="mt-1 font-mono text-[11px] text-slate-500">{x.file}</div>
            </button>
          ))}
        </div>
        <Card title={`${d.type} · extracted fields`} right={<Badge s={d.status} />}>
          <table className="w-full text-left text-sm">
            <thead className="text-xs uppercase text-slate-500"><tr><th className="py-2">Field</th><th>Value</th><th>Status</th><th>Citation</th></tr></thead>
            <tbody>
              {d.fields.map((fl) => (
                <tr key={fl.name} className="border-t border-slate-100">
                  <td className="py-3 font-medium">{fl.name}</td>
                  <td className="font-mono text-xs">{fl.value || "—"}</td>
                  <td><Badge s={fl.status} /></td>
                  <td>{fl.cite ? <button className="font-mono text-xs text-sky-700 underline" onClick={() => onCite(`${d.type} · ${fl.name}`, fl.cite!)}>{fl.cite.file} · p{fl.cite.page} · {fl.cite.ref}</button> : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      </div>
    </>
  );
}

export function Ledger({ p, onCite }: { p: Packet; onCite: OnCite }) {
  const mar = p.series[11];
  const pct = Math.round((mar.actual / (mar.lo + mar.band / 2) - 1) * 100);
  return (
    <>
      <PageTitle title="Compliance Ledger & TimesFM 2.5 Forecast" sub={`Packet ${p.no} — ${p.name} · deterministic rules (Agent 2) served via FastMCP`} />
      <div className="mb-6 grid grid-cols-5 gap-3">
        {p.rules.map((r) => (
          <Card key={r.name}>
            <div className="mb-2 min-h-[48px] text-xs font-semibold text-slate-900">{r.name}</div>
            <Badge s={r.status} />
            <p className="mt-2 text-xs text-slate-500">{r.detail}</p>
            {r.cite && <button className="mt-2 font-mono text-[11px] text-sky-700 underline" onClick={() => onCite(r.name, r.cite!)}>{r.cite.file} · {r.cite.ref}</button>}
          </Card>
        ))}
      </div>
      <Card title="Monthly GST turnover vs TimesFM 2.5 80% range (₹ lakh)" right={<Badge s={pct > 10 ? "SOFT_FLAG" : "PASS"} />}>
        <div className="h-80">
          <ResponsiveContainer width="100%" height="100%">
            <ComposedChart data={p.series} margin={{ top: 20, right: 20, left: 0, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="m" /><YAxis domain={[30, "auto"]} />
              <Tooltip formatter={(v: number, n: string) => [v, n === "band" ? "Range width" : n === "lo" ? "Range low" : "Actual turnover"]} />
              <Area dataKey="lo" stackId="r" stroke="none" fill="transparent" name="lo" />
              <Area dataKey="band" stackId="r" stroke="none" fill="#93c5fd" fillOpacity={0.45} name="band" />
              <Line dataKey="actual" stroke="#0b1b34" strokeWidth={2.5} dot={{ r: 3 }} name="actual" />
              <ReferenceDot x="Mar" y={mar.actual} r={7} fill="#b7791f" stroke="#fff" label={{ value: `+${pct}% quarter-end`, position: "top", fill: "#b7791f", fontSize: 12 }} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        <p className="mt-2 text-xs text-slate-500">Shaded band = TimesFM 2.5 80% range. Advisory only: a point outside the range raises a SOFT_FLAG for the officer to ask about, never a fraud verdict. Illustrative synthetic series.</p>
      </Card>
    </>
  );
}

const sev: Record<string, Status> = {};
void sev;

export function Brief({ p, audit, onCite, onDecide }: { p: Packet; audit: AuditEntry[]; onCite: OnCite; onDecide: (e: AuditEntry) => void }) {
  const [msg, setMsg] = useState(p.followUp);
  const [copied, setCopied] = useState(false);
  const [reason, setReason] = useState("");
  const [lastPid, setLastPid] = useState(p.id);
  if (lastPid !== p.id) { setLastPid(p.id); setMsg(p.followUp); setReason(""); }
  const ok = reason.trim().length >= 10;
  const decide = (d: string) => { onDecide({ ts: new Date().toLocaleString("en-IN"), packet: `PKT-${p.no}`, decision: d, reason: reason.trim() }); setReason(""); };
  const part = (t: string) => t.split(/(\[F-\d+\])/).map((s, k) => {
    const m = s.match(/^\[(F-\d+)\]$/);
    const fd = m && p.findings.find((x) => x.id === m[1]);
    return fd ? <button key={k} onClick={() => onCite(`${fd.id}: ${fd.text}`, fd.cite)} className="mx-0.5 rounded bg-sky-100 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-sky-800">{fd.id}</button> : <Fragment key={k}>{s}</Fragment>;
  });
  const log = audit.filter((a) => a.packet === `PKT-${p.no}`);
  return (
    <>
      <PageTitle title="Cited Case Brief & Human Sign-Off" sub={`Packet ${p.no} — ${p.name} · every sentence cites an Agent 2 finding`} />
      <div className="grid grid-cols-[1fr_380px] gap-4">
        <div className="space-y-4">
          <Card title="Reconciliation memo" right={<Badge s={p.status} />}>
            <div className="space-y-3 text-sm leading-relaxed">{p.brief.map((t, k) => <p key={k}>{part(t)}</p>)}</div>
          </Card>
          <Card title="Borrower follow-up message (editable)" right={
            <button onClick={() => { navigator.clipboard?.writeText(msg); setCopied(true); setTimeout(() => setCopied(false), 1500); }}
              className="flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-xs">{copied ? <Check size={14} /> : <Copy size={14} />} {copied ? "Copied" : "Copy"}</button>}>
            <textarea value={msg} onChange={(e) => setMsg(e.target.value)} rows={5} className="w-full rounded-lg border border-slate-200 p-3 text-sm" />
          </Card>
        </div>
        <div className="space-y-4">
          <Card title="Officer decision (human only)">
            <label className="mb-1 flex items-center gap-1 text-xs font-medium text-slate-600">{!ok && <Lock size={12} />} Mandatory reason (min. 10 characters)</label>
            <textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} className="w-full rounded-lg border border-slate-200 p-2 text-sm" placeholder="Why are you taking this decision?" />
            <div className="mt-3 flex flex-col gap-2">
              <button disabled={!ok} onClick={() => decide("Approve Onboarding")} className="rounded-lg bg-emerald-600 px-3 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400">Approve Onboarding</button>
              <button disabled={!ok} onClick={() => decide("Request Rescan")} className="rounded-lg bg-amber-500 px-3 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400">Request Rescan</button>
              <button disabled={!ok} onClick={() => decide("Reject / Escalate")} className="rounded-lg bg-red-600 px-3 py-2 text-sm font-semibold text-white disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-400">Reject / Escalate</button>
            </div>
            {p.status !== "PASS" && <p className="mt-3 text-xs text-slate-500">This packet is {p.status}; it is not a clear result.</p>}
          </Card>
          <Card title="Audit log">
            {log.length === 0 ? <p className="text-xs text-slate-500">No decisions recorded for this packet yet.</p> :
              <ul className="space-y-2 text-xs">{log.map((a, k) => <li key={k} className="rounded-lg bg-slate-50 p-2"><div className="font-semibold">{a.decision}</div><div className="text-slate-500">{a.ts}</div><div>{a.reason}</div></li>)}</ul>}
          </Card>
        </div>
      </div>
    </>
  );
}

export function Governance() {
  const [k, setK] = useState(0);
  const t = tools[k];
  return (
    <>
      <PageTitle title="MCP Tools & Governance" sub="FastMCP tool catalog · gates are enforced in code, not in prompts" />
      <div className="grid grid-cols-[320px_1fr] gap-4">
        <div className="space-y-2">
          {tools.map((x, i) => (
            <button key={x.name} onClick={() => setK(i)} className={`w-full rounded-xl border bg-white p-3 text-left shadow-sm ${i === k ? "border-navy-700 ring-2 ring-navy-700/20" : "border-slate-200"}`}>
              <div className="font-mono text-sm font-semibold">{x.name}</div><div className="mt-1"><Badge s={x.gate} /></div>
            </button>
          ))}
        </div>
        <Card title={t.name} right={<Badge s={t.gate} />}>
          <p className="mb-4 text-sm">{t.desc}</p>
          <div className="grid grid-cols-2 gap-3 text-xs">
            <div><h4 className="mb-1 font-semibold uppercase text-slate-500">Input gate</h4><pre className="whitespace-pre-wrap rounded-lg bg-slate-50 p-3">{t.input}</pre></div>
            <div><h4 className="mb-1 font-semibold uppercase text-slate-500">Output gate</h4><pre className="whitespace-pre-wrap rounded-lg bg-slate-50 p-3">{t.output}</pre></div>
          </div>
          <h4 className="mb-1 mt-4 text-xs font-semibold uppercase text-slate-500">Security rules</h4>
          <ul className="list-disc space-y-1 pl-5 text-sm">{t.rules.map((r) => <li key={r}>{r}</li>)}</ul>
          {t.gate === "human-gated" && <p className="mt-4 rounded-lg bg-violet-50 p-3 text-xs text-violet-800">No model can call this tool. Only the officer-authenticated UI can, and it needs a written reason.</p>}
        </Card>
      </div>
    </>
  );
}
