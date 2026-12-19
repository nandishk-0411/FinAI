// Same-origin by default: Vite proxies /api to FastAPI. Set VITE_API only for a split deployment.
export const BASE: string = import.meta.env.VITE_API ?? "";

export type Role = "owner" | "officer" | "manager";
export type User = {
  id: string; email: string; full_name: string; role: Role; organization: string; phone: string | null;
  email_verified: boolean; totp_enabled: boolean; member_since: string; packets_uploaded?: number;
  staff_level?: string | null; branch?: string | null; is_active?: boolean;
};
export type Session = { token: string; user: User };
export type AuthStep =
  | { step: "ok"; token: string; user: User }
  | { step: "email_otp" | "totp"; challenge: string; dev_note?: string | null };
export type AuthConfig = { demo_mode: boolean; email_otp: boolean; officer_registration: boolean; otp_dev_note: string | null; banner: string };

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}
export class OfflineError extends Error {
  constructor() {
    super("The KYCBOT service is not reachable.");
  }
}

function detail(d: unknown): string {
  if (typeof d === "string") return d;
  // FastAPI validation errors arrive as a list of {loc, msg}
  if (Array.isArray(d) && d[0]?.msg) return `${String(d[0].loc?.slice(-1)[0] ?? "Field")}: ${d[0].msg}`;
  return "Request could not be completed.";
}

async function raw(path: string, s: Pick<Session, "token"> | null, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  if (s) headers.set("Authorization", `Bearer ${s.token}`);
  let r: Response;
  try {
    r = await fetch(BASE + path, { ...init, headers }); // FormData: the browser sets the multipart boundary
  } catch {
    throw new OfflineError();
  }
  if (!r.ok) {
    let msg = r.statusText || `Error ${r.status}`;
    try { msg = detail((await r.json()).detail); } catch { /* non-JSON error body */ }
    if (r.status === 401 && s) window.dispatchEvent(new Event("kycbot:expired"));
    throw new ApiError(r.status, msg);
  }
  return r;
}
const req = async <T,>(path: string, s: Pick<Session, "token"> | null, init: RequestInit = {}) =>
  (await raw(path, s, init)).json() as Promise<T>;
const send = (method: string, body: unknown): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});
const json = (body: unknown) => send("POST", body);

export type Cite = { source_file: string; page: number; line?: number | null; json_pointer?: string | null };
export type Field = { value: string | string[] | null; status: string; citation: Cite | null };
export type Doc = {
  type: string; source_file: string; status: string;
  pages: { page: number; status: string; flags: string[] }[];
  fields: Record<string, Field>;
};
export type Finding = { id: string; rule_id: string; status: string; message: string; citations: Cite[]; details: Record<string, string> };
export type Claim = { text: string; refs: string[]; citations: Cite[] };
export type Summary = { packet_id: string; name: string; owner: string; overall: string; packet_status: string; latest_decision: string | null };
export type OfficerView = Summary & {
  evaluation_date: string;
  pii_log: { counts: Record<string, number>; pre_masked: number };
  documents: Doc[];
  skipped_files: { source_file: string; reason: string }[];
  ledger: { findings: Finding[] };
  case_brief: {
    overall: string; hard_fail_ids: string[]; reconciliation: Finding[]; officer_brief: Claim[];
    client_checklist: { message: string; items: Claim[] }; flagged_claims: { text: string; reason: string }[];
  };
  decisions: { seq: number; decision: string; reason: string; officer: string; recorded_at: string }[];
};
export type Snippet = { source_file: string; page: number; line: number; excerpt: { n: number; text: string; cited: boolean }[]; note: string };
export type ForecastPoint = { month: string; actual: number; expected: number | null; lo: number | null; hi: number | null; band: number | null; deviation_pct: number | null; outside_pct: number | null; flag: string | null; phase: "history" | "review" };
export type Forecast = { packet_id: string; method: string; method_label: string; band: string; unit: string; points: ForecastPoint[]; flagged_months: string[]; note: string };
export type ClientView = {
  packet_id: string; status: "UNDER_REVIEW" | "ACTION_NEEDED" | "APPROVED";
  tracker: { step: string; done: boolean }[]; message: string; actions: string[]; banner: string;
  created_at: string; files: string[];
};
export type Enrolment = { secret: string; otpauth_uri: string; qr: string };
export type RegisterBody = {
  full_name: string; email: string; password: string; account_type: Role; organization: string;
  phone?: string; invite_code?: string;
};

