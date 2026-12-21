// Same-origin by default: Vite proxies /api to FastAPI. Set VITE_API only for a split deployment.
export const BASE: string = import.meta.env.VITE_API ?? "";

export type Role = "owner" | "officer" | "manager";
export type User = {
  id: string; email: string; full_name: string; role: Role; organization: string; phone: string | null;
  email_verified: boolean; totp_enabled: boolean; member_since: string; files_saved?: number;
  staff_level?: string | null; branch?: string | null; is_active?: boolean;
};
/** `token` is a live getter: the short-lived access token rotates without changing `Session` identity. */
export type Session = { readonly token: string; user: User };
export type AuthStep =
  | { step: "ok"; token: string; expires_in: number; user: User }
  | { step: "email_otp" | "totp"; challenge: string; dev_note?: string | null };
export type AuthConfig = { google_only?: boolean; demo_mode: boolean; email_otp: boolean; officer_registration: boolean; otp_dev_note: string | null; banner: string };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}
export class OfflineError extends Error {
  constructor() { super("KYCBOT cannot be reached right now."); }
}
/** A Vercel Deployment Protection page answered instead of the API: not a sign-out. */
export class ProtectionError extends Error {
  constructor() { super("This preview is protected by Vercel. Open it from the link you were given."); }
}
export class AbortedError extends Error {
  constructor() { super("aborted"); }
}
export const isAbort = (x: unknown) => x instanceof AbortedError;
export const errText = (x: unknown) =>
  x instanceof OfflineError ? "KYCBOT cannot be reached. Please try again in a moment."
    : x instanceof ProtectionError ? x.message
    : x instanceof ApiError ? (x.status >= 500 ? "The service had a problem. Please try again." : x.message)
    : "Something went wrong. Please try again.";
/** Worth retrying automatically: the network dropped or the server hiccuped. Never 4xx. */
export const isTransient = (x: unknown) => x instanceof OfflineError || (x instanceof ApiError && x.status >= 500);

// ---- access token: memory only. Never localStorage or sessionStorage. -----------------
let accessToken: string | null = null;
export const tokenStore = { get: () => accessToken, set: (t: string | null) => { accessToken = t; } };
const CSRF = { "X-KYCBOT-CSRF": "1" };
const sleep = (ms: number, signal?: AbortSignal) => new Promise<void>((res, rej) => {
  const t = setTimeout(res, ms);
  signal?.addEventListener("abort", () => { clearTimeout(t); rej(new AbortedError()); }, { once: true });
});

function detail(d: unknown): string {
  if (typeof d === "string") return d;
  if (Array.isArray(d) && d[0]?.msg) return `${String(d[0].loc?.slice(-1)[0] ?? "Field")}: ${d[0].msg}`;
  return "That could not be completed.";
}

export type Refreshed = { ok: true; data: Extract<AuthStep, { step: "ok" }> } | { ok: false; reason: "expired" | "transient" };
let inflight: Promise<Refreshed> | null = null;
/** Exchange the HttpOnly refresh cookie for a new access token. One call at a time per tab. */
export function refreshSession(): Promise<Refreshed> {
  inflight ??= (async (): Promise<Refreshed> => {
    for (let i = 0; i < 4; i++) {
      let r: Response;
      try { r = await fetch(`${BASE}/api/auth/refresh`, { method: "POST", headers: CSRF, credentials: "same-origin" }); }
      catch { return { ok: false, reason: "transient" }; }
      if (r.status === 409) { await sleep(300 * (i + 1)); continue; } // another tab is rotating; its cookie lands shortly
      if (r.status === 401 || r.status === 403) {
        return (r.headers.get("content-type") ?? "").includes("text/html") ? { ok: false, reason: "transient" } : { ok: false, reason: "expired" };
      }
      if (!r.ok) return { ok: false, reason: "transient" };
      const data = (await r.json()) as Extract<AuthStep, { step: "ok" }>;
      tokenStore.set(data.token);
      window.dispatchEvent(new CustomEvent("kycbot:refreshed", { detail: data.expires_in }));
      return { ok: true, data };
    }
    return { ok: false, reason: "transient" };
  })().finally(() => { inflight = null; });
  return inflight;
}

