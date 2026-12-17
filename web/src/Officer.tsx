import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle, Copy, FileText, Gavel, ShieldCheck } from "lucide-react";
import { Area, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, ApiError, OfflineError, type Cite, type Doc, type Finding, type Forecast, type OfficerView, type Session, type Snippet, type Summary } from "./api";
import { Drawer, Status, where } from "./ui";
import type { View } from "./Layout";

const DOC_LABEL: Record<string, string> = {
  PAN: "PAN", GST_CERTIFICATE: "GST", UDYAM: "Udyam", SHOP_ACT_LICENCE: "Shop Act",
  PARTNERSHIP_DEED: "Partnership Deed", UTILITY_BILL: "Utility Bill", UNKNOWN: "Unclassified",
};
const DECISIONS = [
  ["APPROVE", "Approve"], ["REQUEST_RESCAN", "Request Rescan"], ["ESCALATE_HARD_FAIL", "Escalate Hard Fail"],
] as const;
const PANELS = [["inspector", "Document Inspector"], ["ledger", "Ledger & Forecast"], ["brief", "Case Brief & Sign-Off"], ["governance", "MCP & Audit"]] as const;
function SnippetView({ s, id, c }: { s: Session; id: string; c: Cite }) {
  const [sn, setSn] = useState<Snippet | null>(null);
  const [e, setE] = useState("");
  useEffect(() => { api.citation(s, id, c).then(setSn).catch((x) => setE(x instanceof ApiError ? x.message : "Snippet unavailable.")); }, [s, id, c]);
  return (
    <div style={{ marginBottom: 14 }}>
      <code style={{ color: "var(--primary)" }}>{where(c)}</code>
      {e && <p className="t2" style={{ fontSize: 13 }}>{e}</p>}
      {sn && <pre style={{ margin: "8px 0 0", padding: 10, borderRadius: 10, background: "#F1F5F9", fontSize: 12, overflowX: "auto" }}>{sn.excerpt.map((l) => (
        <div key={l.n} style={{ background: l.cited ? "#DBEAFE" : "none" }}>{String(l.n).padStart(3)}  {l.text}</div>))}</pre>}
      {sn && <p className="t3" style={{ fontSize: 11, margin: "4px 0 0" }}>{sn.note}</p>}
    </div>
  );
}

