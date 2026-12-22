# UI/UX development setup

For teammates redesigning the KYCBOT interface, with or without Claude Code. Everything runs on your
computer with synthetic data and a mock AI. **You do not need Supabase, any AI key, Docling,
Tesseract or a `.env` file.** Never ask anyone for production credentials.

This repository is **public**. Never commit a key, a `.env` file, a database, an uploaded document or
anything about a real person or business.

## 1. Required software

| Tool | Version | Check |
|---|---|---|
| Git | any recent | `git --version` |
| Python | 3.12 recommended (3.11 is the minimum) | `python --version` |
| Node.js | 22 (what CI uses) or newer | `node --version` |
| Claude Code (optional) | any recent | `claude --version` |

On macOS and Linux the Python command may be `python3`.

## 2. First-time setup

```bash
git clone https://github.com/nandishk-0411/FinAI.git
cd FinAI
git switch team/ui-baseline
python -m venv .venv
```

Activate the environment. Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

macOS or Linux:

```bash
source .venv/bin/activate
```

Then install:

```bash
pip install -e ".[api]"
npm --prefix web ci
```

## 3. Start the site

```bash
python scripts/dev_ui.py
```

Open <http://127.0.0.1:5180>. Edits under `web/src` appear immediately (Vite hot reload). `Ctrl+C`
stops everything. The first start creates the synthetic cases; wait for
`synthetic cases are ready` in the terminal.

| Option | Effect |
|---|---|
| `--reset` | delete `data/ui-dev/` and recreate the cases |
| `--web-port 5181 --api-port 8011` | other ports, if 5180 or 8010 are busy |
| `--no-web` | API and worker only (you run Vite yourself with `FINAI_API=http://127.0.0.1:8010`) |

Python changes need a restart. A UI redesign should not need any.

## 4. Accounts

Every account has the password `Local-Design-Only-1!`. It works only on your local demo database.

| Portal | Email | What to look at |
|---|---|---|
| Business Owner | `owner@kycbot.test` | cases in progress |
| Business Owner | `owner2@example.com` | decided cases |
| KYC Officer | `officer@kycbot.test` | full inbox |
| KYC Officer | `officer2@example.com` | nearly empty inbox |
| Manager | `manager@kycbot.test` | operations console |

All tabs of one browser share one sign-in. To view two portals side by side, use a private window or
a second browser profile.

To try officer sign-up, use the invite code `OFFICER-INVITE-DEV`, or create one in the Manager portal.

## 5. Seeded case states

| Business | Owner | State |
|---|---|---|
| Sunrise Sample Ceramics | owner | just started, no documents |
| Harbour Sample Foods | owner | officer review, total mismatch and unclear reading |
| Lotus Sample Traders | owner | officer asked for a replacement; waiting on the owner |
| Cedar Sample Textiles | owner | file replaced and re-read; version history |
| Marigold Sample Pumps | owner2 | approved |
| Peacock Sample Dairy | owner2 | more documents requested |
| Tamarind Sample Exports | owner2 | escalated |
| Orchid Sample Crafts | owner2 | in review, assigned to the second officer |
| Banyan Sample Logistics | owner2 | in review, one document only |

To make your own states, upload files from `web/e2e/files/`. The `.txt` files and PDFs with a text
layer are read. Image scans are not (no OCR here), which is a handy way to see the unreadable states.

## 6. What the mock mode does and does not show

The API, database (SQLite), permissions, assignment and document worker are the real code. The AI is
built-in sample logic, so screens show **Sample analysis** / **Sample mode** badges. Live AI text is
longer than sample text: check your layouts with long findings and file names too. Real OCR output
and the masked **image** viewer need Docling ([docling-setup.md](docling-setup.md)); here the masked
viewer shows text. The screenshots in [screenshots/live-gemini](screenshots/live-gemini) show real
AI output.

## 7. Frontend structure (`web/`)

React 18, TypeScript, Vite, plain CSS plus a little Tailwind. No router or state library.

| File | Holds |
|---|---|
| `src/main.tsx` | entry, font and CSS imports |
| `src/App.tsx` | session, route guard, lazy loading of each portal |
| `src/route.ts` | hash routes: `#/files` (owner), `#/inbox` (officer), `#/console` (manager) |
| `src/api.ts` | **every** API call and response type |
| `src/Layout.tsx` | signed-in shell: sidebar, top bar, notifications |
| `src/ds.tsx` | shared components |
| `src/plain.ts`, `src/text.ts` | labels, tones, date and size formatting |
| `src/FrontDoor.tsx`, `Hero3D.tsx`, `door.css` | public landing page |
| `src/Auth.tsx`, `Profile.tsx` | sign-in, sign-up, profile, security |
| `src/Owner.tsx`, `OwnerCase.tsx`, `OwnerChat.tsx` | Business Owner portal |
| `src/Officer.tsx`, `CaseWorkspace.tsx`, `Copilot.tsx`, `MaskedViewer.tsx` | KYC Officer portal |
| `src/Manager.tsx`, `ManagerControls.tsx` | Manager portal |
| `src/ds.css` | signed-in design tokens (`--k-*`) and component styles |
| `src/index.css` | older base styles still used by Auth and Profile |

