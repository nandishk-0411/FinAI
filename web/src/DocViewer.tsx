import { useCallback, useEffect, useRef, useState } from "react";
import { Download, FileText, RefreshCw } from "lucide-react";
import { ApiError, api, errText, isAbort, type DocRow, type Session } from "./api";
import { STAGE, fmtDate, fmtSize } from "./plain";
import { Pill } from "./ui";

export type Cite = { file: string; line: number | null };
type View = { kind: "pdf" | "image"; url: string } | { kind: "text"; lines: string[] };

/** Opens the owner's original synthetic file for a human reviewer (ADR-0020). Every open is
 *  authorised and audited by the server. Text is rendered escaped, never as HTML; object URLs are
 *  revoked as soon as they are replaced or the viewer closes. */
export default function DocViewer({ s, appId, docs, cite }: { s: Session; appId: string; docs: DocRow[]; cite: Cite | null }) {
  const [sel, setSel] = useState<DocRow | null>(null);
  const [view, setView] = useState<View | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [line, setLine] = useState<number | null>(null);
  const urls = useRef<string[]>([]);
  const ctl = useRef<AbortController | null>(null);
  const hit = useRef<HTMLDivElement>(null);
  const pending = useRef<string | null>(null);        // the doc being opened right now: repeated clicks do not re-request it
  const denied = useRef<Set<string>>(new Set());      // docs the server refused: never re-requested automatically
  const citeDone = useRef<Cite | null>(null);         // a citation opens its file once, not on every re-render of the case
  const [saving, setSaving] = useState<string | null>(null);
  const drop = () => { urls.current.forEach((u) => URL.revokeObjectURL(u)); urls.current = []; };
  useEffect(() => () => { ctl.current?.abort(); drop(); }, []);

  const open = useCallback(async (d: DocRow, at: number | null = null) => {
    if (pending.current === d.id) return; // already on its way: a second click must not make a second audited request
    ctl.current?.abort(); drop();
    const c = new AbortController(); ctl.current = c; pending.current = d.id;
    setSel(d); setView(null); setErr(""); setBusy(true); setLine(at);
    try {
      const { blob, type } = await api.docFile(s, appId, d.id, c.signal);
      if (c.signal.aborted) return;
      if (type === "application/pdf" || type.startsWith("image/")) {
        const url = URL.createObjectURL(blob); urls.current.push(url);
        setView({ kind: type === "application/pdf" ? "pdf" : "image", url });
      } else setView({ kind: "text", lines: (await blob.text()).split(/\r?\n/) });
      denied.current.delete(d.id);
    } catch (x) {
      if (isAbort(x)) return;
      if (x instanceof ApiError && x.status === 403) {
        denied.current.add(d.id); // a refusal is final until the person asks again; the server already audited it
        setErr(`Access denied. ${x.message} Ask your branch manager to assign this case to you, then press Try again.`);
      } else setErr(errText(x));
    }
    finally { if (pending.current === d.id) pending.current = null; if (ctl.current === c) setBusy(false); }
  }, [s, appId]);

  // A citation opens the cited file at the cited line (text files); PDFs and images open whole.
  useEffect(() => {
    if (!cite || citeDone.current === cite) return;
    const d = docs.find((x) => x.original_filename === cite.file);
    if (!d || denied.current.has(d.id)) return;
    citeDone.current = cite;
    void open(d, cite.line);
  }, [cite, docs, open]);
  useEffect(() => { hit.current?.scrollIntoView({ block: "center" }); }, [view, line]);

  async function download(d: DocRow) {
    if (saving) return; // one download at a time: repeated clicks do not repeat the audited request
    setSaving(d.id);
    try {
      const { blob } = await api.docFile(s, appId, d.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a"); a.href = url; a.download = d.original_filename; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (x) {
      setSel(d); setView(null);
      setErr(x instanceof ApiError && x.status === 403 ? `Access denied. ${x.message} Ask your branch manager to assign this case to you.` : errText(x));
    } finally { setSaving(null); }
  }

  return (
    <div className="stack">
      <section className="card">
        <h2>Original files</h2>
        <p className="hint">Synthetic demo files only. Each time you open one, the bank records who opened it and when, never what was inside. The AI helpers cannot open these files.</p>
        {docs.length === 0 ? <p className="t2">The owner has not uploaded any files yet.</p> : (
          <ul className="files" aria-label="Files on this case">{docs.map((d) => {
            const st = STAGE[d.stage] ?? STAGE.saved;
            return (
              <li key={d.id} className="file-chip">
                <span className="file-ico"><FileText size={18} aria-hidden="true" /></span>
                <span><b>{d.original_filename}</b><br /><small className="t3">{d.mime_type} · {fmtSize(d.size_bytes)} · saved {fmtDate(d.created_at)} · checksum {d.sha256.slice(0, 10)}…</small></span>
                <Pill p={{ label: st.label, tone: st.tone }} />
                <button className="btn sm primary" aria-pressed={sel?.id === d.id} disabled={busy && sel?.id === d.id} onClick={() => void open(d)}>Open</button>
                <button className="btn sm" aria-label={`Download ${d.original_filename}`} disabled={saving !== null} onClick={() => void download(d)}><Download size={14} aria-hidden="true" /></button>
              </li>);
          })}</ul>
        )}
      </section>
      {sel && (
        <section className="card" aria-label={`Preview of ${sel.original_filename}`} aria-busy={busy}>
          <div className="row center wrap"><h2 style={{ margin: 0 }}>{sel.original_filename}</h2><span style={{ flex: 1 }} />
            <button className="btn sm" disabled={busy} onClick={() => void open(sel, line)}><RefreshCw size={14} aria-hidden="true" /> Reload</button></div>
          {busy && <p className="t2" role="status">Opening…</p>}
          {err && <div className="err" role="alert">{err} <button className="link" onClick={() => void open(sel, line)}>Try again</button></div>}
          {view?.kind === "pdf" && <><iframe className="viewer-frame" title={`PDF ${sel.original_filename}`} src={view.url} />{line && <p className="hint">This file is a PDF, so it opens whole; the exact page of a citation is not available.</p>}</>}
          {view?.kind === "image" && <img className="viewer-img" alt={`Scan of ${sel.original_filename}`} src={view.url} />}
          {view?.kind === "text" && (
            <div className="pre snip viewer-text" role="region" aria-label="File text" tabIndex={0}>{view.lines.map((t, i) => (
              <div key={i} ref={line === i + 1 ? hit : undefined} className={line === i + 1 ? "cited" : ""}><span className="t3">{i + 1}</span> {t}</div>))}</div>
          )}
        </section>
      )}
    </div>
  );
}