function ForecastChart({ s, id }: { s: Session; id: string }) {
  const [fc, setFc] = useState<Forecast | null>(null);
  const [e, setE] = useState("");
  useEffect(() => { setFc(null); setE(""); api.forecast(s, id).then(setFc).catch((x) => setE(x instanceof ApiError ? x.message : "Forecast unavailable.")); }, [s, id]);
  const tm = fc?.method === "timesfm_2_5";
  return (
    <>
      <h3 style={{ marginTop: 18, display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>Monthly sales range
        {fc && <span className="stat s-NEUTRAL" title={fc.method_label}>{tm ? "TimesFM 2.5" : "Baseline Fallback (install TimesFM to enable)"}</span>}</h3>
      {e && <p className="t2" style={{ fontSize: 13 }}>{e}</p>}
      {fc && <>
        <div style={{ height: 240 }} role="img" aria-label={`Monthly sales with 80% range. Flagged months: ${fc.flagged_months.join(", ") || "none"}.`}>
          <ResponsiveContainer>
            <ComposedChart data={fc.points} margin={{ left: 0, right: 8 }}>
              <defs><linearGradient id="g" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="#1D4ED8" stopOpacity={0.35} /><stop offset="1" stopColor="#1D4ED8" stopOpacity={0.12} /></linearGradient></defs>
              <CartesianGrid stroke="#E2E8F0" vertical={false} />
              <XAxis dataKey="month" stroke="#64748B" tick={{ fontSize: 11 }} interval={2} /><YAxis stroke="#64748B" tick={{ fontSize: 12 }} />
              <Tooltip contentStyle={{ background: "#fff", border: "1px solid #E2E8F0" }} />
              <Area dataKey="lo" stackId="b" stroke="none" fill="transparent" isAnimationActive={false} name="Range floor" />
              <Area dataKey="band" stackId="b" stroke="none" fill="url(#g)" isAnimationActive={false} name="80% band" />
              <Line dataKey="expected" stroke="#1D4ED8" strokeDasharray="4 3" dot={false} isAnimationActive={false} name="Expected" />
              <Line dataKey="actual" stroke="#0F172A" strokeWidth={2} isAnimationActive={false} name="Actual"
                dot={(p: { cx?: number; cy?: number; payload: { flag: string | null } }) => p.payload.flag
                  ? <circle key={`${p.cx}-${p.cy}`} cx={p.cx} cy={p.cy} r={6} fill="#BE123C" stroke="#fff" strokeWidth={2} />
                  : <circle key={`${p.cx}-${p.cy}`} cx={p.cx} cy={p.cy} r={0} />} />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
        <p className="t2" style={{ fontSize: 13, margin: "6px 0 0" }}>
          {fc.method_label}. Unit: {fc.unit}. Band: {fc.band}. Last 6 months are the declared figures under review.
          {fc.flagged_months.length ? ` Outside the band: ${fc.points.filter((p) => p.flag).map((p) => `${p.month} (${p.flag === "SURPRISE" ? ">20% beyond" : "outside"}, ${p.deviation_pct! > 0 ? "+" : ""}${p.deviation_pct}% vs expected)`).join(", ")}.` : " No month falls outside the band."}
        </p>
        <p className="t3" style={{ fontSize: 12, margin: "4px 0 0" }}>{fc.note}</p>
      </>}
    </>
  );
}

const err = (x: unknown) => (x instanceof OfflineError ? "Service offline." : x instanceof ApiError ? x.message : "Something went wrong.");
const title = (r: string) => r.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());

export default function Officer({ s, offline, tab, setView }: { s: Session; offline: boolean; tab: "overview" | "workbench"; setView: (v: View) => void }) {
  const setTab = (t: string) => setView(t === "workbench" ? "workbench" : "home");
  const [list, setList] = useState<Summary[]>([]);
  const [sel, setSel] = useState<string | null>(null);
  const [pkt, setPkt] = useState<OfficerView | null>(null);
  const [msg, setMsg] = useState("");
  const [filter, setFilter] = useState("ALL");
  const [cite, setCite] = useState<{ title: string; items: Cite[]; finding?: Finding } | null>(null);

  const refresh = useCallback(() => api.officerList(s).then(setList).catch((x) => setMsg(err(x))), [s]);
  const open = useCallback((id: string) => api.officerPacket(s, id).then(setPkt).catch((x) => setMsg(err(x))), [s]);
  useEffect(() => { if (!offline) refresh(); }, [refresh, offline, tab]);
  useEffect(() => { if (sel) open(sel); }, [sel, open]);

  const rows = list.filter((r) => filter === "ALL" || r.overall === filter);
  const kpi = useMemo(() => [
    ["Packets", list.length], ["Hard fail", list.filter((r) => r.overall === "HARD_FAIL").length],
    ["Soft flag", list.filter((r) => r.overall === "SOFT_FLAG").length], ["Awaiting decision", list.filter((r) => !r.latest_decision).length],
  ], [list]);

  return (
    <>
      <div className="ogrid">
        <div className="err" role="alert">{msg}</div>
        {tab === "overview" ? (
          <>
            <div className="kpis">{kpi.map(([k, v]) => <div key={k as string} className="card"><span className="t2" style={{ fontSize: 13 }}>{k}</span><div className="kpi"><b>{v}</b></div></div>)}</div>
            <section className="card">
              <div style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                <h2>Packet queue</h2>
                <label className="t2" style={{ fontSize: 13 }}>Filter{" "}
                  <select className="field" style={{ width: "auto", minHeight: 34, padding: "4px 8px" }} value={filter} onChange={(e) => setFilter(e.target.value)}>
                    {["ALL", "PASS", "SOFT_FLAG", "HARD_FAIL", "MISSING_OR_UNVERIFIED", "UNVERIFIED_TIMEOUT"].map((o) => <option key={o}>{o}</option>)}
                  </select>
                </label>
              </div>
              <div className="tscroll"><table>
                <thead><tr><th>Packet</th><th>Owner</th><th>Verdict</th><th>Intake</th><th>Decision</th><th /></tr></thead>
                <tbody>
                  {rows.map((r) => (
                    <tr key={r.packet_id} className={r.packet_id === sel ? "sel" : ""}>
                      <td>{r.name}<div className="t3" style={{ fontSize: 11 }}><code>{r.packet_id}</code></div></td><td>{r.owner}</td><td><Status v={r.overall} /></td>
                      <td>{r.packet_status === "COMPLETE" ? "Complete" : "Needs attention"}</td>
                      <td>{r.latest_decision ?? <span className="t2">Pending</span>}</td>
                      <td><button className="btn" style={{ minHeight: 32 }} onClick={() => { setSel(r.packet_id); setTab("workbench"); }}>Open</button></td>
                    </tr>
                  ))}
                  {!rows.length && <tr><td colSpan={6} className="t2">No packets yet. Client uploads appear here after the agents run.</td></tr>}
                </tbody>
              </table></div>
            </section>
          </>
        ) : !pkt ? (
          <div className="card"><p className="t2" style={{ margin: 0 }}>Select a packet from the Packet queue to open it here.</p>
            <button className="btn" style={{ marginTop: 10 }} onClick={() => setTab("overview")}>Go to Packet queue</button></div>
        ) : (
          <Workbench key={pkt.packet_id} s={s} pkt={pkt} reload={() => { open(pkt.packet_id); refresh(); }} setCite={setCite} />
        )}
      </div>
      {cite && pkt && (
        <Drawer title={cite.title} onClose={() => setCite(null)}>
          {cite.finding && <><Status v={cite.finding.status} /><p>{cite.finding.message}</p><p className="t2"><code>{cite.finding.rule_id}</code></p></>}
          {cite.items.length ? cite.items.map((c, i) => <SnippetView key={i} s={s} id={pkt!.packet_id} c={c} />) : <p className="t2">Packet-level finding: no single source location.</p>}
        </Drawer>
      )}
    </>
  );
}

function Workbench({ s, pkt, reload, setCite }: { s: Session; pkt: OfficerView; reload: () => void; setCite: (c: { title: string; items: Cite[]; finding?: Finding }) => void }) {
  const [panel, setPanel] = useState("inspector");
  const [di, setDi] = useState(0);
  const [dec, setDec] = useState<string>("REQUEST_RESCAN");
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [copied, setCopied] = useState(false);
  const doc: Doc | undefined = pkt.documents[di];
  const byId = new Map([...pkt.ledger.findings, ...pkt.case_brief.reconciliation].map((f) => [f.id, f]));
  const hard = pkt.case_brief.overall === "HARD_FAIL";
  const injected = pkt.documents.flatMap((d) => d.pages.filter((p) => p.flags.includes("SUSPECTED_INJECTION")).map((p) => `${d.source_file} p${p.page}`));
  const c = pkt.pii_log.counts;
  const total = Object.values(c).reduce((a, b) => a + b, 0) + pkt.pii_log.pre_masked;
  const followUp = [pkt.case_brief.client_checklist.message, ...pkt.case_brief.client_checklist.items.map((i) => `• ${i.text}`)].join("\n");

  async function submit() {
    setNote("");
    try { await api.decide(s, pkt.packet_id, dec, reason.trim()); setReason(""); setNote("Decision recorded."); reload(); }
    catch (x) { setNote(err(x)); }
  }
  const badges = (refs: string[]) => refs.map((r) => (
    <button key={r} className="cite" style={{ marginLeft: 4 }} onClick={() => { const f = byId.get(r); setCite({ title: r, items: f?.citations ?? [], finding: f }); }}>[{r}]</button>
  ));

  return (
    <>
      <div className="card" style={{ display: "flex", justifyContent: "space-between", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <div><code>{pkt.packet_id}</code> <Status v={pkt.overall} />{" "}
          <span className="t2" style={{ fontSize: 13 }}>{pkt.packet_status === "COMPLETE" ? "Intake complete. A verdict covers the named checks only." : "Needs attention: this packet is not clean."}</span></div>
        <div className="seg" role="group" aria-label="Workbench panel">
          {PANELS.map(([v, l]) => <button key={v} aria-pressed={panel === v} onClick={() => setPanel(v)}>{l}</button>)}
        </div>
      </div>
      {panel === "inspector" && <>
      <section className="card" aria-label="PII Shield">
        <h2 style={{ display: "flex", gap: 8, alignItems: "center" }}><ShieldCheck size={16} aria-hidden="true" /> PII Shield · Agent 1 <span className="t2" style={{ fontWeight: 400 }}>· {pkt.packet_id}</span></h2>
        <div className="bar" role="img" aria-label={`${total} personal identifiers masked`}>
          {Object.entries(c).map(([k, v], i) => v > 0 && <span key={k} title={k} style={{ flex: v, background: ["#1D4ED8", "#0F172A", "#0E7490", "#64748B"][i % 4] }} />)}
        </div>
        <p className="t2" style={{ fontSize: 13, margin: "8px 0 0" }}>
          Counts only, values never shown: {Object.entries(c).map(([k, v]) => `${k.replace(/_/g, " ")} ${v}`).join(" · ")} · pre-masked {pkt.pii_log.pre_masked}
        </p>
      </section>

      <section className="card" aria-label="Document inspector">
        <h2 style={{ display: "flex", gap: 8, alignItems: "center" }}><FileText size={16} aria-hidden="true" /> Document Inspector</h2>
        {injected.length > 0 && <div className="alert" role="alert"><AlertTriangle size={16} aria-hidden="true" /><span><b>SUSPECTED_INJECTION</b> on {injected.join(", ")}. Text there was treated as data, never as instructions.</span></div>}
        {pkt.skipped_files.length > 0 && <p className="t2" style={{ fontSize: 13 }}>Skipped: {pkt.skipped_files.map((f) => `${f.source_file} (${f.reason})`).join(", ")}</p>}
        <div className="split">
          <div role="group" aria-label="Classified documents">
            {pkt.documents.map((d, i) => (
              <button key={d.source_file + i} className="doccard" aria-pressed={i === di} onClick={() => setDi(i)}>
                <div style={{ flex: 1, minWidth: 0 }}><div style={{ fontWeight: 500 }}>{DOC_LABEL[d.type] ?? d.type}</div>
                  <div className="t2" style={{ fontSize: 12, overflow: "hidden", textOverflow: "ellipsis" }}>{d.source_file}</div></div>
                {d.pages.some((p) => p.status !== "OK") && <Status v="UNREADABLE_NEEDS_RESCAN" />}
              </button>
            ))}
          </div>
          <div className="tscroll">
            {doc && doc.status === "REDACTION_FAILED" ? <p className="t2">Withheld: redaction could not be shown complete.</p> : doc && (
              <table>
                <thead><tr><th>Field</th><th>Value</th><th>Status</th><th>Source</th></tr></thead>
                <tbody>{Object.entries(doc.fields).map(([k, f]) => (
                  <tr key={k}><td>{k.replace(/_/g, " ")}</td>
                    <td>{Array.isArray(f.value) ? f.value.join(", ") : f.value ?? <span className="t3">—</span>}</td>
                    <td><Status v={f.status} /></td>
                    <td>{f.citation ? <button className="cite" onClick={() => setCite({ title: `${k.replace(/_/g, " ")} source`, items: [f.citation!] })}>{f.citation.source_file} · p{f.citation.page} · {f.citation.line != null ? `L${f.citation.line}` : f.citation.json_pointer}</button> : <span className="t3">—</span>}</td></tr>
                ))}</tbody>
              </table>
            )}
          </div>
        </div>
      </section>

      </>}
      {panel === "ledger" &&
      <section className="card" aria-label="Compliance ledger">
        <h2>Compliance Ledger · Agent 2 <Status v={pkt.overall} /></h2>
        <div className="chk">
          {pkt.ledger.findings.map((f) => (
            <div key={f.id}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8, marginBottom: 6 }}><b style={{ fontWeight: 500 }}>{title(f.rule_id)}</b><Status v={f.status} /></div>
              <div className="t2">{f.message}</div>
              <button className="cite" style={{ marginTop: 8 }} onClick={() => setCite({ title: f.id, items: f.citations, finding: f })}>{f.id} · details</button>
            </div>
          ))}
        </div>
        <ForecastChart s={s} id={pkt.packet_id} />
      </section>}

      {panel === "brief" &&
      <section className="card" aria-label="Case brief">
        <h2 style={{ display: "flex", gap: 8, alignItems: "center" }}><Gavel size={16} aria-hidden="true" /> Cited Case Brief · Agent 3</h2>
        <ul style={{ paddingLeft: 18, lineHeight: 1.7, margin: 0 }}>
          {pkt.case_brief.officer_brief.map((b, i) => <li key={i}>{b.text}{badges(b.refs)}</li>)}
        </ul>
        {pkt.case_brief.flagged_claims.length > 0 && <p className="t2" style={{ fontSize: 13 }}>{pkt.case_brief.flagged_claims.length} claim(s) withheld by the citation gate.</p>}
        <h3 style={{ marginTop: 16 }}>Client follow-up message</h3>
        <pre style={{ whiteSpace: "pre-wrap", font: "inherit", fontSize: 13, background: "#F1F5F9", padding: 12, borderRadius: 10, margin: 0 }}>{followUp}</pre>
        <button className="btn" style={{ marginTop: 8 }} onClick={() => navigator.clipboard.writeText(followUp).then(() => { setCopied(true); setTimeout(() => setCopied(false), 1500); })}><Copy size={14} /> {copied ? "Copied" : "Copy message"}</button>

        <h3 style={{ marginTop: 18 }}>Officer decision</h3>
        <div className="seg" role="group" aria-label="Decision">
          {DECISIONS.map(([v, l]) => <button key={v} aria-pressed={dec === v} onClick={() => setDec(v)} disabled={v === "APPROVE" && hard}>{l}</button>)}
        </div>
        {hard && <p className="t2" style={{ fontSize: 13 }}>HARD_FAIL cannot be approved: request a rescan or escalate.</p>}
        <label htmlFor="why" className="t2" style={{ display: "block", fontSize: 12, margin: "12px 0 6px" }}>Reason (required, at least 10 characters)</label>
        <textarea id="why" className="reason" rows={3} value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} placeholder="Why are you taking this decision?" />
        <button className="btn primary" style={{ marginTop: 10 }} disabled={reason.trim().length < 10} onClick={submit}>Record decision</button>
        <span role="status" className="t2" style={{ marginLeft: 12, fontSize: 13 }}>{note}</span>
        {pkt.decisions.length > 0 && <ul className="t2" style={{ fontSize: 13, paddingLeft: 18 }}>{pkt.decisions.map((d) => <li key={d.seq}>{d.decision} · {d.officer} · {d.reason}</li>)}</ul>}
      </section>}
      {panel === "governance" && <Governance pkt={pkt} />}
    </>
  );
}

