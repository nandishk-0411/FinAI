import type { App, Verdict } from "./api";

/** Plain-language labels. Internal rule names never reach the screen except behind "Technical details". */
export type Pill = { label: string; tone: "ok" | "look" | "blocked" | "blurry" | "idle" | "info" };

export function pillFor(verdict: Verdict, unreadable = 0): Pill {
  if (!verdict) return { label: "Not checked yet", tone: "idle" };
  if (verdict === "HARD_FAIL") return { label: "Blocked — Fix Needed", tone: "blocked" };
  if (unreadable > 0) return { label: "Blurry — Needs New Photo", tone: "blurry" };
  if (verdict === "SOFT_FLAG" || verdict === "MISSING_OR_UNVERIFIED") return { label: "Worth a Look", tone: "look" };
  return { label: "Checks Out", tone: "ok" };
}
export function checkPill(status: string): Pill {
  if (status === "PASS") return { label: "Checks Out", tone: "ok" };
  if (status === "HARD_FAIL") return { label: "Blocked — Fix Needed", tone: "blocked" };
  if (status === "SOFT_FLAG") return { label: "Worth a Look", tone: "look" };
  return { label: "Not checked", tone: "idle" };
}
export const ownerStage = (a: Pick<App, "status" | "documents">): Pill => {
  if (a.status === "decided") return { label: "Decision made", tone: "info" };
  if (a.status === "in_review") return { label: "With the bank team", tone: "info" };
  return { label: a.documents ? "Saved" : "Getting started", tone: "idle" };
};
export const JOURNEY: Record<string, string> = { full_onboarding: "Full Business Onboarding", light_loan_review: "Light-Paperwork Loan Review" };
export const CHECK_NAME: Record<string, string> = {
  pan: "Tax ID format", gstin: "GST registration number", invoice_math: "Invoice adds up",
  expiry: "Licence still valid", registry: "Matches the official record", sales_trend: "Sales trend",
};
export const LEVEL: Record<string, string> = { junior_reviewer: "Junior Reviewer", credit_officer: "Credit Officer", auditor: "Auditor" };
export const ROLE: Record<string, string> = { owner: "Business Owner", officer: "Bank Officer", manager: "Branch Manager" };
export const TOOL_NAME: Record<string, string> = {
  get_smart_check_results: "Read the numbers and rules", get_investigator_report: "Read the story and agreements",
  get_application_context: "Open the case file", search_case_memory: "Look up earlier visits",
  request_officer_decision: "Ask for a sign-off", list_packets: "List files", get_packet_summary: "File summary",
  verify_gstin_checksum: "Check a GST number", lookup_mock_registry: "Look up a business record", get_forecast_summary: "Sales range",
};
export const FLAG_NOTE: Record<string, string> = { SUSPECTED_INJECTION: "Unusual note ignored" };
export const ACTION: Record<string, string> = {
  "application.create": "File started", "application.analyze": "Paper read and checked", "application.assign": "File assigned",
  "document.upload": "Document saved", "document.delete": "Document deleted", "officer.override": "Doubt settled by officer",
  "decision.recorded": "Decision signed off", "decision.blocked": "Sign-off blocked", "chat.send_draft": "Reply sent to owner",
  "chat.ask": "Owner asked a question", "chat.escalate": "Owner asked for a bank officer", "invite.create": "Officer code created",
  "invite.revoke": "Officer code revoked", "staff.update": "Staff access changed", "system.toggle": "System setting changed",
};
export const money = (n: number) => `₹${n.toLocaleString("en-IN")}`;
export const fmtDate = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
export const fmtSize = (b: number) => (b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`);

/** Durable per-file stages, in the owner's words. Never says what the internal checks concluded. */
export const STAGE: Record<string, { label: string; step: number; tone: "ok" | "look" | "blocked" | "blurry" | "idle" | "info" }> = {
  saved: { label: "Saved", step: 0, tone: "info" },
  queued: { label: "Waiting to be read", step: 0, tone: "idle" },
  reading: { label: "Reading", step: 1, tone: "info" },
  checking: { label: "Checking", step: 2, tone: "info" },
  needs_attention: { label: "Needs attention", step: 3, tone: "blurry" },
  read_failed: { label: "Could not read", step: 3, tone: "blocked" },
  ready_for_officer: { label: "Ready for the bank team", step: 4, tone: "ok" },
};
export const STAGE_STEPS = ["Saved", "Reading", "Checking", "Ready"] as const;
export const fmtTime = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
