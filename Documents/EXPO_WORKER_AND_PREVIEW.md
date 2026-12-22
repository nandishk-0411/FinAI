# Document reader host and Vercel preview

Prepared 22 December 2026. **Nothing here has been set up.** Every step below needs the owner's approval.
Prices and limits come from the linked official pages, read on that day; they can change.

## 1. Where the document reader can run

The website cannot read documents by itself. A second program, the worker (`python -m finai.ai.worker`),
must stay on. Without it uploads are saved but wait in the queue.

**Memory, measured:** 1.72 GB at peak on the project laptop (Windows) while reading one scan and one short PDF.
So 2 GB is tight and 4 GB is comfortable. Longer files were not measured.

**Storage:** the worker keeps nothing important on its own disk. Files and results are in Supabase, so a restart
loses no work. The reading models do need to be on the disk or in the image.

### Options that can cost nothing

| Option | Memory | Sleeps? | Limits | Card? |
|---|---|---|---|---|
| **Project laptop** | enough (measured) | when the laptop sleeps or loses internet | must be awake and online | no |
| **Azure for Students**, size B2als v2 | 4 GB | no | $100 credit for 12 months; about $18 a month in Central India plus disk and network, so roughly 5 months | no, a school email |
| **Oracle Always Free**, ARM | 12 GB | no, but an idle machine can be taken back | "out of capacity" is possible; our libraries are untested on ARM | yes, for identity |

