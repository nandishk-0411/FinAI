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

export type App = {
  id: string; business_name: string; journey_type: string; assigned_branch: string | null; assigned_officer_id: string | null;
  status: string; created_at: string; updated_at: string; documents: number;
};
export type Msg = { id: string; audience: string; sender_role: string; /** A case update, not an answer to a question. */ automatic?: boolean; body: string; is_draft: boolean; escalated_to_officer: boolean; citations: unknown[]; created_at: string };
export type ChatOut = { message: Msg; reply: Msg | null; draft?: Msg; escalated?: boolean };
export type Invite = { code: string; branch: string | null; staff_level: string; expires_at: string | null; state: string; created_at: string };
export type AuditRow = { id: number; actor_role: string | null; action: string; target_id: string | null; details: Record<string, unknown>; entry_hash: string; created_at: string };
export type Chain = { ok: boolean; entries: number; first_bad_id: number | null };
export type Enrolment = { secret: string; otpauth_uri: string; qr: string };
export type RegisterBody = { full_name: string; email: string; password: string; account_type: Role; organization: string; phone?: string; invite_code?: string };
export type SystemInfo = { ai_mode: "sample" | "live"; live_available: boolean; chat_enabled: boolean; usage: { documents: number; bytes: number; storage: { backend: string }; bucket: string | null } };

// ---- agentic case views (docs/api-agentic-views.md) -----------------------------------------
export type StageName = "Received" | "Queued" | "Reading" | "Checking" | "Investigation" | "Additional Documents Required" | "Officer Review" | "Completed";
export type StageInfo = { stage: string; slug: string; index: number; of: number; message: string };
export type AiMode = "model" | "deterministic" | "sample" | "unavailable" | "human_review_required" | "local" | "live";
export type OwnerListItem = { application_id: string; business_name: string; stage: string; stage_slug: string; progress_percent: number; documents: number; outstanding_requirements: number; assigned_officer: string | null; created_at: string; updated_at: string };
export type CheckStatus = { code: "waiting" | "reading" | "readable_consistent" | "team_review" | "clearer_copy" | "replace_required" | string; label: string; detail: string };
export type DocHistory = { version: number; filename: string; uploaded_at: string; replaced_at: string | null; current?: boolean };
export type OwnerDoc = {
  document_id: string; filename: string; document_type: string | null; type_label: string; version: number; uploaded_at: string; size_bytes: number;
  status: CheckStatus; verification: string; final_decision: string; needs_replacement: boolean; can_replace: boolean; failure_reason: string | null; history: DocHistory[];
};
export type Outstanding = { kind: "replace_document" | "provide_document" | "rescan_requested" | string; document_id: string | null; message: string; blocking: boolean };
export type FinalSummary = { available: boolean; message: string; outcome?: string; next_steps?: string; recorded_at?: string; reviewed_by?: string; note?: string; documents_reviewed?: { document_id: string; filename: string; check_outcome: string; verification: string }[] };
export type OwnerOverview = {
  application_id: string; business_name: string; stage: string; stage_slug: string; progress_percent: number; journey_type: string;
  stage_detail: StageInfo; stages: { name: string; reached: boolean }[]; assigned_officer: string | null;
  documents_detail: OwnerDoc[];
  progress_summary: { text: string; mode: AiMode; provider?: string; model?: string; note: string | null };
  outstanding: Outstanding[]; replacement_history: { filename: string; replaced_at: string; replacement_document_id: string }[];
  final_summary: FinalSummary; timeline: { stage: string; detail: string; at: string; document_id: string | null }[]; pipeline_version?: string; note?: string;
};
export type ReplaceOut = { replaced_document_id: string; document_id: string; filename: string; stage: StageInfo; message: string };
export type Notice = { id: string; application_id: string | null; kind: string; body: string; created_at: string; read_at: string | null };

