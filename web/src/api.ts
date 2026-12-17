// Same-origin by default: Vite proxies /api to FastAPI. Set VITE_API only for a split deployment.
export const BASE: string = import.meta.env.VITE_API ?? "";

export type Role = "client" | "officer";
export type User = {
  id: string; email: string; full_name: string; role: Role; organization: string; phone: string | null;
  email_verified: boolean; totp_enabled: boolean; member_since: string; packets_uploaded?: number;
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

export const api = {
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
};