- Azure: [student offer](https://azure.microsoft.com/en-us/free/students),
  [machine sizes](https://learn.microsoft.com/en-us/azure/virtual-machines/sizes/general-purpose/basv2-series),
  [price list](https://prices.azure.com/api/retail/prices). The free student machines have 1 GB, which is too small.
- Oracle: [Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm).

### Paid options

| Option | Price for 2 GB | Price for 4 GB | Card? |
|---|---|---|---|
| [Fly.io](https://docs.fly.io/about/pricing) | $13.39 a month | about $25 a month (calculated) | yes |
| [Render](https://render.com/pricing) | $25 a month | $85 a month | yes |
| [Railway](https://docs.railway.com/reference/pricing/plans) | about $20 a month plus processor | about $40 a month plus processor | yes |
| [Koyeb](https://www.koyeb.com/pricing) | $29 a month plan plus $10.71 | plan plus $21.43 | yes |

### Not suitable

- **Google Cloud free machine:** too little memory, US regions only, card needed
  ([page](https://docs.cloud.google.com/free/docs/free-cloud-features)).
- **Hugging Face Spaces:** Docker Spaces need the $9 plan, sleep after 48 hours, and block the database port
  ([page](https://huggingface.co/docs/hub/spaces-overview)).
- **Render, Railway and Koyeb free plans:** no background workers, or 0.5 GB of memory.
- **GitHub Actions and Codespaces:** jobs stop after 6 hours; not meant for hosting.
- **Vercel Daemons:** a beta that runs in production only, not in previews; the free allowance is about 9 days a
  month at 2 GB ([limits](https://vercel.com/docs/daemons/limits)).

### Recommendation

1. **For the expo: the project laptop**, connected to the preview database. It costs nothing and this setup is
   the one that has been tested. Plug it in, keep the lid open and use reliable internet.
2. **As a backup: Azure for Students**, if the college email qualifies. Try it at least a week before the expo.

The worker's Docker image (`worker/Dockerfile`) has **never been built**; Docker is not installed on the laptop.
Any cloud option starts with building and testing it, and pinning its base image.

## 2. Vercel preview checklist

The preview is a separate test copy of the site for the branch `integration/expo-redesign`, using the empty
database project `kycbot-expo-preview`. The live site is not touched.

### Step 1. Settings

In Vercel, project `finai` → Settings → Environment Variables. For each one choose **Preview**, then **only the
branch `integration/expo-redesign`**. Production values must not be changed or reused.

**Secrets: only the owner enters these, directly in Vercel. Never send them in chat.**

| Name | Where it comes from |
|---|---|
| `SUPABASE_DB_URL` | preview Supabase project → Connect → transaction pooler |
| `SUPABASE_SERVICE_ROLE_KEY` | preview Supabase project → API keys |
| `SUPABASE_PUBLISHABLE_KEY` | the same page (not secret, but it belongs to that project) |
| `FINAI_JWT_SECRET` | a new long random value, kept the same afterwards |
| `FINAI_SEED_PASSWORD` | a new password for the demo accounts |
| `FINAI_LLM_KEY` or `GEMINI_API_KEY` | Google AI Studio; only if live AI is wanted |

**Ordinary values:**

| Name | Value |
|---|---|
| `SUPABASE_URL` | `https://duupnlwjavjvofjsjqki.supabase.co` |
| `STORAGE_BACKEND` | `supabase` |
| `SUPABASE_STORAGE_BUCKET` | `pannadesk-documents` |
| `FINAI_REQUIRE_PERSISTENCE` | `1` |
| `FINAI_DEMO_MODE` | `1` (made-up documents only) |
| `FINAI_AI_PIPELINE`, `FINAI_AGENTIC` | `1` |
| `FINAI_SEED_DEMO` | `1` for demo accounts, otherwise `0` |
| `FINAI_SEED_DEMO_CASES`, `FINAI_SEED_SYNTHETIC` | `0` |
| `FINAI_AI_EXTERNAL`, `FINAI_LLM_PROVIDER` | `1` and `gemini` for live AI; `0` keeps everything inside |
| `FINAI_ORIGINAL_VIEW` | `1` lets the assigned officer open made-up originals, with an audit entry |
| `FINAI_GOOGLE_ONLY`, `FINAI_GOOGLE_SITE_URL`, `FINAI_GOOGLE_ALLOWED_ORIGINS`, `FINAI_GOOGLE_MANAGER_EMAILS` | only for Google sign-in, step 3 |

`FINAI_REAL_KYC_ALLOWED` must **not** be set.

The worker needs the same database, Supabase and AI values, in its own private settings file, plus `FINAI_PARSER`,
`FINAI_OCR_LANGS`, `DOCLING_ARTIFACTS_PATH` and `FINAI_TESSDATA_DIR` (see `worker/worker.env.example`).

Changed settings apply only to the next build ([Vercel guide](https://vercel.com/docs/environment-variables)).

### Step 2. Switch builds on for this one branch

Builds are off for all `fix/` and `integration/` branches. One small commit on `integration/expo-redesign` changes
two places in `vercel.json`:

- in `deploymentEnabled`, add `"integration/expo-redesign": true`;
- in `ignoreCommand`, add `integration/expo-redesign) exit 1;;` **before** the `fix/*|integration/*` rule
  (1 means build, 0 means skip).

Do step 1 first: pushing this commit starts the build. Undo it before this branch is ever merged into `main`.

### Step 3. Google sign-in (optional)

Email and password works without this step.

1. Google Cloud → the OAuth client: add the redirect address shown on the preview Supabase project's Google page
   (`https://duupnlwjavjvofjsjqki.supabase.co/auth/v1/callback`).
2. Preview Supabase project → Authentication → Providers: switch on Google and enter its client ID and secret.
3. Preview Supabase project → Authentication → URL Configuration: add
   `https://<preview address>/api/auth/google/callback`.
4. Set `FINAI_GOOGLE_SITE_URL` and `FINAI_GOOGLE_ALLOWED_ORIGINS` to `https://<preview address>`, with no path.

Use the branch's fixed address, not the one that changes with each build.

### Step 4. Check it

- Visitors may meet a Vercel login page first ([deployment protection](https://vercel.com/docs/deployment-protection)).
  Decide who should be able to open the preview before changing that.
- Sign in as each role, upload one made-up document, see it read by the worker, make a decision, reload.
- A free Supabase project pauses after about a week without use. Open it the day before the expo.

### Undo

1. Revert the `vercel.json` commit: no more builds of the branch.
2. Delete the preview deployment and the branch's settings in Vercel.
3. Stop the worker.

The live site and its database are not part of any of these steps, so there is nothing to undo there.
