# Compliance-readiness checklist (NOT a statement of compliance)

Passing software tests does not establish regulatory compliance. This list is for the bank, its compliance officer and counsel. Real customer processing stays disabled (`FINAI_REAL_KYC_ALLOWED` unset) until every open item is closed by the people who own it.

| Area | What to confirm | Software support today | Owner / status |
|---|---|---|---|
| RBI KYC Master Direction | Which documents are officially valid for each entity type; CDD, beneficial ownership, periodic update, record keeping; whether OCR extraction may support the officer's verification | Checks use illustrative document sets per entity type (`ai/checks.py`); a human officer decides | Bank compliance: open |
| UIDAI / Aadhaar | Whether Aadhaar may be collected or processed at all in this workflow; offline XML/masked-copy rules; no storage of full numbers or biometrics | Full Aadhaar never stored (masked to last 4); biometrics never handled; Aadhaar documents are not read for their number | Qualified legal review: open |
| DPDP Act 2023 | Lawful basis/consent notices, purpose limitation, data principal rights, breach process, retention and erasure | Minimisation (masked text stored), audit chain, no real data by default | DPO / counsel: open |
| Provider agreements | DPA, zero-retention and no-training terms, data residency for any hosted model or OCR | External processing off; local model path; no provider enabled | Procurement: open |
| Retention | How long documents, extractions and audit entries are kept and how deletion works | No automatic deletion implemented; superseded extractions are marked, not purged | Bank policy: open |
| Access control | Least privilege for worker DB role; manager MFA; officer assignment | RLS with no policies on new tables; server-side authorization; MFA guidance in `docs/manager-mfa.md` | Owner: open |
| Security testing | Independent penetration test, malware scanning of uploads, rate limiting at the edge | Type/size/page/pixel limits, PDF active-content rejection; no AV engine | Security: open |
| Model risk | Validation of any model, bias/accuracy evaluation, human oversight | Human review required on every case; evaluation harness in the eval session's branch | Risk: open |
| Bank approval | Written approval to process real customer data | Gate flag off by default | Bank: open |
