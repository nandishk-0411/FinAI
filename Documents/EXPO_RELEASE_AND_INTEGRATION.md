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
- [x] The branch passes CI and "Worker image" (`f691b10`; release branch `65e2ee3`).
- [ ] The owner has tried the preview in all three roles.
- [ ] The preview opens and signs in quickly on another network; see the open fault in `EXPO_TEST_REPORT.md`, section 7.
- [x] The document reader has read the test invoice on the preview (`/api/ready` says `document_reader: running`).

**B. Backup (owner)**. The Supabase plan is the free one, so do not count on a ready backup to restore from.
- [ ] Note the time and the row counts of `users`, `applications`, `documents`, `decisions`. On 23 December production held 8 users,
      5 cases, 8 files and 1 decision (13 MB).
- [ ] Take a full copy with `pg_dump --format=custom` **version 17 or newer** (the server is 17.12), from the Session pooler
      address. Keep it off this public repository. Copy the 8 files of the private storage bucket too: a database copy holds no files.
- [ ] Prove it: restore into an empty local or spare database with `pg_restore`, and compare the row counts. A backup that was
      never restored does not count.

**C. Database (owner)**
- [ ] Apply to production in this order: `20261221130000_ai_pipeline`, `20261222000001_agentic_supervisor`,
      `20261222000100_agentic_views`, `20261222000200_document_replacement_requests`, `20261222000300_entity_type`,
      `20261222000400_revoke_browser_grants`. They only add things, or take browser rights away, so the version now live keeps
      working. Compared on 23 December by reading production's table and column names: it has exactly the four older steps, and nothing
      clashes. Tested on a copy of that structure (`tests/test_migrations_postgres.py`), not on production itself.
- [ ] Row counts are unchanged; the Supabase security adviser shows nothing new; the live site still works.

**D. Settings (owner)**, Vercel, Production only

| Setting | Now | Release | Why |
|---|---|---|---|
| `FINAI_AI_PIPELINE` | not set | `1` | the document reader and its checks |
| `FINAI_AGENTIC` | not set | `1` | supervisor, assignment and owner updates |
| `FINAI_DEMO_MODE` | `0` | `1` | without it the reader refuses every file; the site then says "made-up documents only" |
| `FINAI_ORIGINAL_VIEW` | **`1`** | **`0`** | today an assigned officer can open the unmasked original. The preview, where privacy was tested, has it off |
| `FINAI_AI_EXTERNAL` | not set (off) | `0` | fixed rules answer. `1` is a separate decision, see `EXPO_EVIDENCE.md` |
| `FINAI_SEED_DEMO`, `..._CASES`, `FINAI_SEED_SYNTHETIC` | `0` | `0` | no demo accounts or cases on the live site |
| `FINAI_GOOGLE_ONLY` | `1` | `1` | Google sign-in stays the only way in |
| `FINAI_REAL_KYC_ALLOWED` | not set | not set | real documents are not allowed |
| `FINAI_REQUIRE_PERSISTENCE` | `1` | `1` | stops rather than losing data |

- The session secret and the storage key of production were entered again on 23 December, after the version now live was built. This
  release is the first to use them: everyone signs in again, and uploads must be tried first after the release.
- **The old cases:** production has 3 cases in review whose files the reader has never seen. It will read them by itself when idle. If any holds a real
  person's papers, decide about it **before** the reader is connected.

**E. Document reader (owner)**
- [ ] One worker with 4 GB on the production database. The Azure script accepts **only the preview project**, on purpose: the project
      name is fixed in `azure_worker.py`, `preview_check.py` and `start_on_vm.sh`. Moving it needs a reviewed change to those three, then
      `connect` with the two production keys, typed by the owner. One machine can serve one database.
- [ ] Order: database steps first, then settings and release, then the reader. Until the reader runs, uploads are kept and wait.
- [ ] Choose: (1) move the preview machine to production for the expo, at no extra cost, but then the preview has no reader; or
      (2) a second machine, about $37.53 a month more. The account's limit allows it, but the $100 then lasts about 5 weeks.
- [ ] The machine must run the same version as the site: `azure_worker.py update` from the released commit.
- [ ] Credit: read what is left on the day. If the credit runs out the machine stops and files wait unread.

**F. Release (owner)**
- [x] Release branch from `integration/expo-redesign`; in it, remove both mentions of `integration/expo-redesign` from
      `vercel.json` and keep the rules that switch builds off for `fix/**` and `integration/**`.
- [ ] (draft open: PR 73) Pull request into `main` with test results and these rollback steps. Merge only when the owner says so.
- [ ] `main` needs the checks `test`, `web` and `e2e` and one approval from another person.

## 3. After the release

- [ ] **First: sign in with Google** in each role. It was not tested on the preview, which has passwords only.
- [ ] Sign in as each role; upload one made-up invoice with a wrong total; ask for a new file; replace it; decide.
- [ ] Reload and sign in again: everything is still there. Download both reports.
- [ ] Manager page: worker alive, figures right, audit history unbroken.
- [ ] Open the site on a phone that is not signed in to Vercel.

## 4. Rolling back

1. Vercel → Deployments → the previous production deployment (`2416791`, `dpl_2HQBJG6u4reAwJ7km168hpaxn9Dj`) → Promote (or Instant Rollback).
   It keeps the settings it was built with. The older code ignores the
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
