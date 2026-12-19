# 02 Design: KYCBOT (implemented)

Source of truth for the web UI in `web/`. Supersedes Glass Iris (ADR-0009). Interactive wireframes: [kycbot-blueprint.html](design/wireframes/kycbot-blueprint.html). Tokens: [DESIGN_SYSTEM.md](design/DESIGN_SYSTEM.md).

> **Update (ADR-0018):** the product is **KYCBOT**, and the UI is now light: a soft pastel mesh (peach `#FFE8D6`, lavender `#EDE9FE`, sky `#DBEAFE`, mint `#E6F7EC`) over `#F7F5FF`, ink `#1E2A52`, royal blue `#2563EB`. No dark pages. The signed-in workspace is a desktop-style shell: icon rails left and right, the active tool in a centred window (tab bar, hard offset shadow, pointer tilt), status bar below. Every front-door slide has a turning CSS 3D object (`.prop`), plus the WebGL hero. Where older text below says dark navy, this note wins.

## Two zones
**Zone 1, the Front Door**: dark Deep Navy `#0B172A`, Royal Blue `#2563EB`, white type, Plus Jakarta Sans headings and Inter body. Eight scroll slides with Lenis smooth scroll, GSAP ScrollTrigger reveals and subtle cursor tilt. Slide 1 is one slowly spinning stack of translucent pages in a privacy-shield frame (Three.js, lazy loaded; CSS 3D fallback without WebGL; drag or hover to turn). A sticky Sign In sits top right.

| # | Slide | Headline |
|---|---|---|
| 1 | Hero | Every small business has a story. Paper shouldn't hide it. |
| 2 | Problem | Big-bank software loves neat PDFs. Real shops run on paper. |
| 3 | Meet the Desk | Right job. Right tool. Zero guesswork. (five flip cards) |
| 4 | Reader | Reads messy ink. Never invents a number. |
| 5 | Investigator | One surprise number. Three fair possibilities. |
| 6 | Case Partner | Remembers yesterday. Helps you ask better questions today. |
| 7 | Two journeys | Full Business Onboarding or Light-Paperwork Loan Review |
| 8 | Privacy and control | Role buttons: Business Owner, Bank Officer, Manager Sign In |

**Zone 2, the workspace**: Ice Slate `#EDF2F7` canvas, white cards, navy sidebar and header, Royal Blue primary buttons. No heavy 3D.

## Status pills (text always shown, never colour alone)
`Checks Out` (green), `Worth a Look` (amber), `Blocked — Fix Needed` (rose), `Blurry — Needs New Photo` (indigo). Mapped from `PASS`, `SOFT_FLAG`/`MISSING_OR_UNVERIFIED`, `HARD_FAIL`, and unreadable fields. Owners never see them.

## Screens
- **Sign In / Create Account**: tabs, owner public sign-up, officer sign-up with Invite Code, email OTP step, authenticator prompt.
- **My Profile and Security** (all roles): edit details, change password, authenticator QR and verify, saved file count, Sign Out.
- **Owner Portal**: start a journey; drag-and-drop upload with `Saved, Reading, Checked, Ready` progress; My Saved Files (persist, Delete); What We Need From You; Help Chat with Ask a Bank Officer.
- **Officer Workbench**: Inbox; Paper Review (Reader fields, unclear spots, Privacy Shield counts, ignored-note alert, source drawer, Settle Doubt & Re-Run); Numbers & Rules (Smart Checker, No AI, Sales Trend Range chart); Story & Agreements (Investigator); History, Call Guide & Sign-Off (Case Partner, human-only Decision Sign-Off); Case Chat & Draft Replies; Safety & Activity (vault, history chain, safety checkpoint log, two Try a Blocked Action buttons, Technical Details toggle).
- **Manager Console**: Officer Login Codes, Staff, Assign Files, System & AI (storage, Sample/Live, Pause AI Chat), Oversight Log.

## UX rules
1. The officer decides; the UI never auto-approves.
2. Every flag shows its evidence: file and line, openable as a masked source drawer.
3. Plain English everywhere; engine and rule names only behind Technical Details.
4. Original paper values are never overwritten by an officer entry.
5. Reduced motion removes the spin, sweeps and scroll animation. Keyboard reachable, visible focus, 44px targets.
