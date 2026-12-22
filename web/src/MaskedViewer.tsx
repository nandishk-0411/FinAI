import { useCallback, useEffect, useRef, useState } from "react";
import { EyeOff, RefreshCw, X } from "lucide-react";
import { api, errText, isAbort, type CaseDoc, type MaskedDoc, type Session } from "./api";
import { Callout, ErrorState, Skeleton } from "./ds";

type Loaded = { kind: "pdf" | "image"; url: string; withheld: number[] } | { kind: "text"; lines: string[]; withheld: number[] };

/** Shows the server-generated redacted derivative only. Sensitive areas are painted into the pixels (or the
 *  text is masked) on the server; nothing here hides anything with CSS, and no original file is ever requested. */
export default function MaskedViewer({ s, appId, doc, page, line, onClose }: { s: Session; appId: string; doc: Pick<CaseDoc, "document_id" | "filename" | "version">; page: number | null; line: number | null; onClose: () => void }) {
  const [view, setView] = useState<Loaded | null>(null);
  const [busy, setBusy] = useState(true);
  const [err, setErr] = useState("");
  const url = useRef<string | null>(null);
  const hit = useRef<HTMLDivElement>(null);
  const ctl = useRef<AbortController | null>(null);
  const revoke = () => { if (url.current) URL.revokeObjectURL(url.current); url.current = null; };

  const load = useCallback(async () => {
    ctl.current?.abort(); revoke();
    const c = new AbortController(); ctl.current = c;
    setBusy(true); setErr(""); setView(null);
    try {
      const m: MaskedDoc = await api.masked(s, appId, doc.document_id, c.signal);
      if (c.signal.aborted) return;
      if (m.type === "application/pdf" || m.type.startsWith("image/")) {
        url.current = URL.createObjectURL(m.blob);
        setView({ kind: m.type === "application/pdf" ? "pdf" : "image", url: url.current, withheld: m.withheld });
      } else setView({ kind: "text", lines: (await m.blob.text()).split(/\r?\n/), withheld: m.withheld });
    } catch (x) { if (!isAbort(x)) setErr(errText(x)); }
    finally { if (ctl.current === c) setBusy(false); }
  }, [s, appId, doc.document_id]);
  useEffect(() => { void load(); return () => { ctl.current?.abort(); revoke(); }; }, [load]);
  useEffect(() => { hit.current?.scrollIntoView({ block: "center" }); }, [view, line]);

  return (
    <section className="viewer card" aria-label={`Masked copy of ${doc.filename}`} aria-busy={busy}>
      <header className="card-h">
        <div><h2><EyeOff size={16} aria-hidden="true" /> Masked copy: {doc.filename}</h2>
          <p className="muted">Version {doc.version}{page ? ` · page ${page}` : ""}{line ? ` · line ${line}` : ""}. Personal identifiers are removed by the server before this copy is sent. The original is not shown here.</p></div>
        <div className="card-actions">
          <button className="btn sm" onClick={() => void load()} disabled={busy}><RefreshCw size={14} aria-hidden="true" />Reload</button>
          <button className="btn sm" onClick={onClose}><X size={14} aria-hidden="true" />Close viewer</button>
        </div>
      </header>
      {busy && <Skeleton lines={4} label="Preparing the masked copy" />}
      {err && <ErrorState message={err} onRetry={() => void load()} />}
      {view && view.withheld.length > 0 && (
        <Callout tone="warn" title="Some pages are withheld">
          Page{view.withheld.length > 1 ? "s" : ""} {view.withheld.join(", ")} {view.withheld.length > 1 ? "were" : "was"} blacked out entirely because the exact position of sensitive text could not be found. They are not readable here.
        </Callout>
      )}
      {view?.kind === "pdf" && <iframe className="viewer-frame" title={`Masked PDF of ${doc.filename}`} src={`${view.url}${page ? `#page=${page}` : ""}`} />}
      {view?.kind === "image" && <img className="viewer-img" alt={`Masked scan of ${doc.filename}`} src={view.url} />}
      {view?.kind === "text" && (
        <div className="viewer-text" role="region" aria-label="Masked text" tabIndex={0}>
          {view.lines.map((t, i) => (
            <div key={i} ref={line === i + 1 ? hit : undefined} className={line === i + 1 ? "cited" : ""}><span className="ln" aria-hidden="true">{i + 1}</span>{t}</div>))}
        </div>
      )}
    </section>
  );
}
