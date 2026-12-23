/** Plain-language labels shared by the three portals. Internal rule names never reach the screen. */
export const ROLE: Record<string, string> = { owner: "Business Owner", officer: "KYC Officer", manager: "Manager" };
export const fmtDate = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
export const fmtSize = (b: number) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);
export const fmtTime = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
export const ago = (iso: string | null | undefined) => {
  if (!iso) return "never";
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000));
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.round(s / 60)} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;
};
const ACRO = new Set(["itr", "pan", "gstin", "gst", "ocr", "kyc", "id", "ai"]);
export const titleCase = (n: string | null | undefined) => (n ?? "").replace(/_/g, " ").split(" ").map((w, i) => (ACRO.has(w.toLowerCase()) ? w.toUpperCase() : i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w)).join(" ");

/** The eight real processing stages, in order. The API derives them from jobs, documents, assignment and decisions. */
export const STAGES = ["Received", "Queued", "Reading", "Checking", "Investigation", "Additional Documents Required", "Officer Review", "Completed"] as const;

export type Tone = "ok" | "warn" | "danger" | "info" | "neutral" | "ai";
/** Tone of a document-check outcome. This is NOT a KYC decision. */
export const checkTone = (code: string): Tone =>
  code === "readable_consistent" ? "ok" : code === "replace_required" || code === "clearer_copy" ? "warn" : code === "team_review" ? "info" : "neutral";
export const stageTone = (slug: string): Tone =>
  slug === "completed" ? "ok" : slug === "additional_documents_required" ? "warn" : slug === "officer_review" ? "info" : "neutral";

export const MODE_LABEL: Record<string, { label: string; tone: Tone; hint: string }> = {
  model: { label: "AI model", tone: "ai", hint: "Written by an AI model and checked by the system." },
  live: { label: "AI model", tone: "ai", hint: "Written by an AI model and checked by the system." },
  local: { label: "AI model (local)", tone: "ai", hint: "Written by a model running on the bank's own server and checked by the system." },
  deterministic: { label: "Automated summary", tone: "neutral", hint: "Produced by fixed rules, not by an AI model." },
  rule_based: { label: "Fixed rules", tone: "neutral", hint: "Produced by fixed rules, not by an AI model." },
  sample: { label: "Sample mode", tone: "warn", hint: "Sample mode: built-in sample logic ran. No AI model was asked." },
  unavailable: { label: "AI unavailable", tone: "warn", hint: "The AI model could not be reached, so an automated fallback is shown." },
  human_review_required: { label: "Human review", tone: "info", hint: "A person has to take this step." },
  external_off: { label: "External AI off", tone: "warn", hint: "This worker may not send anything to the outside AI service, so no AI model is asked." },
};

export const ACTION: Record<string, string> = {
  prepare_case_report: "Prepared case report", assign_officer: "Assigned an officer", route_to_officer_review: "Passed to the officer",
  read_documents: "Started reading documents", request_alternative_extraction: "Tried a second reading", run_investigation: "Ran the investigation",
  request_document_replacement: "Asked for a replacement file", wait_for_worker: "Waited for the reader", complete: "Completed",
};
export const EXC: Record<string, string> = {
  job_needs_human: "Reading job needs a person", job_failed: "Reading job failed", supervisor_escalated: "Supervisor escalated the case",
  supervisor_failed: "Supervisor run failed", supervisor_stuck_lease: "Supervisor run stuck", pending_assignment: "No officer available yet",
};
export const FLAG_NOTE: Record<string, string> = {
  fabricated_citation_dropped: "A citation that did not exist in this case was removed.",
  forbidden_tool_blocked: "A tool the copilot may not use was blocked.",
  cross_case_argument_dropped: "A reference to another case was removed.",
  instruction_like_text_ignored: "Instruction-like text inside a document was ignored.",
  decision_language_removed: "Approval or rejection wording was removed. Only you decide.",
  draft_note_rejected: "A proposed customer note failed the safety gate and was not saved.",
  model_unavailable: "The AI model was unavailable, so the automated answer is shown.",
};
export const DECISION: Record<string, string> = { APPROVE: "Approved", REQUEST_RESCAN: "More documents requested", ESCALATE_HARD_FAIL: "Escalated", PENDING: "Pending" };
export const COMM_KIND: Record<string, string> = { replacement_request: "Replacement request", status_update: "Status update", clarification_request: "Clarification" };

/** The home page's worked example: a made-up case checked against a made-up register, never a real one. */
export const CHECK_NAME: Record<string, string> = {
  pan: "Tax ID format", gstin: "GST registration number", invoice_math: "Invoice adds up",
  registry: "Matches the sample register", sales_trend: "Sales trend",
};
export const checkPill = (status: string): { label: string; tone: "ok" | "blocked" | "look" | "idle" } =>
  status === "PASS" ? { label: "Checks Out", tone: "ok" } : status === "HARD_FAIL" ? { label: "Blocked — Fix Needed", tone: "blocked" }
    : status === "SOFT_FLAG" ? { label: "Worth a Look", tone: "look" } : { label: "Not checked", tone: "idle" };
export const money = (n: number) => `₹${n.toLocaleString("en-IN")}`;
