# Document reader host and Vercel preview

Prepared 22 December 2026, updated 23 December. **No worker host has been set up yet.** The preview is live
for testing; its state is in section 2.
Prices and limits come from the linked official pages, read on that day; they can change.

## 1. Where the document reader can run

The website cannot read documents by itself. A second program, the worker (`python -m finai.ai.worker`),
must stay on. Without it uploads are saved but wait in the queue.

**Memory, measured:** the container peaked at 2.3 GB while reading six made-up scans, and was killed when limited to 2 GB.
**The host needs 4 GB.** Longer files were not measured.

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

| Option | Price for 2 GB (too small) | Price for 4 GB | Card? |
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

### Decision, 23 December 2026

The owner chose **Azure for Students**: the laptop cannot free the 3 GB the reader needs (7.8 GB in total).
The owner approved the cost, and the machine was **created on 23 December 2026** in Indonesia Central. Daily use: `EXPO_WORKER_GUIDE.md`.

The worker's Docker image is built and tested on GitHub's free runners by `.github/workflows/worker-image.yml` and is
not stored anywhere, so the machine builds the same `worker/Dockerfile` from the same commit.

### Cost, read in the owner's own subscription on 23 December 2026

**Central India is blocked** for this student account. Its region rule allows only Korea Central, Austria East, India South
Central (Hyderabad), Indonesia Central and East Asia. The credit shows $100 of $100 until 23 December 2027.

| Part, Indonesia Central (the cheapest allowed) | A month |
|---|---|
| Machine `Standard_B2als_v2`, 2 processors, 4 GB, Linux; offered to this account | $31.24 |
| Fixed internet address (needed to reach Supabase) | $3.65 |
| 32 GB standard SSD disk ($2.40 here; the highest price of the regions checked is used) | $2.64 |
| Data in, and the first 100 GB out each month; Cloud Shell without a storage account | $0 |
| **Total** | **$37.53**, about $1.23 a day, about 2.6 months on $100 |

Hyderabad lists no low-cost 4 GB size; its cheapest is about $65 a month, about 1.5 months on $100.
The database is in Mumbai, so documents would be read in Indonesia: made-up documents only.
On 23 December Azure itself reported the subscription as `AzureForStudents`, enabled, with the spending limit **on**. The account may use 6 processors in each allowed region and this machine uses 2. A new account shows 0 until `Microsoft.Compute` is registered, which is free.

Taxes, if any, are extra. Switched off, the disk and address still cost about $6.29 a month.

Offer rules ([student page](https://azure.microsoft.com/en-us/free/students),
[terms](https://azure.microsoft.com/en-us/pricing/offers/ms-azr-0170p/)): 18 or older, full-time student, school email, one
subscription per person, $100 for 12 months, no card. When the credit runs out the subscription is switched off, not charged.
It is for learning and demonstrations, not for providing a service to others.

### Azure steps

In [Cloud Shell](https://shell.azure.com) (Bash, "No storage account required"):

1. `git clone -b integration/expo-redesign https://github.com/nandishk-0411/FinAI.git && cd FinAI`
2. `python3 worker/azure/azure_worker.py check` looks at the subscription, spending limit, regions and price. Creates nothing.
3. `... create` after approval. It stops unless this is a student subscription with the spending limit on.
4. `... status` until it says "Image: ready", then `... connect` for the two preview keys.
5. `... stop` and `... start` to save credit; `... delete` after the expo.

Safety: no inbound port is open and password login is off. `open-ssh` admits key-based SSH from one address, and
`close-ssh` closes it. The two keys are encrypted for the machine before they are sent and are kept there in a
file only root can read. Production's keys are refused. The reader restarts by itself after a crash or reboot.

## 2. Vercel preview checklist

The preview is a separate test copy of the site for the branch `integration/expo-redesign`, using the empty
database project `kycbot-expo-preview`. The live site is not touched.

### Status, 23 December 2026

This is a **testing preview** with the redesigned frontend. It is not the public site.

| Step | State |
|---|---|
| Ordinary settings, for this branch only | entered, see below |
| Login protection on previews | already on in Vercel: only members of the Vercel team can open it |
| Outside AI | off (`FINAI_AI_EXTERNAL=0`), and no AI key is entered |
| Production settings | unchanged; production secrets are limited to production, so this branch cannot read them |
| Three secrets | entered by the owner, for this branch only |
| Build | live since 23 December, `/api/health` and `/api/ready` answer 200 |
| Checked | officer and manager portals on the redesign; owner sign-in, upload and private storage **before** the redesign. Reading files: waits for the two keys on the Azure machine |

### Step 1. Three secrets (owner)

Vercel → project `finai` → Settings → Environment Variables → Add. For each: type **Sensitive**, environment
**Preview**, branch **`integration/expo-redesign`**. Never send these in chat.

| Name | Where to find it |
|---|---|
| `SUPABASE_DB_URL` | Supabase → project **kycbot-expo-preview** → Connect → Transaction pooler. Put the database password in place of the placeholder. If it is not known: Database settings → Reset database password (this project only). |
| `SUPABASE_SERVICE_ROLE_KEY` | the same project → Settings → API keys → secret or service role key |
| `FINAI_JWT_SECRET` | a new random value of at least 48 characters; do not reuse the production one |

Check the project name twice: `pannadesk` is production and must not be used here. Without these values the
preview refuses to start, on purpose, rather than losing data silently.

Demo accounts use the existing preview value of `FINAI_SEED_PASSWORD`.

Already entered for this branch: `SUPABASE_URL` (the preview project), `STORAGE_BACKEND=supabase`,
`SUPABASE_STORAGE_BUCKET`, `FINAI_REQUIRE_PERSISTENCE=1`, `FINAI_DEMO_MODE=1`, `FINAI_AI_PIPELINE=1`,
`FINAI_AGENTIC=1`, `FINAI_SEED_DEMO=1`, `FINAI_SEED_DEMO_CASES=0`, `FINAI_SEED_SYNTHETIC=0`, `FINAI_AI_EXTERNAL=0`,
`FINAI_ORIGINAL_VIEW=0`. `FINAI_REAL_KYC_ALLOWED` must **not** be set.

The worker needs the same three secrets and `SUPABASE_URL` in its own private file (`worker/worker.env`, never
committed), see `worker/worker.env.example`.

### Step 2. Builds for this one branch (after step 1)

Builds are **off** for every `fix/` and `integration/` branch. Once the secrets are in, one small commit changes two
places in `vercel.json`:

- in `deploymentEnabled`, add `"integration/expo-redesign": true`;
- in `ignoreCommand`, add `integration/expo-redesign) exit 1;;` before the `fix/*|integration/*` rule (1 builds, 0
  skips). Tested: only this branch and the ordinary branches build.

Pushing that commit starts the build. Remove both before this branch is ever merged into `main`.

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

1. Take `integration/expo-redesign` out of `vercel.json` in both places: no more builds of the branch.
2. Delete the preview deployment and the branch's settings in Vercel.
3. Stop the worker.

The live site and its database are not part of any of these steps, so there is nothing to undo there.
