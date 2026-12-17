export const BASE: string = import.meta.env.VITE_API ?? "http://127.0.0.1:8000";

export type Role = "client" | "officer";
export type Session = { role: Role; label: string };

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

async function req<T>(path: string, s: Session | null, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (s) headers.set("X-Demo-Session", s.label);
  let r: Response;
  try {
    r = await fetch(BASE + path, { ...init, headers });
  } catch {
    throw new OfflineError();
  }
  if (!r.ok) {
    let msg = r.statusText;
    try {
      const d = (await r.json()).detail;
      msg = typeof d === "string" ? d : "Request could not be completed.";
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(r.status, msg);
  }
  return r.json() as Promise<T>;
}
const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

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
};

export const api = {
  ping: () => req<unknown>("/openapi.json", null),
  login: (demo_id: string) => req<{ role: Role; session_label: string; banner: string }>("/api/auth/dev-login", null, json({ demo_id })),
  upload: (s: Session, files: File[]) => {
    const fd = new FormData();
    files.forEach((f) => fd.append("files", f));
    fd.append("demo_ack", "true");
    return req<ClientView>("/api/packets/upload", s, { method: "POST", body: fd });
  },
  clientPacket: (s: Session, id: string) => req<ClientView>(`/api/client/packets/${id}`, s),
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
