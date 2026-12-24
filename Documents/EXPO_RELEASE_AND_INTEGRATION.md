# Releasing and rolling back

Updated 24 December 2026. **Released on 23 December**: database, settings, website and document reader are on production (section 2). Later repairs wait
in PR 74. Gemini is off; see `EXPO_GEMINI_ACTIVATION.md`.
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
- [ ] The site opens quickly on the network used at the expo. Our part is fixed; on the project laptop connections to Vercel sometimes die
      (`EXPO_TEST_REPORT.md`, section 7).
- [x] The document reader has read the test invoice on the preview (`/api/ready` says `document_reader: running`).

**B. Backup (owner)**. The Supabase plan is the free one, so do not count on a ready backup to restore from. `pg_dump` on the project
laptop is version 16 and refuses this server (17.12), and a database dump holds none of the uploaded files. `scripts/backup.py` copies
every table at one moment, read-only, and every stored file.
- [x] `python scripts/backup.py take C:\Users\<you>\KYCBOT-backup\live-before-release.enc`. It asks for a new backup password, the
      **Session pooler** string (port 5432), the database password and the service_role key, all hidden. The copy is one encrypted file; nothing
      readable is written. Git, OneDrive and shared folders are refused. **Keep the backup password safe: without it the copy is useless.**
- [x] `python scripts/backup.py prove <the same file>`. It restores into an empty local database built from our migrations, compares
      every table byte for byte, and deletes that database. **No "PROVED", no release.** Tested on production's structure with made-up data
      (`tests/test_migrations_postgres.py`).
- [x] **Done and proved on 23 December, 16:19 UTC:** 18 tables, 1,080 rows (8 users, 5 cases, 8 documents, 1 decision) and 8 files; the restored copy
      was identical and every file matched the fingerprint production had noted. If production is used again before the release, take a new one.
- Not in the backup: Supabase's own list of Google sign-ins. The release does not touch it. In a *new* project people's Google accounts would have
  to be linked again.
- To go back to it: an empty Supabase project with the same four migrations, then `backup.py restore`, then upload the files folder.

**C. Database (owner)**
- [x] Apply to production in this order: `20261221130000_ai_pipeline`, `20261222000001_agentic_supervisor`,
      `20261222000100_agentic_views`, `20261222000200_document_replacement_requests`, `20261222000300_entity_type`,
      `20261222000400_revoke_browser_grants`. They only add things, or take browser rights away, so the version now live keeps
      working. Compared on 23 December by reading production's table and column names: it has exactly the four older steps, and nothing
      clashes. Tested on a copy of that structure (`tests/test_migrations_postgres.py`) first.
- [x] One step at a time through Supabase's own migration tool, the way the preview was done; stop at the first error.
- [x] **Done on 23 December, 16:24 to 16:56 UTC.** Every existing record is identical by fingerprint, not only by count (accounts, cases,
      documents, decision, 655 audit records, Google links, stored files). 38 tables, all with row security; the browser roles have no rights
      left. The adviser shows nothing new of note (two old warnings: the `vector` extension sits in `public`; the leaked-password check is off,
      and nobody signs in with a password). The live site answers and writes. Its signed-in pages were tried in all three roles after the
      first step, not again after the last.

**D. Settings (owner)**, Vercel, Production only. **Entered on 23 December**; "Now" is what was there before.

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
| `FINAI_HOLD_CASES` | not set | `APP-de79d165,APP-faa6a2db` | never processed until the owner confirms that their photos are made up. The second was added after the release and acts from the next build |
| `FINAI_REQUIRE_PERSISTENCE` | `1` | `1` | stops rather than losing data |

- The session secret and the storage key of production were entered again on 23 December, after the version now live was built. This
  release is the first to use them: everyone signs in again, and uploads must be tried first after the release.
- `FINAI_LLM_PROVIDER` and `GEMINI_API_KEY` stay unset on production until the preview check with Gemini has passed and the owner approves it.
- **Changing the database password breaks the live site at once**, until `SUPABASE_DB_URL` is corrected and the site is built again. Symbols in
  the password must be percent-encoded in that line (`@` is `%40`).
- Until 23 December the live address stayed on PR 68, although PR 70 had been merged and built after it: new builds did not take the
  address by themselves. After the merge, check which
  deployment `finai-peach.vercel.app` points to, and promote the new one if it did not move.
- Settings act only on the next build, so enter them **before** the merge. The version now live keeps its own.

**The three old cases.** The reader has never seen their files, and it reads an old case only when the owner has named it
(`FINAI_ADOPT_CASES`, asked for by `connect-production`; empty means none).