export type App = { id: string; business_name: string; journey_type: string; assigned_branch: string | null; assigned_officer_id: string | null; status: string; created_at: string; updated_at: string; documents: number };
export type DocRow = { id: string; original_filename: string; mime_type: string; size_bytes: number; sha256: string; created_at: string };
export type Check = { id: string; kind: string; status: string; detail: string; source_file: string | null; line: number | null };
export type Fact = { value: string; sure: boolean; injection: boolean; source_file: string; line: number };
export type Expl = { text: string; citations: string[] };
export type Issue = { issue_id: string; kind: string; summary: string; citations: string[]; worrying: Expl; everyday: Expl[]; settlement_document: string };
export type Flag = { kind: "choice" | "score" | "noul"; key: string; picked?: string; value?: number; reason?: string; note?: string };
export type Partner = {
  visit_comparison: { topic: string; by_visit: Record<string, string>; shifted: boolean }[];
  shifting_explanations: string[]; strengths: string[]; concerns: string[]; officer_questions: string[]; owner_checklist: string[]; decider: string;
};
export type OfficerApp = {
  application: App; application_id: string; status: string; business_name: string;
  smart: { overall: string; checks: Check[] } | null;
  facts: { fields: Record<string, Fact> } | null;
  investigator: { decider: string; flags: Flag[]; issues: Issue[]; rejected: { issue: string; why: string }[] } | null;
  case_partner: Partner | null;
  overrides: { field: string; source_file: string; line: number; reason: string; at: string }[];
  documents: string[];
};
export type OwnerApp = { application: App; documents: DocRow[]; checklist: string[]; reviewed: boolean };
export type Msg = { id: string; audience: string; sender_role: string; body: string; is_draft: boolean; escalated_to_officer: boolean; citations: string[]; created_at: string };
export type ChatOut = { message: Msg; reply: Msg | null; draft?: Msg; escalated?: boolean };
export type Trace = { id: string; application_id: string | null; caller: string; tool_name: string; inputs: Record<string, unknown>; gate_1_result: string; gate_2_result: string; status: string; output_preview: string; duration_ms: number; created_at: string };
export type Invite = { code: string; branch: string | null; staff_level: string; expires_at: string | null; state: string; created_at: string };
export type AuditRow = { id: number; actor_role: string | null; action: string; target_id: string | null; details: Record<string, unknown>; entry_hash: string; created_at: string };

