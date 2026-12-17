# 06 Decisions: Architecture Decision Records

ADR files live in `docs/adr/`. Add the next free number as a new file; never edit an accepted ADR, supersede it.

| ADR | Decision |
|---|---|
| 0001 | Authorized signatory names go to the external LLM unmasked (DPDP risk accepted). |
| 0002 | Ungrounded extracted values are dropped; page marked UNREADABLE_NEEDS_RESCAN. |
| 0003 | Agent 1 only extracts; Agent 2 is the sole judge. |
| 0004 | Redaction failure withholds only that Document; packet becomes NEEDS_ATTENTION. |
| 0005 | Docling OCR behind a reader interface. |
| 0006 | Synthetic PAN 4th letter mismatch is a SOFT_FLAG. |
| 0007 | Agent 3 citation gate in Python. |
| 0008 | Temporary demo auth and in-memory storage seam (`TODO(security-pass)`). |
| 0009 | Glass Iris web UI: CSS/SVG orb, one `--u` scale, colour reserved for the four verdicts. |
| 0010 | TimesFM 2.5 (Apache 2.0) over 3.0 (non-commercial). Carried from the blueprint branch. |
| 0011 | Read-only MCP tools, code-enforced gates, human-only approval. Carried from the blueprint branch. |
| 0012 | Zero raw PII in browser payloads; inspect originals via citations. Carried from the blueprint branch. |

**Renumbering:** the blueprint branch wrote its ADR-0005 to 0007 before this branch used those numbers for Docling, the PAN soft flag and the citation gate. They are now 0010 to 0012.

0010 to 0012 are accepted in principle but not yet implemented: no TimesFM, MCP server or source viewer exists. 0012 is only partly met: the API sends counts and locations, no raw text, but the PII re-scan on responses is not built.

## Checklist
- [ ] ADR for the product question (checker vs hand-run review)
- [ ] ADR for the original-file viewer
- [ ] Re-verify the TimesFM licence text and link it in 0010