export type Workload = { assigned_total: number; open: number; pending_review: number; exceptions: number; awaiting_customer: number; completed: number; unassigned_waiting_in_system: number; active_officers: number };
export type InboxItem = { application_id: string; business_name: string; stage: string; status: string; documents: number; exceptions: number; needs_replacement: number; awaiting_customer: boolean; pending_review: boolean; decided: boolean; last_decision: string | null; ai_status: string | null; submitted_at: string; updated_at: string };
export type Inbox = { officer: { display_name: string; staff_level: string | null; branch: string | null }; workload: Workload; pending_reviews: InboxItem[]; exceptions: InboxItem[]; cases: InboxItem[] };
export type Finding = { kind: string; status: string; detail: string; evidence: string[] };
export type PageRead = { page: number; method: string; mean_confidence: number | null; quality: string; languages: string[] };
export type CaseDoc = {
  document_id: string; filename: string; mime_type: string; type: string | null; version: number; uploaded_at: string; sha256: string; stage: string;
  check_outcome: CheckStatus; verification: string;
  reading: { status: string | null; pages: PageRead[]; reasons: string[]; warnings: string[] };
  findings: Finding[]; job: { status: string; stage: string; attempts: number; failure_code: string | null } | null; masked_view_url: string;
  previous_versions: { version: number; document_id: string; filename: string; sha256: string; type: string | null; uploaded_at: string; replaced_at: string | null }[];
};
export type EvidenceRef = { evidence_id: string; document_id: string; doc_type: string | null; version: number; field: string; value: string; page: number; line: number | null; method: string; reading_uncertainty: number; verification: string; suspected_injection: boolean };
export type CaseMsg = { id: string; audience: string; sender_role: string; body: string; is_draft: boolean; created_at: string };
export type CaseCheck = { id: string; kind: string; status: string; detail: string; evidence_ids: string[]; synthetic: boolean };
export type AiBrief = {
  business?: { name: string; journey: string; entity_type: string };
  investigator?: { summary: string; findings: { statement: string; evidence: string[]; verification: string; severity: string }[]; recommended_next_action: string; uncertainty: string; uncertainty_notes: string } | null;
  discrepancies?: string[]; missing_evidence?: string[]; follow_up_questions?: string[]; note?: string;
  model?: { mode: string; provider: string; model: string };
};
export type CasePartnerView = {
  mode: string; written_by: string | null; prepared_at: string | null; officer_questions: string[]; note: string;
  earlier_visits: { visit: string; at: string; outcome: string; reason: string; findings: string[] }[];
  seen_before: { topic: string; now: string; before: string; visit: string }[];
};
export type Workspace = {
  case_partner: CasePartnerView;
  application: { id: string; business_name: string; journey_type: string; status: string; submitted_at: string; updated_at: string; assigned_officer: string | null };
  stage: StageInfo; flags: { exceptions: number; needs_replacement: number; failed_jobs: number };
  approval: { evidence_version: string; can_approve: boolean; needs_justification: boolean; blockers: { code: string; severity: "hard" | "exception"; text: string }[] };
  documents: CaseDoc[]; ai_brief: AiBrief | null; ai_status: { status: string; mode: string; provider: string; model: string; notice: string | null } | null;
  checks: CaseCheck[]; exceptions: CaseCheck[]; missing_document_types: string[]; evidence_references: EvidenceRef[];
  replacement_requests: { decision: string; reason: string; by: string; at: string }[];
  document_replacement_requests?: { document_id: string; filename: string; reason: string; requested_by: string; at: string; status: "pending" | "replaced" }[];
  replacement_history: { old_document_id: string; new_document_id: string; old_filename: string; replaced_at: string }[];
  customer_communication: CaseMsg[]; customer_drafts: CaseMsg[];
  decision: { outcome: string; at: string; by: string | null } | null;
  corrections: { document_id: string; field_name: string; corrected_value: string; reason: string; created_at: string }[]; jobs: { id: string; document_id: string; stage: string; status: string; attempts: number; max_attempts: number; failure_code: string | null }[];
  pipeline_version: string; human_review_required: boolean; original_access?: string;
};
export type Citation = { evidence_id: string; document_id: string; type: string | null; page: number; field: string | null; text: string };
export type CopilotMode = "model" | "deterministic" | "sample" | "unavailable";
export type CopilotReply = {
  id: string; question_id: string; answer: string; citations: Citation[]; record_sources: string[]; insufficient_evidence: boolean;
  mode: CopilotMode; provider: string; model: string; note: string | null; tools_used: string[]; flags: string[]; draft_id: string | null; human_review_required: boolean;
};
export type CopilotMsg = { id: string; role: "officer" | "assistant"; body: string; citations: Citation[]; tools: string[]; mode: CopilotMode | null; provider: string | null; model: string | null; flags: string[]; created_at: string };
export type Availability = { officer_id: string; availability: "available" | "busy" | "away"; max_open_cases: number; open: number; weighted: number };
export type MaskedDoc = { blob: Blob; type: string; withheld: number[] };

