import { useState } from "react";
import { Calculator, History, Search, SearchCheck } from "lucide-react";
import { api, errText, type CaseCheck, type MemoryChunk, type Session, type Specialists, type Workspace } from "./api";
import { fmtTime, titleCase, type Tone } from "./plain";
import { Callout, Card, Chip, EmptyState, ErrorState, ModeBadge, Skeleton, SplitBar, useLoad } from "./ds";
import { CheckRow, EvLinks, LineLinks } from "./caseParts";

type Common = { d: Workspace; onEvidence: (id: string) => void; go: (t: "documents" | "comms" | "decision") => void };
const MISSING = new Set(["document_completeness", "required_field", "signature"]);

/** Six honest groups. A check that could not run is never counted as a pass or a failure. */
export function groupChecks(d: Workspace) {
  const by = (f: (c: CaseCheck) => boolean) => d.checks.filter(f);
  const missing = by((c) => MISSING.has(c.kind) && !["information_matched", "format_checked"].includes(c.status));
  const inMissing = new Set(missing.map((c) => c.id));
  const review = d.documents.filter((x) => x.check_outcome.code === "team_review");
  const groups: { id: string; name: string; tone: Tone; why: string; items: CaseCheck[] }[] = [
    { id: "bad", name: "Confirmed discrepancies", tone: "danger", why: "Two written values do not agree. A person needs to find out why.", items: by((c) => c.status === "discrepancy_found" && !inMissing.has(c.id)) },
    { id: "unread", name: "Unreadable information", tone: "warn", why: "The value is on the page but could not be read. Nothing was guessed.", items: by((c) => c.status === "unable_to_read" && !inMissing.has(c.id)) },
    { id: "missing", name: "Missing documentation", tone: "warn", why: "A paper, field or signature this check needs was not found.", items: missing },
    { id: "unverified", name: "Unverified information", tone: "neutral", why: "No authorised source is connected, or the check could not run. This is not a failure.", items: by((c) => !inMissing.has(c.id) && !["discrepancy_found", "unable_to_read", "information_matched", "format_checked"].includes(c.status)) },
    { id: "ok", name: "Passed checks", tone: "ok", why: "The rule was satisfied. A correct format does not prove a number is registered.", items: by((c) => !inMissing.has(c.id) && ["information_matched", "format_checked"].includes(c.status)) },
  ];
  return { groups, review };
}

export function Checker({ d, onEvidence }: Common) {
  const { groups, review } = groupChecks(d);
  return (
    <div className="k-stack">
      <Card title={<><Calculator size={17} aria-hidden="true" /> Smart Checker <span className="tag">Non-AI</span></>} sub="Exact rules: arithmetic, formats and matching between documents. The same input always gives the same answer.">
        {d.checks.length === 0 ? <EmptyState title="No checks yet">Checks run as soon as the documents have been read.</EmptyState>
          : <SplitBar label="Checks by result" parts={[...groups.map((g) => ({ name: g.name, value: g.items.length, tone: g.tone })), { name: "Needs human review", value: review.length, tone: "info" }]} />}
      </Card>
      {review.length > 0 && <section className="sec"><h2>Needs human review</h2><p className="muted">Files the pipeline handed to a person.</p><ul className="check-list">{review.map((x) => <li key={x.document_id} className="check-row edge-info"><div className="check-h"><b>{x.filename}</b><Chip tone="info">{x.check_outcome.label}</Chip></div><p>{x.check_outcome.detail}</p></li>)}</ul></section>}
      {groups.filter((g) => g.items.length).map((g) => (
        <section key={g.id} className="sec" aria-label={g.name}><h2>{g.name} <span className="tab-n">{g.items.length}</span></h2><p className="muted">{g.why}</p>
          <ul className="check-list">{g.items.map((c) => <CheckRow key={c.id} c={c} docs={d.documents} onEvidence={onEvidence} />)}</ul></section>))}
      {d.missing_document_types.length > 0 && <Callout tone="warn" title="Document types not received">{d.missing_document_types.map(titleCase).join(", ")}</Callout>}
    </div>
  );
}

const useSpecialists = (s: Session, d: Workspace) => useLoad<Specialists>(() => api.specialists(s, d.application.id), [s, d.application.id, d.approval.evidence_version]);

