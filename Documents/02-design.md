# 02 Design: Glass Iris (implemented) on the blueprint

Source of truth for the web UI in `web/`. Decision record: `docs/adr/0009-glass-iris-web-ui.md`.

## Scale and type
- Unit `--u = clamp(0.62px, min(100vw/1440, 100dvh/1008), 1.15px)`; 0.92px on phones. Body text never drops below 12–14px (`max()` floors).
- Inter Tight 400/500/600, bundled offline. Greeting 17u `#8C8C8C`; headline 30u uppercase white, weight 500.
## Colour
- Canvas `#0E0E0E`, tiles `#151515`/`#1D1D1D`, text `#FFF`, `#8C8C8C` (body secondary), `#6E6E6E` (disabled/placeholder dashes only, below 4.5:1).
- Glow: blue `rgba(64,110,255,.78)` centre, violet `rgba(124,72,240,.42)` right, cyan `rgba(60,190,230,.16)` left. Accent `#2F6BFF → #5A4CF5`.
- Verdict pills only: PASS emerald, SOFT_FLAG amber, HARD_FAIL rose, UNREADABLE_NEEDS_RESCAN slate. No other warm/red decoration.
## Screens
1. **Login Gate**: orb, "Welcome to KYCBOT", "VERIFY WITH CONFIDENCE", gradient-hairline card with role toggle, Login ID, demo chips, demo badge.
2. **Client Portal**: Assistant Mode (708u hero, 114u composer, three quick-action cards, recent-updates tree) and My Packet Status (plain-English stepper).
3. **Officer Portal**: Overview (KPIs, drop zone, filterable queue) and Workbench (PII Shield, Document Inspector with citation drawer, Compliance Ledger + sales-range chart slot, cited Case Brief, decision panel).
## Motion
One Web Animations timeline (`anim.ts`): rail/top bar rise → orb clip-path 0.92→1 → greeting fade → headline words rise from masks → sub, composer, cards settle → history tree fades. Skipped entirely under reduced motion.
## Responsive
Tablet: cards and splits stack. Phone: top bar wraps to two rows, cards full width, timestamps under titles.
## Accessibility
Global `:focus-visible` ring, semantic buttons/labels, drawer closes on Escape and returns focus, 30–34px minimum targets.

## UX rules
1. The officer decides; the UI never auto-approves. Approve / Request Rescan are human-only.
2. Every flag shows its evidence: source file, page, line or JSON pointer, plus the rule it relates to.
3. Never say "clean" or "verified". Say "No Mismatch Found for: <named checks>".
4. Show NEEDS_ATTENTION packets as not clean, never as no mismatch.
5. Keyboard reachable, colour never the only signal (badge text always present).

## Document Inspector & PII Shield: two-pane document cards
Left pane: list of Documents in the packet (card per Document with type, status badge, redaction counts). Right pane: the selected Document's Fields with status, value, citation link, plus a redaction summary and warnings.


## Blueprint screens vs implementation
| # | Blueprint screen | Where in `web/` | Backend |
|---|---|---|---|
| 1 | Packet Queue & Upload | Officer > Overview (KPIs, drop zone, filter table) | `GET /api/officer/packets`, `POST /api/packets/upload` |
| 2 | Document Inspector & PII Shield | Workbench > Document Inspector | `GET /api/officer/packets/{id}` (counts only) |
| 3 | Compliance Ledger & TimesFM Range | Workbench > Ledger & Forecast | ledger and forecast live; badge says TimesFM 2.5 or "Baseline Fallback (install TimesFM to enable)" |
| 4 | Cited Case Brief & Officer Sign-Off | Workbench > Case Brief & Sign-Off | brief live; `POST .../decision` |
| 5 | MCP Tools & Audit Governance | Workbench > MCP & Audit | tool cards show the implemented MCP signatures; audit log shows in-memory decisions |

Screen names are exactly these; no internal prototype labels are rendered.

## Verdict pills
Glass Iris keeps colour for the four verdicts only (emerald, amber, rose, slate); text is always in the pill. The blueprint hex values are superseded. Other statuses (FOUND, NEEDS_ATTENTION wording, SUSPECTED_INJECTION) use a neutral violet pill.
## Zero raw PII display
The browser receives only the sanitized packet: counts and masked placeholders (`[Aadhaar Redacted]`), never raw Aadhaar, personal PAN, phone or email. Original files are inspected by following a citation to the source file in the officer's own controlled viewer, not by sending raw text through the UI payload (ADR-0007).

## Clickable citations
A citation reads `file · page N · line L` (or `file · /json/pointer`). Clicking opens the source file at that location in a side viewer and highlights the cited span. Missing source = badge `UNREADABLE_NEEDS_RESCAN`, not a silent blank.

## Still pending (design)
- Citation drawer shows a redacted excerpt for JSON/text sources; PDF/image sources show the API message instead.
- Hi-fi Penpot mockups, copy deck with banned words ("clean", "verified"), empty/loading states beyond the basics.
- Decision reason minimum is 10 characters in the UI (blueprint); the API only requires 1.

## Banking portal theme (replaces Glass Iris, ADR-0013)
Light-first and plain: slate canvas `#F8FAFC`, white cards with `#E2E8F0` borders, navy `#0F172A` sidebar and text, royal-blue `#1D4ED8` for the single primary action per screen. Inter Tight with tabular lining figures; IDs, PAN, GSTIN and amounts use a monospace stack with `tabular-nums`. Status pills carry text as well as colour: PASS emerald, SOFT_FLAG amber, HARD_FAIL rose, UNREADABLE_NEEDS_RESCAN slate (client packet status reuses blue, amber and emerald). No orb, glow, or entrance choreography; only 150 to 200 ms colour and slide transitions, all removed under `prefers-reduced-motion`. Layout: split sign-in/register page; navy sidebar that becomes a slide-over menu under 860 px; top bar with an avatar menu (User Profile, Security & 2FA, Sign Out); Profile page (details, edit, activity) and Security page (change password, authenticator 2FA with QR). The client portal is "My Documents" (upload plus the user's own packets); the officer portal is the packet queue and workbench.

## Checklist
- [x] Badge component with text; [ ] contrast audit with a browser tool
- [x] Offline banner and error states for API calls
- [ ] Citation source viewer, forecast chart data, audit export
