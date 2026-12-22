import { Suspense, lazy, useState } from "react";
import { ArrowRight } from "lucide-react";
import { api, errText, type Availability, type InboxItem, type Session } from "./api";
import { DECISION, fmtDate, stageTone, titleCase } from "./plain";
import { Chip, EmptyState, ErrorState, Metric, PageHead, Panel, Skeleton, Tabs, useLoad } from "./ds";

const CaseWorkspace = lazy(() => import("./CaseWorkspace"));
type Tab = "pending" | "exceptions" | "all";

export default function Officer({ s, offline, id, open }: { s: Session; offline: boolean; id: string | null; open: (id: string | null) => void }) {
  if (id) return <Suspense fallback={<Skeleton lines={6} label="Opening case" />}><CaseWorkspace key={id} s={s} id={id} offline={offline} onBack={() => open(null)} /></Suspense>;
  return <Inbox s={s} offline={offline} open={open} />;
}

const AV: { id: Availability["availability"]; label: string }[] = [{ id: "available", label: "Available" }, { id: "busy", label: "Busy" }, { id: "away", label: "Away" }];

function Inbox({ s, offline, open }: { s: Session; offline: boolean; open: (id: string) => void }) {
  const inbox = useLoad((signal) => api.inbox(s, signal), [s], () => 20000);
  const av = useLoad(() => api.availability(s), [s]);
  const [pick, setPick] = useState<Tab | null>(null);
  const [avErr, setAvErr] = useState("");
  const d = inbox.data;
  // Land on the queue that has something in it: pending reviews first, otherwise everything assigned.
  const tab: Tab = pick ?? (d && d.pending_reviews.length === 0 && d.cases.length > 0 ? "all" : "pending");
  const setTab = setPick;
  async function setAv(v: Availability["availability"]) {
    setAvErr("");
    try { av.setData(await api.setAvailability(s, v)); } catch (x) { setAvErr(errText(x)); }
  }
  // The case with the most exceptions, then the one that has waited longest.
  const next = d ? [...d.pending_reviews].sort((a, z) => z.exceptions - a.exceptions || a.updated_at.localeCompare(z.updated_at))[0] : undefined;
  const list = d ? (tab === "pending" ? d.pending_reviews : tab === "exceptions" ? d.exceptions : d.cases) : [];
  return (
    <div className="k-stack">
      <PageHead title="Your cases" sub={d ? `${d.officer.display_name}${d.officer.branch ? ` · ${d.officer.branch}` : ""}. Only cases assigned to you appear here.` : "Cases assigned to you"}
        actions={
          <div className="avail" role="group" aria-label="Your availability">
            <span className="muted">Availability</span>
            <div className="seg2">{AV.map((a) => <button key={a.id} aria-pressed={av.data?.availability === a.id} disabled={offline || !av.data} onClick={() => void setAv(a.id)}>{a.label}</button>)}</div>
          </div>} />
      {avErr && <div className="err" role="alert">{avErr}</div>}
      {inbox.error && !d ? <ErrorState message={inbox.error} onRetry={() => void inbox.reload()} /> : !d ? <Skeleton lines={4} label="Loading your cases" /> : (
        <>
          {next && (
            <section className="next-up" aria-label="Next case to review">
              <div><small>Start here</small><h2>{next.business_name}</h2>
                <p>{next.exceptions > 0 ? `${next.exceptions} exception${next.exceptions > 1 ? "s" : ""} to look into. ` : "No exceptions recorded. "}{next.documents} document{next.documents === 1 ? "" : "s"} ready for your review since {fmtDate(next.updated_at)}.</p></div>
              <button className="btn primary" onClick={() => open(next.application_id)}>Review this case <ArrowRight size={15} aria-hidden="true" /></button>
            </section>)}
          <div className="metrics" aria-label="Workload">
            <Metric label="Open cases" value={d.workload.open} hint={av.data ? `Capacity ${av.data.open} of ${av.data.max_open_cases}` : undefined} />
            <Metric label="Pending review" value={d.workload.pending_review} />
            <Metric label="Exceptions" value={d.workload.exceptions} tone={d.workload.exceptions ? "warn" : undefined} />
            <Metric label="Waiting on customer" value={d.workload.awaiting_customer} />
            <Metric label="Completed" value={d.workload.completed} />
            <Metric label="Unassigned in system" value={d.workload.unassigned_waiting_in_system} hint={`${d.workload.active_officers} active officers`} />
          </div>
          <section className="sec" aria-label="Assigned cases">
            <Tabs label="Case queues" value={tab} onChange={setTab} items={[{ id: "pending", label: "Pending reviews", count: d.pending_reviews.length }, { id: "exceptions", label: "Exceptions", count: d.exceptions.length }, { id: "all", label: "All assigned", count: d.cases.length }]} />
            <Panel id={tab}>
              {list.length === 0
                ? <EmptyState title={tab === "pending" ? "Nothing waiting for review" : tab === "exceptions" ? "No exceptions" : "No cases assigned yet"}>
                  {d.workload.unassigned_waiting_in_system > 0 ? "New cases are assigned automatically when their documents are ready." : "Cases are assigned automatically when documents have been read."}</EmptyState>
                : <ul className="app-list" aria-label="Cases">{list.map((c) => <CaseRow key={c.application_id} c={c} onOpen={() => open(c.application_id)} />)}</ul>}
            </Panel>
          </section>
        </>
      )}
    </div>
  );
}

function CaseRow({ c, onOpen }: { c: InboxItem; onOpen: () => void }) {
  return (
    <li className={`app-row ${c.decided ? "" : c.exceptions > 0 ? "edge-danger" : c.pending_review ? "edge-info" : ""}`}>
      <div className="app-main"><h3>{c.business_name}</h3><code className="muted">{c.application_id}</code></div>
      <div className="app-meta">
        <div className="chip-row">
          <Chip tone={stageTone(c.stage.toLowerCase().replace(/ /g, "_"))}>{c.stage}</Chip>
          {c.decided && <Chip tone="ok">Decided{c.last_decision ? `: ${DECISION[c.last_decision] ?? c.last_decision}` : ""}</Chip>}
          {c.exceptions > 0 && <Chip tone="warn">{c.exceptions} exception{c.exceptions > 1 ? "s" : ""}</Chip>}
          {c.needs_replacement > 0 && <Chip tone="warn">{c.needs_replacement} replacement{c.needs_replacement > 1 ? "s" : ""}</Chip>}
          {c.awaiting_customer && <Chip tone="neutral">Waiting on owner</Chip>}
          {c.ai_status && <Chip tone={c.ai_status.includes("sample") ? "warn" : "ai"} title="Status of the AI case analysis">{c.ai_status.includes("sample") ? "Sample analysis" : titleCase(c.ai_status)}</Chip>}
        </div>
        <span className="muted">{c.documents} document{c.documents === 1 ? "" : "s"} · updated {fmtDate(c.updated_at)}</span>
      </div>
      <button className="btn sm" onClick={onOpen} aria-label={`Open case ${c.application_id}`}>Open case <ArrowRight size={14} aria-hidden="true" /></button>
    </li>
  );
}