export function Investigator({ d, s, onEvidence, onLine }: Common & { s: Session; onLine: (docId: string, line: number) => void }) {
  const b = d.ai_brief, inv = b?.investigator;
  const sp = useSpecialists(s, d);
  const issues = sp.data?.investigator?.issues ?? [];
  const sev: Record<string, Tone> = { high: "danger", medium: "warn", low: "neutral" };
  const rank = ["high", "medium", "low"];
  return (
    <div className="k-stack">
      <Card title={<><SearchCheck size={17} aria-hidden="true" /> The Investigator</>} sub="Explains what does not add up and what would settle it. It cannot change a check result or approve anything." actions={d.ai_status && <ModeBadge mode={d.ai_status.mode} />}>
        {!inv ? <EmptyState title="Not run yet">Findings appear after the documents have been read and checked.</EmptyState> : (
          <>
            <p className="lead">{inv.summary}</p>
            <dl className="facts"><div><dt>Uncertainty</dt><dd>{titleCase(inv.uncertainty)}</dd></div><div><dt>Suggested next step</dt><dd>{titleCase(inv.recommended_next_action)}</dd></div><div><dt>Cited findings</dt><dd>{inv.findings.length}</dd></div></dl>
            {inv.uncertainty_notes && <p className="muted">{inv.uncertainty_notes}</p>}
            <ul className="check-list">{[...inv.findings].sort((a, z) => rank.indexOf(a.severity) - rank.indexOf(z.severity)).map((f, i) => (
              <li key={i} className={`check-row edge-${sev[f.severity] ?? "neutral"}`}><div className="check-h"><b>{f.statement}</b><Chip tone={sev[f.severity] ?? "neutral"}>{titleCase(f.severity)} priority</Chip></div><EvLinks ids={f.evidence} onOpen={onEvidence} docs={d.documents} /></li>))}</ul>
          </>
        )}
      </Card>
      <section className="sec" aria-label="Fair explanations">
        <header className="card-h"><div><h2>Fair explanations</h2><p className="muted">One worrying reading and the everyday ones, side by side, with the paper that would settle it.</p></div>{sp.data?.investigator && <ModeBadge mode={sp.data.investigator.decider} />}</header>
        {sp.error && !sp.data ? <ErrorState message={sp.error} onRetry={() => void sp.reload()} /> : !sp.data ? <Skeleton lines={3} label="Loading explanations" />
          : issues.length === 0 ? <p className="muted">{sp.data.investigator ? "Nothing in this case needed explaining." : "The full specialist review has not run on this case. You can start it from the Case Partner."}</p>
          : issues.map((x) => (
            <article key={x.issue_id} className="fair"><h3>{x.summary}</h3>
              <div className="fair-g">
                <div className="worry"><small>Worrying reading</small><p>{x.worrying.text}</p></div>
                {x.everyday.map((e) => <div key={e.text}><small>Everyday reading</small><p>{e.text}</p></div>)}
              </div>
              <p className="settle"><b>What would settle it</b> {x.settlement_document}</p>
              <LineLinks cites={x.citations} docs={d.documents} onLine={onLine} />
            </article>))}
      </section>
      <div className="grid-2">
        <section className="sec"><h2>Suggested follow-up questions</h2>{b?.follow_up_questions?.length ? <ul className="ask-list">{b.follow_up_questions.map((q) => <li key={q}>{q}</li>)}</ul> : <p className="muted">None suggested.</p>}</section>
        <section className="sec"><h2>Missing evidence</h2>{b?.missing_evidence?.length ? <ul className="ask-list">{b.missing_evidence.map((q) => <li key={q}>{q}</li>)}</ul> : <p className="muted">Nothing is listed as missing.</p>}</section>
      </div>
    </div>
  );
}

const softened = (t: string) => (/^Registry status/i.test(t) ? `${t.replace(/\.$/, "")} in the made-up sample register, not an official one.` : t);

