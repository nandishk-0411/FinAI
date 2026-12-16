# 02 Design: Website Design & Wireframes

Wireframe: [kycbot-portal.excalidraw](design/wireframes/kycbot-portal.excalidraw). Palette, typography and components: [DESIGN_SYSTEM.md](design/DESIGN_SYSTEM.md). Runnable portal: `web/` (`cd web && npm run dev`).

Production screens: Overview & Packet Queue; Document Inspector & PII Shield; Compliance Ledger & Forecast; Case Brief & Sign-Off; MCP Tools & Governance. Do not use internal prototype labels in the UI.

## UX rules
1. The officer decides; the UI never auto-approves. Approve / Request Rescan are human-only.
2. Every flag shows its evidence: source file, page, line or JSON pointer, plus the rule it relates to.
3. Never say "clean" or "verified". Say "No Mismatch Found for: <named checks>".
4. Show NEEDS_ATTENTION packets as not clean, never as no mismatch.
5. Keyboard reachable, colour never the only signal (badge text always present).

## Document Inspector & PII Shield: two-pane document cards
Left pane: list of Documents in the packet (card per Document with type, status badge, redaction counts). Right pane: the selected Document's Fields with status, value, citation link, plus a redaction summary and warnings.

## Status badges
| Status | Colour | Meaning |
|---|---|---|
| `PASS` | Green `#1a7f37` | Check passed |
| `SOFT_FLAG` | Amber `#b7791f` | Needs officer judgement |
| `HARD_FAIL` | Red `#c62828` | Rule failed (e.g. bad GSTIN checksum, expired licence) |
| `UNREADABLE_NEEDS_RESCAN` | Grey `#5f6b7a` | Could not read reliably; rescan needed |

## Zero raw PII display
The browser receives only the sanitized packet: counts and masked placeholders (`[Aadhaar Redacted]`), never raw Aadhaar, personal PAN, phone or email. Original files are inspected by following a citation to the source file in the officer's own controlled viewer, not by sending raw text through the UI payload (ADR-0007).

## Clickable citations
A citation reads `file · page N · line L` (or `file · /json/pointer`). Clicking opens the source file at that location in a side viewer and highlights the cited span. Missing source = badge `UNREADABLE_NEEDS_RESCAN`, not a silent blank.

## Checklist
- [ ] Hi-fi review of the five portal screens in `web/`
- [ ] Badge component with colour + text + icon, contrast checked (WCAG AA)
- [ ] Citation viewer interaction spec
- [ ] Empty, loading and error states for each screen
- [ ] Copy deck with banned-word list ("clean", "verified")
- [ ] Mobile/tablet decision (desktop-first for branch use)

## Editing wireframes (Excalidraw / Penpot)
Open `design/wireframes/kycbot-portal.excalidraw` at excalidraw.com or with the VS Code Excalidraw extension; save over the same file. Use Penpot for hi-fi mockups. Full palette, typography and component specs: [design/DESIGN_SYSTEM.md](design/DESIGN_SYSTEM.md).
