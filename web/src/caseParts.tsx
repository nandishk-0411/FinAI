import { FileText } from "lucide-react";
import type { CaseCheck, CaseDoc } from "./api";
import { titleCase, type Tone } from "./plain";
import { Chip } from "./ds";

export const EVID = /^(.*):v(\d+):p(\d+):l(\d+)$/;
export const checkStatus: Record<string, { label: string; tone: Tone }> = {
  not_verified: { label: "Not verified", tone: "neutral" }, format_checked: { label: "Format checked", tone: "info" },
  discrepancy_found: { label: "Discrepancy found", tone: "warn" }, information_matched: { label: "Information matched", tone: "ok" }, unable_to_read: { label: "Unable to read", tone: "warn" },
};
export const docType = (t: string | null) => (t && t !== "unknown" ? titleCase(t) : "Type not recognised");

export function EvLinks({ ids, onOpen, docs }: { ids: string[]; onOpen: (id: string) => void; docs: CaseDoc[] }) {
  if (!ids.length) return null;
  return (
    <div className="ev-row" aria-label="Evidence references">{ids.map((e) => {
      const m = EVID.exec(e); const doc = docs.find((x) => e.startsWith(x.document_id + ":"));
      return <button key={e} type="button" className="ev-chip" onClick={() => onOpen(e)} aria-label={`Open evidence: ${doc?.filename ?? "document"}, page ${m?.[3] ?? "?"}, line ${m?.[4] ?? "?"}`}><span>{doc?.filename ?? "document"}</span><b>p.{m?.[3] ?? "?"}</b><i>line {m?.[4] ?? "?"}</i></button>;
    })}</div>
  );
}

/** The specialists cite some lines as "file name:line"; open those in the masked copy too. */
export function LineLinks({ cites, docs, onLine }: { cites: string[]; docs: CaseDoc[]; onLine: (docId: string, line: number) => void }) {
  const hits = [...new Set(cites)].flatMap((c) => { const m = /^(.*):(\d+)$/.exec(c); const doc = m && docs.find((d) => d.filename === m[1]); return doc && m ? [{ doc, line: Number(m[2]) }] : []; });
  if (!hits.length) return null;
  return <div className="ev-row" aria-label="Evidence references">{hits.map((h) => <button key={`${h.doc.document_id}${h.line}`} type="button" className="ev-chip" onClick={() => onLine(h.doc.document_id, h.line)} aria-label={`Open evidence: ${h.doc.filename}, line ${h.line}`}><FileText size={12} aria-hidden="true" /><span>{h.doc.filename}</span><i>line {h.line}</i></button>)}</div>;
}

export function CheckRow({ c, docs, onEvidence }: { c: Pick<CaseCheck, "kind" | "status" | "detail" | "evidence_ids"> & { synthetic?: boolean }; docs: CaseDoc[]; onEvidence: (id: string) => void }) {
  const st = checkStatus[c.status] ?? { label: titleCase(c.status), tone: "neutral" as Tone };
  return (
    <li className={`check-row edge-${st.tone}`}>
      <div className="check-h"><b>{titleCase(c.kind)}</b><Chip tone={st.tone}>{st.label}</Chip></div>
      <p>{c.detail}</p>
      {c.synthetic && <p className="fine">Compared with a made-up sample register, not an official one.</p>}
      <EvLinks ids={c.evidence_ids} onOpen={onEvidence} docs={docs} />
    </li>
  );
}