export function Partner({ d, s, offline }: Common & { s: Session; offline: boolean }) {
  const sp = useSpecialists(s, d);
  const [q, setQ] = useState(""); const [hits, setHits] = useState<MemoryChunk[] | null>(null);
  const [err, setErr] = useState(""); const [busy, setBusy] = useState("");
  const p = sp.data?.case_partner;
  const act = async (k: string, fn: () => Promise<void>) => { setBusy(k); setErr(""); try { await fn(); } catch (x) { setErr(errText(x)); } finally { setBusy(""); } };
  const lists: [string, string[], string][] = p ? [["Strengths", p.strengths, "ok"], ["Concerns", p.concerns, "warn"]] : [];
  return (
    <div className="k-stack">
      <Card title={<><History size={17} aria-hidden="true" /> The Case Partner</>} sub="Connects this visit with earlier ones for this business only. It never decides." actions={p && <ModeBadge mode={p.decider} />}>
        {sp.error && !sp.data ? <ErrorState message={sp.error} onRetry={() => void sp.reload()} /> : !sp.data ? <Skeleton lines={4} label="Loading case history" /> : !p ? (
          <EmptyState title="Not run on this case yet" action={<button className="btn primary" disabled={offline || !!busy || d.stage.slug === "completed" || d.documents.length === 0} onClick={() => void act("run", async () => { await api.appAnalyze(s, d.application.id); await sp.reload(); })}>{busy === "run" ? "Reviewing the case…" : "Run the specialist review"}</button>}>
            It compares the current files with what KYCBOT remembers of earlier visits, and records this visit in case memory.</EmptyState>
        ) : (
          <>
            <p className="lead">{p.memory_chunks_used === 0 ? "No earlier visit was found in case memory, so there is nothing to compare yet." : `${p.memory_chunks_used} note${p.memory_chunks_used === 1 ? "" : "s"} from case memory were used in this comparison.`}</p>
            {p.shifting_explanations.length > 0 && <Callout tone="warn" title="An explanation changed between visits"><ul className="plain-list">{p.shifting_explanations.map((x) => <li key={x}>{x}</li>)}</ul></Callout>}
            <div className="weigh">{lists.map(([t, l, tone]) => <div key={t} className={`edge-${tone}`}><h3>{t}</h3>{l.length ? <ul className="plain-list">{l.map((x) => <li key={x}>{softened(x)}</li>)}</ul> : <p className="muted">None recorded.</p>}</div>)}</div>
            {p.visit_comparison.length > 0 && <><h3>Earlier visits compared</h3><ul className="check-list">{p.visit_comparison.map((v, i) => <li key={i} className="check-row">{Object.entries(v).map(([k, x]) => <p key={k}><b>{titleCase(k)}:</b> {String(x)}</p>)}</li>)}</ul></>}
            <h3>Questions to ask the owner</h3><ul className="ask-list">{p.officer_questions.map((x) => <li key={x}>{x}</li>)}</ul>
          </>
        )}
        <div className="err" role="alert">{err}</div>
      </Card>
      <section className="sec"><h2>Search case memory</h2><p className="muted">Masked notes from earlier reviews of this business. Results are stored text, not generated answers.</p>
        <form className="inline-form" style={{ marginTop: 12 }} onSubmit={(e) => { e.preventDefault(); void act("mem", async () => { const r = await api.memorySearch(s, d.application.id, q.trim()); if (r.blocked) { setHits(null); setErr(`The safety gate blocked this search: ${r.reason}`); } else setHits(r.result.chunks); }); }}>
          <div className="grow"><label htmlFor="mem">What are you looking for?</label><input id="mem" className="field" value={q} maxLength={200} placeholder="For example: total difference" onChange={(e) => setQ(e.target.value)} /></div>
          <button className="btn" disabled={offline || !!busy || !q.trim()}><Search size={15} aria-hidden="true" />{busy === "mem" ? "Searching…" : "Search memory"}</button></form>
        {hits && (hits.length === 0 ? <p className="muted" role="status">No stored note matches.</p> : <ul className="check-list" aria-label="Case memory results" style={{ marginTop: 12 }}>{hits.map((h) => <li key={h.id} className="check-row"><div className="check-h"><b>{h.visit_label}</b><small className="muted">{titleCase(h.source_type)} · relevance {h.score.toFixed(2)}</small></div><p>{h.text}</p></li>)}</ul>)}
      </section>
      <section className="sec"><h2>What changed between versions</h2>
        {d.replacement_history.length === 0 ? <p className="muted">Every document is still at its first version.</p> : <ul className="plain-list">{d.replacement_history.map((r) => { const now = d.documents.find((x) => x.document_id === r.new_document_id);
          return <li key={r.new_document_id}><b>{r.old_filename}</b> was replaced {fmtTime(r.replaced_at)}{now ? <> by <b>{now.filename}</b>, now version {now.version}. Result: {now.check_outcome.label.toLowerCase()}.</> : "."}</li>; })}</ul>}
      </section>
    </div>
  );
}