const del = (): RequestInit => ({ method: "DELETE" });
export const api = {
  appCreate: (s: Session, business_name: string, journey_type: string) => req<App>("/api/applications", s, json({ business_name, journey_type })),
  appList: (s: Session) => req<App[]>("/api/applications", s),
  appOwner: (s: Session, id: string) => req<OwnerApp>(`/api/applications/${id}`, s),
  appOfficer: (s: Session, id: string) => req<OfficerApp>(`/api/applications/${id}`, s),
  appUpload: (s: Session, id: string, f: File) => { const fd = new FormData(); fd.append("file", f); return req<DocRow>(`/api/applications/${id}/documents`, s, { method: "POST", body: fd }); },
  appDeleteDoc: (s: Session, docId: string) => req<unknown>(`/api/documents/${docId}`, s, del()),
  appAnalyze: (s: Session, id: string) => req<unknown>(`/api/applications/${id}/analyze`, s, { method: "POST" }),
  chatLog: (s: Session, id: string) => req<Msg[]>(`/api/applications/${id}/chat`, s),
  chatSend: (s: Session, id: string, message: string, escalate = false) => req<ChatOut>(`/api/applications/${id}/chat`, s, json({ message, escalate })),
  draftEdit: (s: Session, id: string, mid: string, body: string) => req<Msg>(`/api/applications/${id}/chat/${mid}`, s, send("PUT", { body })),
  draftSend: (s: Session, id: string, mid: string) => req<Msg>(`/api/applications/${id}/chat/${mid}/send`, s, { method: "POST" }),
  override: (s: Session, id: string, b: { source_file: string; line: number; field: string; officer_value: string; reason: string }) => req<OfficerApp>(`/api/officer/applications/${id}/override`, s, json(b)),
  appDecide: (s: Session, id: string, decision: string, reason: string) => req<unknown>(`/api/officer/applications/${id}/decision`, s, json({ decision, reason })),
  mcpInvoke: (s: Session, tool: string, args: Record<string, unknown>) => req<{ blocked: boolean; tool: string; reason?: string; gate?: string; result?: unknown }>("/api/officer/mcp/invoke", s, json({ tool, args })),
  mcpTraces: (s: Session, application_id?: string) => req<Trace[]>(`/api/officer/mcp/traces${application_id ? `?application_id=${application_id}` : ""}`, s),
  invites: (s: Session) => req<Invite[]>("/api/manager/invite-codes", s),
  inviteCreate: (s: Session, branch: string, staff_level: string, days: number) => req<Invite>("/api/manager/invite-codes", s, json({ branch, staff_level, days })),
  inviteRevoke: (s: Session, code: string) => req<unknown>(`/api/manager/invite-codes/${code}`, s, del()),
  staff: (s: Session) => req<User[]>("/api/manager/staff", s),
  staffUpdate: (s: Session, id: string, b: { staff_level?: string; is_active?: boolean }) => req<User>(`/api/manager/staff/${id}`, s, send("PATCH", b)),
  assign: (s: Session, id: string, branch: string | null, officer_id: string | null) => req<App>(`/api/manager/applications/${id}/assign`, s, json({ branch, officer_id })),
  system: (s: Session) => req<{ ai_mode: boolean; chat_enabled: boolean; usage: { documents: number; bytes: number; storage: { backend: string }; bucket: string | null } }>("/api/manager/system", s),
  systemSet: (s: Session, b: { ai_mode?: boolean; chat_enabled?: boolean }) => req<{ ai_mode: boolean; chat_enabled: boolean }>("/api/manager/system", s, send("PUT", b)),
  audit: (s: Session) => req<{ entries: AuditRow[]; chain: { ok: boolean; entries: number; first_bad_id: number | null } }>("/api/manager/audit", s),
  ...{
  ping: () => req<unknown>("/api/health", null),
  config: () => req<AuthConfig>("/api/auth/config", null),
  register: (b: RegisterBody) => req<AuthStep>("/api/auth/register", null, json(b)),
  login: (email: string, password: string) => req<AuthStep>("/api/auth/login", null, json({ email, password })),
  verify: (challenge: string, code: string) => req<AuthStep>("/api/auth/verify", null, json({ challenge, code })),
  resend: (challenge: string) => req<{ sent: boolean }>("/api/auth/resend-otp", null, json({ challenge })),
  profile: (s: Pick<Session, "token">) => req<User>("/api/profile", s),
  updateProfile: (s: Session, b: { full_name: string; organization: string; phone: string }) => req<User>("/api/profile", s, send("PATCH", b)),
  changePassword: (s: Session, current_password: string, new_password: string) => req<unknown>("/api/profile/password", s, json({ current_password, new_password })),
  totpSetup: (s: Session) => req<Enrolment>("/api/profile/2fa/setup", s, { method: "POST" }),
  totpEnable: (s: Session, code: string) => req<unknown>("/api/profile/2fa/enable", s, json({ code })),
  totpDisable: (s: Session, password: string, code: string) => req<unknown>("/api/profile/2fa/disable", s, json({ password, code })),
  upload: (s: Session, files: File[]) => {
    const fd = new FormData(); // never set Content-Type by hand: the boundary comes from the browser
    files.forEach((f) => fd.append("files", f));
    fd.append("demo_ack", "true");
    return req<ClientView>("/api/client/packets", s, { method: "POST", body: fd });
  },
  myPackets: (s: Session) => req<ClientView[]>("/api/client/packets", s),
  clientPacket: (s: Session, id: string) => req<ClientView>(`/api/client/packets/${id}`, s),
  download: async (s: Session, id: string, name: string) =>
    (await raw(`/api/client/packets/${id}/files/${encodeURIComponent(name)}`, s)).blob(),
  officerList: (s: Session) => req<Summary[]>("/api/officer/packets", s),
  officerPacket: (s: Session, id: string) => req<OfficerView>(`/api/officer/packets/${id}`, s),
  citation: (s: Session, id: string, c: Cite) => {
    const q = new URLSearchParams({ source_file: c.source_file, page: String(c.page) });
    if (c.line != null) q.set("line", String(c.line));
    if (c.json_pointer) q.set("json_pointer", c.json_pointer);
    return req<Snippet>(`/api/officer/packets/${id}/citation?${q}`, s);
  },
  forecast: (s: Session, id: string) => req<Forecast>(`/api/officer/packets/${id}/forecast`, s),
  decide: (s: Session, id: string, decision: string, reason: string) =>
    req<unknown>(`/api/officer/packets/${id}/decision`, s, json({ decision, reason })),
}};