// ---- manager operations (docs/api-agentic-backend.md) ----------------------------------------
export type OpsOfficer = { officer_id: string; display_name: string; staff_level: string; branch: string | null; active: boolean; availability: "available" | "busy" | "away"; open_cases: number; weighted_load: number; max_open_cases: number; capacity_left: number; last_assigned_at: string | null };
export type Modes = Record<"model" | "deterministic" | "sample" | "unavailable" | "human_review_required", number>;
export type OpsException = { type: string; application_id: string; code: string | null; stage: string | null; at: string };
export type OpsOverview = {
  generated_at: string;
  cases: { total: number; completed: number; pending: number; by_status: Record<string, number>; pending_assignment: number };
  jobs: { by_status: Record<string, number>; retries: number; expired_leases: number; in_flight_by_stage: Record<string, number>; processing_seconds: { count: number; p50: number | null; p95: number | null; max: number | null } };
  supervisor: { runs_by_status: Record<string, number>; actions_by_mode: Modes; succeeded_actions_by_type: Record<string, number>; model_fallbacks: Record<string, number>; model_proposals_rejected: Record<string, number>; failed_actions: number };
  officers: OpsOfficer[];
  assignments: { by_kind: Record<string, number>; auto_by_mode: Record<string, number>; recent: { application_id: string; kind: string; previous_officer_id: string | null; new_officer_id: string | null; mode: string | null; reason: string | null; actor_role: string; at: string }[] };
  exceptions: OpsException[];
  workers: { workers: { worker_id: string; alive: boolean; last_seen: string; ocr_engine: string; ai_mode: string; jobs_done: number }[]; alive: number; ocr_engines: string[]; ai_modes: string[]; pipeline_version: string };
  evaluation: { status: "available" | "not_run"; note?: string; results?: unknown };
  assignment_policy: Record<string, unknown>;
  recent_audit: { id: number; action: string; target: string | null; actor_role: string | null; details: Record<string, unknown>; at: string }[];
};
export type OpsJob = { id: string; application_id: string; document_id: string | null; stage: string; status: string; attempts: number; max_attempts: number; failure_code: string | null; created_at: string; updated_at: string; completed_at: string | null };
export type OpsRun = { id: string; application_id: string; status: string; trigger: string | null; iteration: number; max_iterations: number; retries_used: number; retry_budget: number; stop_reason: string | null; updated_at?: string };
export type OpsDecision = { application_id: string; seq: number; decision: string; reason: string; decided_by: string; assigned_officer: string | null; decided_by_assigned_officer: boolean; recorded_at: string };
export type RoleMigration = { id: string; user_id: string; user_name: string; legacy_role: string; proposed_role: string; status: "pending" | "approved" | "rejected"; approver_id: string | null; reason: string | null; created_at: string; decided_at: string | null };
export type CaseAgentic = {
  application_id: string; stage: { key: string; label: string };
  supervisor?: { run: OpsRun | null; actions: { seq: number; action: string; target: string | null; mode: string; fallback_reason: string | null; status: string; explanation: string; created_at: string }[]; rejected_proposals: unknown[] };
  assignment?: { state: string; officer: { display_name: string } | null; mode: string | null };
};