const TOOLS: [string, "read-only" | "request-only", string][] = [
  ["list_packets()", "read-only", "Packets with name, verdict and intake status"],
  ["get_packet_summary(packet_id)", "read-only", "Counts and ids only: no document text, no personal identifiers"],
  ["verify_gstin_checksum(gstin)", "read-only", "Format and mod-36 check digit of a 15-character GSTIN"],
  ["lookup_mock_registry(pan)", "read-only", "Synthetic mock registry record for a PAN"],
  ["get_forecast_summary(packet_id)", "read-only", "Forecast band, review months and flagged months (advisory)"],
  ["request_officer_decision(packet_id, decision, reason)", "request-only", "Reason of 10 to 1000 characters; records a PENDING request. Cannot approve."],
];

function Governance({ pkt }: { pkt: OfficerView }) {
  return (
    <>
      <section className="card" aria-label="MCP tools">
        <h2>MCP Tools &amp; Governance</h2>
        <p className="t2" style={{ fontSize: 13, marginTop: 0 }}>Implemented in <code>src/finai/mcp_server.py</code> (stdio, FastMCP). Input and output gates run in code. A decision request is only recorded as pending: approval happens in this UI, by a human. Run it with <code>python -m finai.mcp_server</code>.</p>
        <div className="chk">
          {TOOLS.map(([n, k, d]) => (
            <div key={n}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8, marginBottom: 6 }}><code style={{ color: "var(--primary)", overflowWrap: "anywhere" }}>{n}</code><span className="stat s-NEUTRAL">{k}</span></div>
              <div className="t2">{d}</div>
            </div>
          ))}
        </div>
      </section>
      <section className="card" aria-label="Audit log">
        <h2>Audit log · {pkt.packet_id}</h2>
        <p className="t2" style={{ fontSize: 13, marginTop: 0 }}>Officer decisions are append-only and stored in SQLite, so they survive restarts, but they are not yet tamper-evident or encrypted. <code>TODO(security-pass)</code>, ADR-0008. Maker-checker and export are not built. MCP decision requests live in the MCP process, not in this log.</p>
        <div className="tscroll"><table>
          <thead><tr><th>#</th><th>Decision</th><th>Officer</th><th>Reason</th><th>Recorded</th></tr></thead>
          <tbody>
            {pkt.decisions.map((d) => <tr key={d.seq}><td>{d.seq}</td><td>{d.decision}</td><td>{d.officer}</td><td>{d.reason}</td><td>{new Date(d.recorded_at).toLocaleString()}</td></tr>)}
            {!pkt.decisions.length && <tr><td colSpan={5} className="t2">No decisions recorded for this packet.</td></tr>}
          </tbody>
        </table></div>
        <h3 style={{ marginTop: 16 }}>Gates (enforced in code)</h3>
        <ul className="t2" style={{ fontSize: 13, paddingLeft: 18, lineHeight: 1.7, margin: 0 }}>
          <li>Upload gate: file allowlist, size limit, synthetic-data check, demo acknowledgement.</li>
          <li>Citation gate: Agent 3 sentences without a valid finding id are withheld ({pkt.case_brief.flagged_claims.length} in this packet).</li>
          <li>HARD_FAIL cannot be approved through the API.</li>
        </ul>
      </section>
    </>
  );
}
