# Acceptance evidence, 23 December 2026

Maps `EXPO_ACCEPTANCE_TESTS.md` to evidence on `integration/expo-redesign`, all with made-up data. It is the functional
session's record, **not a release sign-off**: the owner ticks the boxes. The commit and totals are in `EXPO_PROGRESS.md`.

- **Tested**: an automated test in the repository, or a recorded run, shows it.
- **Partly**: something named in the last column is missing.
- **Open**: not done.

| Item | State | Evidence, and what is missing |
|---|---|---|
| **Automated baseline** | | |
| Full Python suite, lint, format | Tested | totals and reasons for skips in `EXPO_PROGRESS.md` |
| Browser suite and production build | Tested | 22 browser tests on the joined redesign |
| CI on the exact commit | see progress log | `.github/workflows/ci.yml` runs on `integration/**` |
| **Core scenario** | | |
| Wrong invoice (35 x 250, total 9750) and a deed, start to finish | Tested | `tests/agentic/test_expo_scenario.py` |
| Assignment by availability and capacity | Tested | `tests/agentic/test_assignment.py` |
| Exact correction request, one notice, no double counts | Tested | `test_expo_scenario.py`, `test_backend_gaps.py` |
| Only the new version is read, others kept, history kept | Tested | `test_expo_scenario.py`, `test_replacement_and_comms.py` |
| Copilot uses current evidence, labels history | Tested | `test_copilot.py`, `test_visits.py`, live run |
| Human decision, policy, blocked attempts, saved once | Tested | `test_decision_gate.py`, `test_corrections.py`, `test_many_users.py` |
| Four specialists with their real mode | Partly | Investigator, Case Partner, Reply Assistant and Copilot live on Gemini; Reader is OCR, not a model. All have screens now; the fair explanations are prepared for every case (`test_explanations.py`, live run) |
| Private storage after reload and sign-in | Partly | on the preview: upload, reload and reopening the same file, as owner; officer and manager portals open and reload there, with no case to work on yet |
| **Privacy and security** | | |
| Made-up identifiers in PDF, scans, images, text; rotated and mixed language | Partly | `test_privacy_matrix.py`, `test_hidden_text.py`, `test_indian_languages.py`, `tests/ai/test_masking_release.py`, `test_docling_privacy.py`, `test_ocr_accuracy.py`. Gujarati through Docling is poor and marked as an expected failure |
| Masked copies: pixels, hidden text, metadata | Tested | `test_masking_release.py` |
| Outbound payloads checked at the connection | Tested | `test_model_egress.py`, `test_names_on_one_line.py`, live run: nothing private sent |
| Prompt injection, invented evidence | Tested | `test_worker.py`, `test_copilot.py`, live evaluation 8 of 8 |
| Other owner, unassigned officer, wrong role refused | Tested | `test_expo_scenario.py`, `test_mcp_tools.py`, `test_many_users.py` |
| Invites, sessions, sign-out, 2FA | Tested | `tests/test_sessions.py`, `tests/api/`, browser tests |
| Google sign-in | Partly | tests with a stand-in for Google; not against the preview project |
| **Durability and oversight** | | |
| Uploads, replacements and decisions at the same moment | Tested | `test_many_users.py`, `test_rough_conditions.py`, `test_gateway_overlap.py`, `test_jobs_postgres.py` |
| Worker crash, timeouts, rate limits, model down | Tested | `test_jobs.py`, `test_worker_restart.py`, `test_worker.py`, `test_ai_unavailable.py`, `test_slow_model.py`; real 503 and 429 in the live run |
| Manager figures match the records; audit chain intact | Tested | `test_reported_issues.py`, `test_ops.py`, `test_many_users.py` |
| Search and memory limited to one business; MCP traces | Tested | `test_visits.py`, `test_mcp_tools.py` |
| Evaluation with measured results | Tested | live results in `EXPO_PROGRESS.md` |
| **Expo and deployment** | | |
| Design approved, all portals on phone and desktop | Partly | joined and tested by script on phone and desktop sizes; the owner's approval and real phones are missing |
| Blueprint and infographic | Open | not started by this session |
| Preview opens on another device; Google works | Partly | the preview runs; it asks for a Vercel team login; Google is not set up for it |
| Database, storage and cloud worker connected | Partly | database and storage work on the preview; the worker host waits for approval of its cost |
| Facts for the presentation | Done | `EXPO_EVIDENCE.md` |
| Measured speed and capacity with many people | Open | correctness tested with 8 people at once, speed not measured |
| Rollback | Partly | steps in `EXPO_WORKER_AND_PREVIEW.md`; not rehearsed; release steps in `EXPO_RELEASE_AND_INTEGRATION.md` |
| Owner approval of merge and release | Open | owner |