export type CasePartner = { visit_comparison: Record<string, string>[]; shifting_explanations: string[]; strengths: string[]; concerns: string[]; officer_questions: string[]; owner_checklist: string[]; decider: string; memory_chunks_used: number };
export type FairIssue = { issue_id: string; kind: string; summary: string; citations: string[]; worrying: { text: string; citations: string[] }; everyday: { text: string; citations: string[] }[]; settlement_document: string };
/** Stored results of the case specialists. Reading them starts nothing. */
export type Specialists = { investigator: { decider: string; issues: FairIssue[]; can_approve: boolean } | null; case_partner: CasePartner | null };
export type GateTrace = { id: string; caller: string; tool_name: string; gate_1_result: string; gate_2_result: string; status: string; output_preview: string; duration_ms: number; created_at: string };
export type Safety = { vault: { kind: string; bucket: string | null }; history: AuditRow[]; chain: Chain; ai_mode: string };
export type MemoryChunk = { id: string; visit_label: string; source_type: string; text: string; score: number };
export type OwnerReport = {
  report_id: string; version: number; status: string; generated_at: string; note: string;
  application: { id: string; business_name: string; submitted_at: string; stage: StageInfo; assigned_officer: string | null };
  documents: { document_id: string; filename: string; version: number; uploaded_at: string; check_outcome: CheckStatus; verification: string }[];
  outstanding_requirements: Outstanding[]; summary: { text: string; mode: string }; final_summary: FinalSummary;
};
export type OfficerReport = {
  report_id: string; version: number; status: string; note: string;
  application: { id: string; business_name: string; stage: string; submitted_at: string }; assigned_officer: { display_name: string; branch: string | null } | null;
  documents: { document_id: string; filename: string; type: string | null; version: number; check_outcome: CheckStatus; verification: string }[];
  verification: { externally_verified: boolean; sources: { source: string; performed: boolean; proves: string }[] };
  issues: { unresolved: { kind: string; detail: string }[]; resolved: { kind: string; detail: string }[] };
  decision_history: { outcome: string; reason: string; by: string | null; at: string }[];
  narrative: { text: string; mode?: string } | string | null;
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

/** Sends a file straight to private storage: the hosting platform refuses request bodies over about 4 MB. */
async function toStorage(s: T, id: string, f: File, onProgress: (pct: number) => void) {
  const g = await req<{ doc_id: string; filename: string; upload_url: string }>(`/api/applications/${id}/documents/upload-url`, s, json({ filename: f.name, size_bytes: f.size, content_type: f.type || null }));
  const fd = new FormData(); fd.append("cacheControl", "3600"); fd.append("", f);
  await xhr<unknown>("PUT", g.upload_url, null, fd, onProgress);
  return { doc_id: g.doc_id, filename: g.filename };
}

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

  appCreate: (s: T, business_name: string, entity_type: string) => req<App>("/api/applications", s, json({ business_name, journey_type: "full_onboarding", entity_type })),
  appList: (s: T, signal?: AbortSignal) => req<App[]>("/api/applications", s, sig(signal)),
  appDeleteDoc: (s: T, docId: string) => req<unknown>(`/api/documents/${docId}`, s, del()),
  /** Refreshes the case-level readiness checks after files change (the same call the owner journey always made). */
  appAnalyze: (s: T, id: string) => req<unknown>(`/api/applications/${id}/analyze`, s, { method: "POST" }),
  /** Direct upload (to 4 MB) or the signed private-storage upload (to 10 MB). */
  appUpload: async (s: T, id: string, f: File, onProgress: (pct: number) => void): Promise<{ id: string }> => {
    if (f.size <= DIRECT_MAX) {
      const fd = new FormData(); fd.append("file", f);
      return xhr<{ id: string }>("POST", `${BASE}/api/applications/${id}/documents`, s, fd, onProgress);
    }
    return req<{ id: string }>(`/api/applications/${id}/documents/complete`, s, json(await toStorage(s, id, f, onProgress)));
  },
  draftEdit: (s: T, id: string, mid: string, body: string) => req<Msg>(`/api/applications/${id}/chat/${mid}`, s, send("PUT", { body })),
  draftSend: (s: T, id: string, mid: string) => req<Msg>(`/api/applications/${id}/chat/${mid}/send`, s, { method: "POST" }),
  decide: (s: T, id: string, decision: "APPROVE" | "REQUEST_RESCAN" | "ESCALATE_HARD_FAIL", reason: string, review?: { evidence_version: string; acknowledged: string[] }) => req<{ recorded: string }>(`/api/officer/applications/${id}/decision`, s, json({ decision, reason, ...review })),
  agentic: (s: T, id: string, signal?: AbortSignal) => req<CaseAgentic>(`/api/applications/${id}/agentic`, s, sig(signal)),

  // owner
  ownerList: (s: T, signal?: AbortSignal) => req<OwnerListItem[]>("/api/owner/applications", s, sig(signal)),
  ownerOverview: (s: T, id: string, signal?: AbortSignal) => req<OwnerOverview>(`/api/owner/applications/${id}/overview`, s, sig(signal)),
  ownerSummary: (s: T, id: string) => req<FinalSummary>(`/api/owner/applications/${id}/summary`, s),
  ownerReplace: async (s: T, id: string, docId: string, f: File, onProgress: (pct: number) => void) => {
    if (f.size > DIRECT_MAX) {
      const g = await toStorage(s, id, f, onProgress);
      return req<ReplaceOut>(`/api/owner/applications/${id}/documents/${docId}/replace-uploaded`, s, json(g));
    }
    const fd = new FormData(); fd.append("file", f);
    return xhr<ReplaceOut>("POST", `${BASE}/api/owner/applications/${id}/documents/${docId}/replace`, s, fd, onProgress);
  },
  ownerReport: (s: T, id: string) => req<OwnerReport>(`/api/owner/applications/${id}/report`, s),
  /** The owner's own stored file. Staff see only the masked copy. */
  ownerFile: async (s: T, id: string, docId: string) => (await raw(`/api/applications/${id}/documents/${docId}/content`, s)).blob(),
  ownerChatLog: (s: T, id: string) => req<Msg[]>(`/api/owner/applications/${id}/chat`, s),
  ownerChat: (s: T, id: string, message: string) => req<ChatOut>(`/api/owner/applications/${id}/chat`, s, json({ message })),
  notices: (s: T, signal?: AbortSignal) => req<{ notifications: Notice[]; unread: number }>("/api/notifications", s, sig(signal)),
  noticeRead: (s: T, id: string) => req<{ read: boolean }>(`/api/notifications/${id}/read`, s, { method: "POST" }),

  // officer
  inbox: (s: T, signal?: AbortSignal) => req<Inbox>("/api/officer/inbox", s, sig(signal)),
  workspace: (s: T, id: string, signal?: AbortSignal) => req<Workspace>(`/api/officer/cases/${id}/workspace`, s, sig(signal)),
  /** Server-generated redacted derivative. The original file is never fetched here. */
  requestReplacement: (s: T, id: string, docId: string, reason: string) => req<{ duplicate?: boolean }>(`/api/officer/cases/${id}/documents/${docId}/request-replacement`, s, json({ reason })),
  masked: async (s: T, id: string, docId: string, signal?: AbortSignal): Promise<MaskedDoc> => {
    const r = await raw(`/api/officer/cases/${id}/documents/${docId}/masked`, s, sig(signal));
    const w = (r.headers.get("x-withheld-pages") ?? "").split(",").map((x) => Number(x.trim())).filter((n) => Number.isFinite(n) && n > 0);
    return { blob: await r.blob(), type: (r.headers.get("content-type") ?? "").split(";")[0], withheld: w };
  },
  copilot: (s: T, id: string, message: string) => req<CopilotReply>(`/api/officer/cases/${id}/copilot`, s, json({ message })),
  copilotLog: (s: T, id: string) => req<{ application_id: string; messages: CopilotMsg[] }>(`/api/officer/cases/${id}/copilot`, s),
  availability: (s: T) => req<Availability>("/api/officer/availability", s),
  setAvailability: (s: T, availability: Availability["availability"]) => req<Availability>("/api/officer/availability", s, send("PATCH", { availability })),

  specialists: (s: T, id: string) => req<Specialists>(`/api/applications/${id}`, s),
  safety: (s: T, id: string) => req<Safety>(`/api/officer/applications/${id}/safety`, s),
  gateTraces: (s: T, id: string) => req<GateTrace[]>(`/api/officer/mcp/traces?application_id=${encodeURIComponent(id)}`, s),
  /** Searches this business's masked case memory through the same safety gates the specialists use. */
  memorySearch: (s: T, id: string, query: string) => req<{ blocked: true; reason: string } | { blocked: false; result: { chunks: MemoryChunk[] } }>("/api/officer/mcp/invoke", s, json({ tool: "search_case_memory", args: { application_id: id, query, k: 6 } })),
  reportFile: async (s: T, id: string, who: "owner" | "officer") => (await raw(who === "owner" ? `/api/owner/applications/${id}/report/download` : `/api/officer/cases/${id}/report/download`, s)).blob(),
  correctValue: (s: T, id: string, document_id: string, evidence_id: string, field_name: string, corrected_value: string, reason: string) => req<{ ok: boolean; duplicate: boolean; applies_to_checks: boolean; note: string }>(`/api/officer/applications/${id}/ai/corrections`, s, json({ document_id, evidence_id, field_name, corrected_value, reason })),
  officerReport: (s: T, id: string) => req<OfficerReport>(`/api/officer/cases/${id}/report`, s),

  // manager
  invites: (s: T) => req<Invite[]>("/api/manager/invite-codes", s),
  /** One officer role: every new officer gets the unified officer permission set. */
  inviteCreate: (s: T, branch: string, days: number) => req<Invite>("/api/manager/invite-codes", s, json({ branch, staff_level: "credit_officer", days })),
  inviteRevoke: (s: T, code: string) => req<unknown>(`/api/manager/invite-codes/${code}`, s, del()),
  staff: (s: T) => req<User[]>("/api/manager/staff", s),
  staffUpdate: (s: T, id: string, b: { is_active?: boolean }) => req<User>(`/api/manager/staff/${id}`, s, send("PATCH", b)),
  system: (s: T) => req<SystemInfo>("/api/manager/system", s),
  systemSet: (s: T, b: { ai_mode?: "sample" | "live"; chat_enabled?: boolean }) => req<unknown>("/api/manager/system", s, send("PUT", b)),
  audit: (s: T) => req<{ entries: AuditRow[]; chain: Chain }>("/api/manager/audit", s),
  opsOverview: (s: T, signal?: AbortSignal) => req<OpsOverview>("/api/manager/ops/overview", s, sig(signal)),
  opsJobs: (s: T, status = "", limit = 50) => req<{ jobs: OpsJob[] }>(`/api/manager/ops/jobs?${new URLSearchParams({ status, limit: String(limit) })}`, s),
  opsRuns: (s: T, status = "", limit = 50) => req<{ runs: OpsRun[] }>(`/api/manager/ops/supervisor/runs?${new URLSearchParams({ status, limit: String(limit) })}`, s),
  opsTick: (s: T) => req<{ runs_with_actions: number; pending_assignments_assigned: number }>("/api/manager/ops/supervisor/tick", s, { method: "POST" }),
  opsAvailability: (s: T, officerId: string, availability: OpsOfficer["availability"], max_open_cases?: number) =>
    req<Availability>(`/api/manager/ops/officers/${officerId}/availability`, s, send("PATCH", { availability, ...(max_open_cases ? { max_open_cases } : {}) })),
  opsRetryAssignments: (s: T) => req<{ assigned: number }>("/api/manager/ops/assignments/retry", s, { method: "POST" }),
  opsReassign: (s: T, appId: string, officer_id: string, reason: string) => req<{ application_id: string; previous_officer_id: string | null; new_officer_id: string }>(`/api/manager/ops/applications/${appId}/reassign`, s, json({ officer_id, reason })),
  opsRecOverride: (s: T, appId: string, agent: "supervisor" | "investigator" | "case_partner", value: string, reason: string) => req<{ id: string; application_id: string; agent: string }>(`/api/manager/ops/applications/${appId}/recommendation-override`, s, json({ agent, value, reason })),
  opsDecisions: (s: T, limit = 50) => req<{ decisions: OpsDecision[] }>(`/api/manager/ops/decisions?limit=${limit}`, s),
  opsAudit: (s: T, limit = 40) => req<{ entries: { id: number; action: string; target: string | null; actor_role: string | null; details: Record<string, unknown>; at: string }[]; chain: { ok: boolean } }>(`/api/manager/ops/audit?limit=${limit}`, s),
  opsMigrations: (s: T) => req<{ roles: { role: string; label: string }[]; migrations: RoleMigration[] }>("/api/manager/ops/role-migrations", s),
  opsMigrationPlan: (s: T) => req<{ created: unknown[]; migrations: RoleMigration[] }>("/api/manager/ops/role-migrations/plan", s, { method: "POST" }),
  opsMigrationDecide: (s: T, id: string, approve: boolean, reason: string) => req<{ id: string; status: string }>(`/api/manager/ops/role-migrations/${id}/decide`, s, json({ approve, reason })),
};
