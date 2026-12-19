# Rebrand to PannaDesk; keep the non-AI Smart Checker apart from the four AI agents

## Status
Accepted. Supersedes the product naming in ADR-0009 and ADR-0013 (the Python package stays `finai`).

## Context
The product serves small-business owners and bank officers, not only compliance staff, and its screens had grown jargon. Owners should never see verdict labels; officers need to trust which results are arithmetic and which are model output.

## Decision
- The product is **PannaDesk**. The package, module paths and env vars keep the `finai` / `FINAI_*` names.
- The **Smart Checker** (`smart_checker.py`) is plain Python: ID checksums, invoice maths, expiry, registry match, sales-trend range. It never calls a model and is the only source of the overall verdict (`PASS`, `SOFT_FLAG`, `HARD_FAIL`).
- Four subjective agents sit around it: **Reader** (extracts, never corrects), **Investigator** (one worrying and two everyday explanations plus a settling document), **Case Partner** (visit memory, call guide, owner checklist), **Reply Assistant** (cited answers and drafts). None can change a check result or approve anything.
- UI copy is plain English. Internal names (rule ids, flags, engine names) appear only behind a quiet Technical Details toggle for officers.

## Consequences
Verdicts are reproducible and testable without a model. Agents can be swapped or switched to Sample mode without touching a verdict. Docs and UI use the pill labels `Checks Out`, `Worth a Look`, `Blocked — Fix Needed`, `Blurry — Needs New Photo`.