### Reusable components (`ds.tsx`)

`Card`, `PageHead`, `Metric`, `Chip`, `ModeBadge`, `Callout`, `Tabs` + `Panel`, `Dialog`,
`StageTrack`, `Timeline`, `CopyId`, `Skeleton`, `Spinner`, `EmptyState`, `ErrorState`, and the hooks
`useLoad` (fetching and polling) and `useMedia`. Reuse or extend these before writing a new one.

## 8. API contracts

- Running site: <http://127.0.0.1:8010/docs> (interactive) and `/openapi.json`.
- Types the UI relies on: `web/src/api.ts`.
- Prose: [api-agentic-views.md](api-agentic-views.md), [api-agentic-backend.md](api-agentic-backend.md).
- Architecture: [agentic-architecture.md](agentic-architecture.md), [ai-pipeline.md](ai-pipeline.md),
  [../Documents/03-architecture.md](../Documents/03-architecture.md), decisions in [adr/](adr/),
  terms in [../GLOSSARY.md](../GLOSSARY.md).

A UI redesign should not change the API. If a screen needs new data, open an issue first.

## 9. Design constraints

**Do not remove or weaken**, whatever the new look:

- Humans decide. Nothing may suggest the software approved or rejected a case. Keep the
  "Human review required" and "not a KYC decision" messages.
- Honest labels: keep `ModeBadge` / "Sample analysis" / "AI model" and "Not yet verified against an
  official source". Never write "verified" or "clean" for a rule or format check.
- Identifiers stay masked. The UI never fetches or shows an original where it now shows a masked copy.
- Mandatory reasons and confirmation dialogs for decisions and overrides.
- Each role sees only its own portal and data. Hiding a button is not access control.
- WCAG AA contrast, visible focus, full keyboard use, `prefers-reduced-motion` respected.
- No horizontal page scroll at 390 px width.
- Fonts and icons stay bundled (`@fontsource`, `lucide-react`); no third-party CDN or analytics.
- Synthetic data only, including in screenshots and design files.

**Where the current look lives:** `web/src/ds.css` is the source of truth for the signed-in portals.
[PRODUCT.md](../PRODUCT.md) and [DESIGN_SYSTEM.md](../Documents/design/DESIGN_SYSTEM.md) describe
earlier visual directions in places; where they disagree with the running site, the site is right.

**Tests read the screen.** `web/e2e/*.spec.ts` finds elements by role, label and visible text. If you
rename a button, heading or tab, update the spec in the same pull request. Do not delete assertions
to make a run pass.

## 10. Team workflow

- `team/ui-baseline` is the shared starting point. `main` is production: do not push or open pull
  requests to it. The tag `functional-baseline-2026-12-22` is frozen.
- Work on a branch named `ui/<your-name>/<topic>` and open a pull request **into
  `team/ui-baseline`**.

```bash
git switch team/ui-baseline
git pull
git switch -c ui/yourname/officer-inbox
```

```bash
git push -u origin ui/yourname/officer-inbox
gh pr create --base team/ui-baseline
```

Before opening a pull request:

```bash
npm --prefix web run build
```

For changes to text, structure or flows, also run the browser tests (stop `dev_ui.py` first; the
venv must be active). The first time, install the browser:

```bash
cd web
npx playwright install chromium
npx playwright test
```

Backend tests (only if you touched Python): `pip install -e ".[dev,mcp]"`, then `ruff check .` and
`pytest`.

## 11. Avoiding merge conflicts

Give each person one portal. Keep pull requests small and merge often.

| Risk | Files | Rule |
|---|---|---|
| High | `ds.css`, `ds.tsx` | one design-system owner; merge token and component changes **first** |
| High | `api.ts`, `plain.ts` | add new lines; do not reorder or reformat |
| High | `App.tsx`, `Layout.tsx`, `route.ts`, `main.tsx` | agree in the team chat before editing |
| High | `index.css`, `door.css` | one person at a time |
| High | `package.json`, `package-lock.json` | new dependencies get their own small pull request |
| High | `e2e/workflow.spec.ts`, `e2e/agentic.spec.ts` | change only your portal's lines |
| Medium | `CaseWorkspace.tsx`, `OwnerCase.tsx` (large) | one person per file |

Do not run a formatter over files you are not redesigning.

Suggested split: design system and shell; Owner portal; Officer portal; Manager portal, front door
and sign-in.

## 12. Using Claude Code

Run `claude` in the repository root. A good first message:

> Read docs/ui-dev-setup.md. I am redesigning the Officer portal. Work on a branch named
> ui/<name>/officer-inbox, keep the design constraints in section 9, and do not change the API.

## 13. Troubleshooting

| Symptom | Fix |
|---|---|
| `Install Node.js, then run npm ci` | `npm --prefix web ci` |
| `No module named ...` | activate `.venv`, then `pip install -e ".[api]"` |
| Port already in use | `--web-port` / `--api-port` |
| `SEEDING FAILED` or odd data | `python scripts/dev_ui.py --reset` |
| Signed out unexpectedly | another tab signed in as someone else |
| PowerShell will not run `Activate.ps1` | `Set-ExecutionPolicy -Scope Process RemoteSigned` |