async function once(path: string, s: Pick<Session, "token"> | null, init: RequestInit, retried: boolean): Promise<Response> {
  const headers = new Headers(init.headers);
  const sent = s?.token ?? null;
  if (s) headers.set("Authorization", `Bearer ${s.token}`);
  let r: Response;
  try { r = await fetch(BASE + path, { ...init, headers, credentials: "same-origin" }); }
  catch (x) { throw (x as Error)?.name === "AbortError" ? new AbortedError() : new OfflineError(); }
  if (r.ok) return r;
  if (r.status === 401 && s) {
    if ((r.headers.get("content-type") ?? "").includes("text/html")) throw new ProtectionError();
    if (!retried) { // the access token is short-lived: rotate it once and replay
      const f = await refreshSession();
      if (f.ok) return once(path, s, init, true);
      if (f.reason === "transient") throw new OfflineError();
    }
    window.dispatchEvent(new CustomEvent("kycbot:expired", { detail: sent })); // App ignores a stale token's 401
  }
  let msg = r.statusText || `Error ${r.status}`;
  try { msg = detail((await r.json()).detail); } catch { /* non-JSON error body */ }
  throw new ApiError(r.status, msg);
}
/** GETs retry twice on a dropped connection or 5xx; writes never repeat on their own. */
async function raw(path: string, s: Pick<Session, "token"> | null, init: RequestInit = {}): Promise<Response> {
  const safe = !init.method || init.method === "GET";
  for (let i = 0; ; i++) {
    try { return await once(path, s, init, false); }
    catch (x) {
      if (!safe || i >= 2 || !isTransient(x)) throw x;
      await sleep(400 * (i + 1), init.signal ?? undefined);
    }
  }
}
const req = async <T,>(path: string, s: Pick<Session, "token"> | null, init: RequestInit = {}) =>
  (await raw(path, s, init)).json() as Promise<T>;
const send = (method: string, body: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});
const json = (body: unknown) => send("POST", body);
const sig = (signal?: AbortSignal): RequestInit => ({ signal });

export type Verdict = "PASS" | "SOFT_FLAG" | "HARD_FAIL" | "MISSING_OR_UNVERIFIED" | null | undefined;
export type App = {
  id: string; business_name: string; journey_type: string; assigned_branch: string | null; assigned_officer_id: string | null;
  status: string; created_at: string; updated_at: string; documents: number; verdict?: Verdict; unreadable?: number;
};
export type Stage = "saved" | "queued" | "reading" | "checking" | "needs_attention" | "read_failed" | "ready_for_officer";
export type DocRow = { id: string; original_filename: string; mime_type: string; size_bytes: number; sha256: string; created_at: string; stage: Stage; stage_detail: string | null; stage_at: string | null };
export type TimelineEvt = { stage: string; detail: string | null; at: string; doc: string | null };
export type Client = { case_id: string; client_name: string; enterprise: string; organization: string; status: string; submitted_at: string; updated_at: string };
export type Check = { id: string; kind: string; status: string; detail: string; source_file: string | null; line: number | null };
export type RField = { name: string; value: string; sure: boolean; reason: string; notes: string; suspected_injection: boolean; line: number | null };
export type RDoc = { source_file: string; fields: RField[]; masked: Record<string, number>; skipped_reason: string | null };
export type Override = { field: string; source_file: string; line: number; reason: string; officer_value: string; original: string };
export type Expl = { text: string; citations: string[] };
export type Issue = { issue_id: string; kind: string; summary: string; citations: string[]; worrying: Expl; everyday: Expl[]; settlement_document: string };
export type Flag = { kind: "choice" | "score" | "noul"; key: string; picked?: string; value?: number; reason?: string; note?: string };
export type Partner = {
  visit_comparison: { topic: string; by_visit: Record<string, string>; shifted: boolean }[];
  shifting_explanations: string[]; strengths: string[]; concerns: string[]; officer_questions: string[]; owner_checklist: string[]; decider: string;
};
export type OfficerApp = {
  application: App; application_id: string; status: string; business_name: string;
  smart: { overall: Verdict | string; checks: Check[] } | null;
  reader: { documents: RDoc[] } | null;
  investigator: { decider: string; flags: Flag[]; issues: Issue[]; rejected: { issue: string; why: string }[] } | null;
  case_partner: Partner | null;
  overrides: Override[];
  documents: DocRow[]; client?: Client;
};
export type OwnerApp = { application: App; documents: DocRow[]; checklist: string[]; reviewed: boolean; job: { state: "idle" | "running" | "failed" }; timeline: TimelineEvt[]; decision: { outcome: string; message: string; recorded_at: string } | null };
export type Msg = { id: string; audience: string; sender_role: string; body: string; is_draft: boolean; escalated_to_officer: boolean; citations: string[]; created_at: string };
export type ChatOut = { message: Msg; reply: Msg | null; draft?: Msg; escalated?: boolean };
export type Trace = { id: string; application_id: string | null; caller: string; tool_name: string; inputs: Record<string, unknown>; gate_1_result: string; gate_2_result: string; status: string; output_preview: string; duration_ms: number; created_at: string };
export type Invite = { code: string; branch: string | null; staff_level: string; expires_at: string | null; state: string; created_at: string };
export type AuditRow = { id: number; actor_role: string | null; action: string; target_id: string | null; details: Record<string, unknown>; entry_hash: string; created_at: string };
export type Chain = { ok: boolean; entries: number; first_bad_id: number | null };
export type Snippet = { source_file: string; line: number; lines: { n: number; text: string; cited: boolean }[]; note: string };
export type ForecastPoint = { month: string; actual: number; expected: number | null; lo: number | null; hi: number | null; band: number | null; flag: string | null; phase: "history" | "review" };
export type Forecast = { method: string; method_label: string; unit: string; points: ForecastPoint[]; flagged_months: string[]; note: string };
export type Safety = { vault: { kind: string; bucket: string | null }; history: AuditRow[]; chain: Chain; ai_mode: string };
export type Enrolment = { secret: string; otpauth_uri: string; qr: string };
export type RegisterBody = { full_name: string; email: string; password: string; account_type: Role; organization: string; phone?: string; invite_code?: string };
export type SystemInfo = { ai_mode: "sample" | "live"; live_available: boolean; chat_enabled: boolean; usage: { documents: number; bytes: number; storage: { backend: string }; bucket: string | null } };

