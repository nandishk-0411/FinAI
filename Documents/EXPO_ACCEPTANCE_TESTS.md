# Expo acceptance and release checklist
Version 0.1 | Proposed minimum release gates

Mark a box only with reproducible evidence from the exact candidate commit/environment. Use synthetic records; never include actual sensitive data in reports. A failed privacy, auth, storage isolation or human-decision gate blocks public release. Unavailable official verification must stay labeled; demo-only approval does not imply regulatory approval.

## Automated baseline
- [ ] Full Python suite (pytest) results: passed, failed, skipped, xfail; reasons recorded.
- [ ] Existing project lint/formatter checks pass without weakened rules.
- [ ] Full browser suite, followed by frontend production build (npm --prefix web run build); no unexplained failures.
- [ ] CI verifies exact candidate commit; update browser tests for approved UI changes.

## Core scenario
- [ ] Create synthetic business application and entity type; upload intentionally inconsistent invoice and partnership deed.
- [ ] Private storage persists after reload/relogin; reading job reaches correct state; supported types classified consistently across portals.
- [ ] Smart Checker finds synthetic arithmetic error: 35 × 250 = 8750 vs declared 9750; format/checksum and cross-document checks distinguish format from official records.
- [ ] Four specialists produce applicable outputs with actual model/fallback mode, validated citations, confidence and uncertainty.
- [ ] Officer assigned using actual eligible availability/capacity, no arbitrary access.
- [ ] Officer requests exact incorrect document with reason; owner receives actionable notification, no duplicate counts.
- [ ] Replace one invoice with a new synthetic file; duplicate file handling is clear, only new version is OCR-read, unchanged extractions retained, dependent checks refreshed, old versions preserved with correct historical labels.
- [ ] Resolved arithmetic concern disappears only from current active findings. Unverified signature/completeness/registry checks are not silently passed.
- [ ] Officer Copilot answers with current evidence, historical version labels and precise corrective instructions.
- [ ] Human decision with reason enforces mandatory policy; blocked attempt visible; successful synthetic decision saved once; owner notified, manager sees correct audit history, terminal state cannot be silently modified.

## Privacy and security (release blockers)
- [ ] Locally generated synthetic identifiers in native PDF, scanned multipage PDF, PNG/JPEG and text; varied layouts, rotated/poor-quality scans and mixed-language fixtures.
- [ ] Masked previews/downloads and extracted outputs verified for text, image pixels, hidden layers and metadata; no reversible visual-only redaction.
- [ ] Verify outbound payloads at transport boundary with controlled test double for every external model/embedding/tool path; uncertain privacy blocks affected processing.
- [ ] No raw sensitive data in prompts, traces, logs, telemetry, errors, vectors, exports or client bundle; no secret values committed.
- [ ] Stable, distinct pseudonyms; secure local matching remains correct without revealing identifier values.
- [ ] Prompt injection fixture treated as data; unauthorized model action rejected and recorded; invalid evidence/unsupported claims rejected.
- [ ] Cross-owner, unassigned officer and unauthorized manager tests return deny; object storage non-public; original access restricted and audited.
- [ ] Invite expiry/revocation/single use, no privilege self-promotion, logout/session expiration, refresh/back navigation, OAuth callbacks and configured 2FA tested.

## Durability, failure and oversight
- [ ] Concurrent upload/replace/decision retries idempotent; queued/loading/error states accurate; no blocking normal requests on optional model text.
- [ ] Worker crash/lease recovery, timeout/rate limit, provider unavailable, unreadable extraction and fallback outcomes tested and accurately labeled.
- [ ] Manager statistics match recorded cases/jobs/actions; heartbeat history and stale workers clear; assignment overrides scoped, reasoned and audited; audit integrity passes.
- [ ] RAG retrieval scoped to authorized business and current context; prohibited cross-tenant retrieval blocked; MCP real client and input/output traces verified.
- [ ] Evaluation runs on versioned synthetic fixtures; report measured outcomes, not target numbers or fabricated metrics.

## Expo usability and deployment
- [ ] Design approved; all three portals responsive desktop/mobile; keyboard/focus/contrast, loading/empty/error, reduced motion; long text and evidence readable.
- [ ] Blueprint, infographic and documentation consistent with actual capabilities and synthetic-only exports.
- [ ] Preview HTTPS opens on independent phone/laptop without Vercel account; Google auth works; public demo restrictions enforced server-side; no shared privileged credentials.
- [ ] Health reports connected Postgres/private storage; upload/refresh/persistence and durable OCR queue verified; actual worker available from cloud, not silently dependent on presenter laptop.
- [ ] Independent multi-user scenarios and realistic measured latency/capacity/quotas documented; no invented performance thresholds.
- [ ] Rollback procedure and tested backup plan; final URL/commit/modes/results/limitations reported; owner approves merge and production promotion.
