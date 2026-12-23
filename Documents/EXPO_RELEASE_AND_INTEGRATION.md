# Releasing and rolling back

Updated 23 December 2026 on `integration/expo-redesign`. **Nothing in sections 2 to 4 has been carried out.**
Every step marked **owner** needs the owner's approval at that moment.

## 1. Joining the UI redesign: done

PR 72 (`ui/expo-final-design`) was merged into `integration/expo-redesign` on 23 December without conflicts. Its behaviours
that must survive any later UI change have browser tests: approval needs a choice, a reason and a tick for each open finding; a
refused masked copy is not requested again on its own; the owner never sees internal findings; tables scroll inside their box.

## 2. Before a merge into `main`

`main` deploys to the live site. **Merging needs the owner's approval, and the database must be ready first.**

**A. Ready to start.** The release waits until every box here is ticked.
- [x] The document reader is built on Azure and reads a sample page there.
- [x] The two preview keys are entered (**owner**).
- [x] The whole scanned workflow has passed on the preview, in all three portals, with several cases and officers
      (`EXPO_TEST_REPORT.md`).
- [x] The branch passes CI and "Worker image" (`59a4f35`).
- [ ] The owner has tried the preview in all three roles.
- [ ] The preview opens and signs in quickly on another network; see the open fault in `EXPO_TEST_REPORT.md`, section 7.
- [x] The document reader has read the test invoice on the preview (`/api/ready` says `document_reader: running`).

**B. Backup (owner)**. Check on Supabase whether the plan has backups to restore from; do not assume it.
- [ ] Note the time, the current production deployment and the row counts of `users`, `applications`, `documents`, `decisions`.
- [ ] Take a full copy with `pg_dump --format=custom` **version 17 or newer** (the server is 17), from the Session pooler
      address. Keep it off this public repository. Copy the private storage bucket too: a database copy holds no files.
- [ ] Prove it: restore into an empty local or spare database with `pg_restore`, and compare the row counts. A backup that was
      never restored does not count.

**C. Database (owner)**
- [ ] Apply to production in this order: `20261221130000_ai_pipeline`, `20261222000001_agentic_supervisor`,
      `20261222000100_agentic_views`, `20261222000200_document_replacement_requests`, `20261222000300_entity_type`,
      `20261222000400_revoke_browser_grants`. They only add things, or take browser rights away, so the version now live keeps
      working. Tested on a copy of the old schema (`tests/test_migrations_postgres.py`), not on production.
- [ ] Row counts are unchanged; the Supabase security adviser shows nothing new; the live site still works.

**D. Settings (owner)**

| Setting, production | Recommended | Why |
|---|---|---|
| `FINAI_AI_PIPELINE` | `1` | the document reader and its checks |
| `FINAI_AGENTIC` | `1` | supervisor, assignment and owner updates |
| `FINAI_DEMO_MODE` | `1` | needed to process files; the site then says "made-up documents only" |
| `FINAI_AI_EXTERNAL` | `0` at first | fixed rules answer. Switch to `1` only as a separate decision, see `EXPO_EVIDENCE.md` |
| `FINAI_REAL_KYC_ALLOWED` | not set | real documents are not allowed |
| `FINAI_REQUIRE_PERSISTENCE` | `1` | stops rather than losing data |

**E. Document reader (owner)**
- [ ] One worker with 4 GB on the production database. The Azure script accepts **only the preview project**, on purpose;
      moving it needs a reviewed change. One machine can serve one database.
- [ ] Choose: (1) move the preview machine to production for the expo, at no extra cost, but then the preview has no reader; or
      (2) a second machine, about $37.53 a month more. The account's limit allows it, but the $100 then lasts about 5 weeks.
- [ ] The machine must run the same version as the site: `azure_worker.py update` from the released commit.
- [ ] Credit: read what is left on the day. If the credit runs out the machine stops and files wait unread.

**F. Release (owner)**
- [ ] Release branch from `integration/expo-redesign`; in it, remove both mentions of `integration/expo-redesign` from
      `vercel.json` and keep the rules that switch builds off for `fix/**` and `integration/**`.
- [ ] Pull request into `main` with test results and these rollback steps. Merge only when the owner says so.
- [ ] Everyone signs in again if `FINAI_JWT_SECRET` changed since the last release.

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

This rollback has not been rehearsed. When to use it: people cannot sign in, `/api/ready` is not `true`, uploads or decisions are lost,
or anything private is visible. A slow page or a reader that is behind is not a reason; the queue keeps the files.

## 5. Known faults in the version now on `main`

- **Several people chatting at once can freeze the server** until it restarts. Fixed here (`src/finai/mcp_client.py`,
  `tests/test_gateway_overlap.py`). The live site needs this branch, or a small separate fix, before a crowd uses it.
- The older reader leaves some names readable to officers. Fixed here.