export type ProcessingDoc = { document_id: string; file: string; step: string; state: "queued" | "running" | "succeeded" | "needs_human" | "failed"; attempts: number; max_attempts: number; updated_at: string; completed_at: string | null; needs_replacement: boolean; message: string | null; retrying: boolean };
export type AiField = { name: string; observed: string; normalized: string | null; method: string; page: number; evidence_id: string; bbox: number[] | null; reading_uncertainty: number; reason: string; verification: string; suspected_injection: boolean; correction: { value: string; reviewer: string; reason: string; at: string } | null };
export type AiView = {
  application_id: string; pipeline_version: string; mode: string; status: string; human_review_required: boolean;
  documents: { document_id: string; version: number; type: string; status: string; reasons: string[]; warnings: string[]; fields: AiField[] }[];
  checks: { id: string; kind: string; status: string; detail: string; synthetic: boolean }[];
  investigator: { status: string; mode: string; provider: string; model: string; needs_manual_review: boolean } | null;
  briefing: { business: { name: string; entity_type: string }; missing_evidence: string[]; discrepancies: string[]; follow_up_questions: string[] } | null;
};
export type PipelineHealth = {
  queue: { queued: number; running: number; succeeded: number; needs_human: number; failed: number; expired_leases: number; retries: number };
  workers: { worker_id: string; alive: boolean; ocr_engine: string; ai_mode: string; jobs_done: number }[];
  failures: { id: string; application_id: string; status: string; failure_code: string; attempts: number }[];
  provider: { configured: boolean; mode: string; provider?: string; model?: string; external?: boolean; external_allowed?: boolean; note?: string };
  ocr: { available: boolean }; policy: { pipeline_enabled: boolean; real_kyc_allowed: boolean; demo_mode: boolean };
};

type T = Pick<Session, "token">;
const del = (): RequestInit => ({ method: "DELETE" });

