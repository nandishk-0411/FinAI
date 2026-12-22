# Joining the redesign, releasing and rolling back

Prepared 23 December 2026 on `integration/expo-redesign`. Nothing here has been carried out.

## 1. Joining the UI team's redesign

Tried without changing any branch (`git merge-tree`), against each branch as it was on 23 December:

| Branch | Files that conflict |
|---|---|
| `claude/magical-planck-5o3ltc` (newest landing page) | `web/src/FrontDoor.tsx` (9 places), `web/src/door.css` (1 place) |
| `ui/claude/warm-redesign` (older) | nine files under `web/`, among them `Hero3D.tsx`, which it deletes |
| `team/ui-baseline` | none |

The newest one touches only the landing page. If the portals are redesigned too, conflicts will be in the files the portals
use: `Officer.tsx`, `CaseWorkspace.tsx`, `Owner*.tsx`, `Manager*.tsx`, `Layout.tsx`, `ds.css`, `plain.ts`, `api.ts`.

When joining:
1. Landing page: take the UI team's version. Then read its claims against section 4 of `EXPO_EVIDENCE.md`.
2. Portals: take their look, keep our data calls and conditions. These behaviours have browser tests and must survive:
   approval needs each open finding ticked and a reason; a refused masked copy is not requested again on its own; the owner
   never sees internal findings; a file being replaced says so; every table scrolls inside its own box on a phone.
3. Keep the block in `vercel.json` that switches builds off for `fix/**` and `integration/**`.
4. New things to place on screens: `docs/api-new-for-ui.md`. `web/src/api.ts` has no functions for them yet.
5. The role is called **KYC Officer**.
6. Run: `npm ci`, the build, all browser tests, then look at every tab at 390 px and 1280 px.

## 2. Before a merge into `main`

`main` deploys to the live site. **Merging needs the owner's approval, and the database must be ready first.**

- [ ] The joined branch passes CI, and the owner has tried the preview.
- [ ] Remove any mention of `integration/expo-redesign` from `vercel.json`.
- [ ] Back up the production database.
- [ ] Apply the six newer migrations to production, in order: `20261221130000_ai_pipeline`, `20261222000001_agentic_supervisor`,
      `20261222000100_agentic_views`, `20261222000200_document_replacement_requests`, `20261222000300_entity_type`,
      `20261222000400_revoke_browser_grants`. They only add things, or take browser rights away. The upgrade is tested on a copy
      of the old schema (`tests/test_migrations_postgres.py`), not on production itself.
- [ ] Decide production settings: `FINAI_AI_PIPELINE`, `FINAI_AGENTIC`, `FINAI_AI_EXTERNAL`, `FINAI_DEMO_MODE`. Without
      demo mode or `FINAI_REAL_KYC_ALLOWED=1` the reader does not process files. Keep the second one off: only made-up
      documents are allowed.
- [ ] A worker with 4 GB of memory is running against the same database.
- [ ] `/api/ready` says `ready: true` and `document_reader: running`.

## 3. After the release

- [ ] Sign in as each role; upload one made-up invoice with a wrong total; ask for a new file; replace it; decide.
- [ ] Reload and sign in again: everything is still there. Download both reports.
- [ ] Manager page: worker alive, figures right, audit history unbroken.
- [ ] Open the site on a phone that is not signed in to Vercel.

## 4. Rolling back

1. Vercel → Deployments → the previous production deployment → Promote (or Instant Rollback). The older code ignores the
   added tables, which the migration tests check.
2. Set `FINAI_AI_PIPELINE=0` to stop new reading jobs, and stop the worker.
3. Leave the added tables in place. Restore the backup only if data itself is wrong.
4. On the expo day keep the local demo ready as the last resort.

This rollback has not been rehearsed.

## 5. Known faults in the version now on `main`

- **Several people chatting at once can freeze the server** until it restarts. Fixed here (`src/finai/mcp_client.py`,
  `tests/test_gateway_overlap.py`). The live site needs this branch, or a small separate fix, before a crowd uses it.
- The older reader leaves some names readable to officers. Fixed here.