| Case | Files | Proposal |
|---|---|---|
| APP-cf4b0936 | 3 text files, 479 bytes together: a test | may be named |
| APP-1e441a66 | 1 text file, 62 bytes: a test | may be named |
| APP-de79d165 | **4 JPEG photos**, 0.6 MB: may be a real person's papers. Not opened | **blocked** (`FINAI_HOLD_CASES`), whatever is uploaded or clicked. The owner looks first; real papers are removed |
| APP-faa6a2db | 3 JPEG photos, uploaded after the release. Not opened | **blocked** in the same way |

A case that is not named stays as it is and cannot be approved; if its owner adds a file, the whole case is read. The blocked case is not
read even then. It has no officer, so no officer sees its photos now.

**E. Document reader (owner)**: the existing machine moves; no second one, no extra cost. The preview then has no reader.
- [x] Database steps first, then settings and release, then the reader. Until it runs, uploads are kept and wait.
- [x] **Moved on 23 December, 18:06 UTC**, version `1beb70e`, both old test cases named. Both were read at the first try, checked and passed to their officer;
      nothing in the two blocked cases was read or acted on.
- [x] In Cloud Shell: `python3 worker/azure/azure_worker.py update` from the released commit, then `connect-production`. It asks for a typed
      confirmation, the cases above and the two production keys, encrypts them for the machine, and starts only if both open production
      and the database steps are there. If anything is refused, the machine keeps serving the preview.
- [ ] Back to the preview: `python3 worker/azure/azure_worker.py go-back`. The preview's keys stay on the machine for this.
- [ ] Credit: read what is left on the day. If the credit runs out the machine stops and files wait unread.

**F. Release (owner)**
- [x] Release branch from `integration/expo-redesign`; in it, remove both mentions of `integration/expo-redesign` from
      `vercel.json` and keep the rules that switch builds off for `fix/**` and `integration/**`.
- [x] PR 73, merged 23 December 17:14 UTC as `772d9b0`; live since 17:16 as `dpl_4BLnrrgCJYV8fBBhuGZfHN93cu3d`. Pull request into `main` with test results and these rollback steps. Merge only when the owner says so.
- [x] `main` needs the checks `test`, `web` and `e2e` and one approval from another person.

## 3. After the release

- [x] **First: sign in with Google** in each role. The sign-in code is the same as on the version now live, all 8 accounts are linked to Google, and
      the new sign-in page was checked in Google-only mode for each role; the real round trip through Google can only be tried here.
- [ ] Sign in as each role; upload one made-up invoice with a wrong total; ask for a new file; replace it; decide.
- [ ] Reload and sign in again: everything is still there. Download both reports.
- [ ] Manager page: worker alive, figures right, audit history unbroken.
- [ ] Open the site on a phone that is not signed in to Vercel.

## 4. Rolling back

0. After PR 74: go back to `dpl_4BLnrrgCJYV8fBBhuGZfHN93cu3d` (`772d9b0`) first. It blocks only `APP-de79d165` itself, so the reader must keep its own block on both.
   Reader: in Cloud Shell `git checkout 1beb70e`, then `update`.
1. **Older rollback target: `dpl_6nZx2H6u9tM4FXL2TTEjJQbB8cqK`** (code `82cd504`, PR 68). Vercel → Deployments → that one → Promote (or Instant Rollback).
   **Every production deployment older than this one is unusable**: the database password was changed on 23 December at 16:18 UTC, and a
   deployment keeps the password it was built with. The site was down from then until 16:48 UTC, when the same code was built again with the
   new password and the live address was moved to it. (`dpl_9dSQKVFkj4uBjvKKBYuSByY2uU19`, built between, has a wrong line and does not start.)
   It keeps the settings it was built with. The older code ignores the
   added tables, which the migration tests check.
2. `python3 worker/azure/azure_worker.py go-back`: the reader leaves production at once.
3. Leave the added tables in place. Restore the backup only if data itself is wrong.
4. On the expo day keep the local demo ready as the last resort.

This rollback has not been rehearsed. When to use it: people cannot sign in, `/api/ready` is not `true`, uploads or decisions are lost,
or anything private is visible. A slow page or a reader that is behind is not a reason; the queue keeps the files.

## 5. Known faults in the version now on `main`

- **Several people chatting at once can freeze the server** until it restarts. Fixed here (`src/finai/mcp_client.py`,
  `tests/test_gateway_overlap.py`). The live site needs this branch, or a small separate fix, before a crowd uses it.
- The older reader leaves some names readable to officers. Fixed here.