/** Real upload progress needs XHR (fetch cannot report bytes sent). */
function xhr<R>(method: string, url: string, s: T | null, body: XMLHttpRequestBodyInit, onProgress: (pct: number) => void): Promise<R> {
  return new Promise((resolve, reject) => {
    const x = new XMLHttpRequest();
    x.open(method, url);
    if (s) x.setRequestHeader("Authorization", `Bearer ${s.token}`);
    x.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    x.onerror = () => reject(new OfflineError());
    x.onload = () => {
      let data: unknown = null;
      try { data = JSON.parse(x.responseText); } catch { /* empty body */ }
      if (x.status >= 200 && x.status < 300) return resolve(data as R);
      if (x.status === 401 && s) window.dispatchEvent(new CustomEvent("kycbot:expired", { detail: s.token }));
      reject(new ApiError(x.status, detail((data as { detail?: unknown } | null)?.detail)));
    };
    x.send(body);
  });
}

export const DIRECT_MAX = 4 * 1024 * 1024;
export const SIGNED_MAX = 10 * 1024 * 1024;

export const api = {
  ping: () => req<unknown>("/api/health", null),
  config: () => req<AuthConfig>("/api/auth/config", null),
  googleStart: (b: { role: Role; organization: string; invite_code: string }) => req<{ url: string }>("/api/auth/google/start", null, { ...json(b), headers: { "Content-Type": "application/json", ...CSRF } }),
  register: (b: RegisterBody) => req<AuthStep>("/api/auth/register", null, json(b)),
  login: (email: string, password: string) => req<AuthStep>("/api/auth/login", null, json({ email, password })),
  verify: (challenge: string, code: string) => req<AuthStep>("/api/auth/verify-otp", null, json({ challenge, code })),
  resend: (challenge: string) => req<{ sent: boolean }>("/api/auth/resend-otp", null, json({ challenge })),
  profile: (s: T) => req<User>("/api/auth/profile", s),
  refresh: refreshSession,
  logout: async (s: T | null) => { try { await fetch(`${BASE}/api/auth/logout`, { method: "POST", headers: { ...CSRF, ...(s ? { Authorization: `Bearer ${s.token}` } : {}) }, credentials: "same-origin", keepalive: true }); } catch { /* the cookie also expires on its own */ } },
  updateProfile: (s: T, b: { full_name: string; organization: string; phone: string }) => req<User>("/api/auth/profile", s, send("PUT", b)),
  changePassword: (s: T, current_password: string, new_password: string) => req<unknown>("/api/auth/change-password", s, json({ current_password, new_password })),
  totpSetup: (s: T) => req<Enrolment>("/api/auth/2fa/setup", s, { method: "POST" }),
  totpToggle: (s: T, enable: boolean, code: string, password = "") => req<unknown>("/api/auth/2fa/toggle", s, json({ enable, code, password })),

  appCreate: (s: T, business_name: string, journey_type: string) => req<App>("/api/applications", s, json({ business_name, journey_type })),
  appList: (s: T, signal?: AbortSignal) => req<App[]>("/api/applications", s, sig(signal)),
  appOwner: (s: T, id: string, signal?: AbortSignal) => req<OwnerApp>(`/api/applications/${id}`, s, sig(signal)),
  appOfficer: (s: T, id: string, signal?: AbortSignal) => req<OfficerApp>(`/api/applications/${id}`, s, sig(signal)),
  /** Authorised, audited original (ADR-0020). Returns bytes; the caller owns the object URL. */
  ownDocFile: async (s: T, id: string, docId: string) => { const r = await raw(`/api/applications/${id}/documents/${docId}/content?download=true`, s, sig()); return r.blob(); },
  docFile: async (s: T, id: string, docId: string, signal?: AbortSignal) => { const r = await raw(`/api/officer/applications/${id}/documents/${docId}/content`, s, sig(signal)); return { blob: await r.blob(), type: (r.headers.get("content-type") ?? "").split(";")[0] }; },
  appDeleteDoc: (s: T, docId: string) => req<unknown>(`/api/documents/${docId}`, s, del()),
  appAnalyze: (s: T, id: string) => req<unknown>(`/api/applications/${id}/analyze`, s, { method: "POST" }),
  /** Direct upload (to 4 MB) or the signed private-storage upload (to 10 MB). */
  appUpload: async (s: T, id: string, f: File, onProgress: (pct: number) => void): Promise<DocRow> => {
    if (f.size <= DIRECT_MAX) {
      const fd = new FormData(); fd.append("file", f);
      return xhr<DocRow>("POST", `${BASE}/api/applications/${id}/documents`, s, fd, onProgress);
    }
    const g = await req<{ doc_id: string; filename: string; upload_url: string }>(`/api/applications/${id}/documents/upload-url`, s, json({ filename: f.name, size_bytes: f.size, content_type: f.type || null }));
    const fd = new FormData(); fd.append("cacheControl", "3600"); fd.append("", f);
    await xhr<unknown>("PUT", g.upload_url, null, fd, onProgress);
    return req<DocRow>(`/api/applications/${id}/documents/complete`, s, json({ doc_id: g.doc_id, filename: g.filename }));
  },
  chatLog: (s: T, id: string) => req<Msg[]>(`/api/applications/${id}/chat`, s),
  chatSend: (s: T, id: string, message: string, escalate = false) => req<ChatOut>(`/api/applications/${id}/chat`, s, json({ message, escalate })),
  draftEdit: (s: T, id: string, mid: string, body: string) => req<Msg>(`/api/applications/${id}/chat/${mid}`, s, send("PUT", { body })),
  draftSend: (s: T, id: string, mid: string) => req<Msg>(`/api/applications/${id}/chat/${mid}/send`, s, { method: "POST" }),

  override: (s: T, id: string, b: { source_file: string; line: number; field: string; officer_value: string; reason: string }) => req<unknown>(`/api/officer/applications/${id}/override`, s, json(b)),
  decide: (s: T, id: string, decision: string, reason: string) => req<unknown>(`/api/officer/applications/${id}/decision`, s, json({ decision, reason })),
  snippet: (s: T, id: string, source_file: string, line: number) => req<Snippet>(`/api/officer/applications/${id}/snippet?${new URLSearchParams({ source_file, line: String(line) })}`, s),
  forecast: (s: T, id: string) => req<Forecast>(`/api/officer/applications/${id}/forecast`, s),
  safety: (s: T, id: string) => req<Safety>(`/api/officer/applications/${id}/safety`, s),
  mcpInvoke: (s: T, tool: string, args: Record<string, unknown>) => req<{ blocked: boolean; tool: string; reason?: string; gate?: string; result?: unknown }>("/api/officer/mcp/invoke", s, json({ tool, args })),
  mcpTraces: (s: T, application_id?: string) => req<Trace[]>(`/api/officer/mcp/traces${application_id ? `?application_id=${application_id}` : ""}`, s),

  invites: (s: T) => req<Invite[]>("/api/manager/invite-codes", s),
  inviteCreate: (s: T, branch: string, staff_level: string, days: number) => req<Invite>("/api/manager/invite-codes", s, json({ branch, staff_level, days })),
  inviteRevoke: (s: T, code: string) => req<unknown>(`/api/manager/invite-codes/${code}`, s, del()),
  staff: (s: T) => req<User[]>("/api/manager/staff", s),
  staffUpdate: (s: T, id: string, b: { staff_level?: string; is_active?: boolean }) => req<User>(`/api/manager/staff/${id}`, s, send("PATCH", b)),
  assign: (s: T, id: string, branch: string | null, officer_id: string | null) => req<App>(`/api/manager/applications/${id}/assign`, s, json({ branch, officer_id })),
  system: (s: T) => req<SystemInfo>("/api/manager/system", s),
  systemSet: (s: T, b: { ai_mode?: "sample" | "live"; chat_enabled?: boolean }) => req<unknown>("/api/manager/system", s, send("PUT", b)),
  audit: (s: T) => req<{ entries: AuditRow[]; chain: Chain }>("/api/manager/audit", s),

  processing: (s: T, id: string) => req<{ documents: ProcessingDoc[] }>(`/api/applications/${id}/processing`, s),
  aiView: (s: T, id: string) => req<AiView>(`/api/officer/applications/${id}/ai`, s),
  aiCorrect: (s: T, id: string, b: { document_id: string; evidence_id: string; corrected_value: string; reason: string }) => req<unknown>(`/api/officer/applications/${id}/ai/corrections`, s, json(b)),
  aiRerun: (s: T, id: string) => req<{ requeued: number }>(`/api/officer/applications/${id}/ai/rerun`, s, { method: "POST" }),
  pipeline: (s: T) => req<PipelineHealth>("/api/manager/pipeline", s),
};
