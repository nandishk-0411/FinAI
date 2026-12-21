# Real AI functionality: plan (synthetic data only)

## 1. What is real and what is simulated today
| Capability | Today | Gap |
|---|---|---|
| Reading text, JSON, text-layer PDF | Real, rule-based | none for these formats |
| OCR of scans and photos | Code exists, off by default, tested against a stub only | install, verify on real images, host on a worker |
| Field extraction by model (Agent 1) | **Simulated**: only `FakeLLMClient` | write a real `LLMClient` |
| Document classification | Filename and keyword rules only | model-assisted classifier with rule fallback |
| Consistency checks (Agent 2) | Real, deterministic (GSTIN checksum, PAN, expiry, names) | keep deterministic (ADR 0003) |
| Risk flags | Real rules; Investigator/Case Partner are **simulated** | model-written explanations on top of rule flags |
| Officer assistance | Chat reply can call Claude (Live mode); drafts held for officer Send | summaries, cited Q&A over extracted facts |

Rule: the model never decides. Extraction values must be grounded in source text (ADR 0002), checks stay in code
(ADR 0003), and every model answer passes the existing PII, client-safety and no-promise gates.

## 2. Target architecture
Vercel FastAPI (unchanged) -> private **AI worker** (Python, same repo) that does OCR and calls a model through a
provider-neutral `LLMClient` (adapters: Anthropic, OpenAI, Gemini, local via Ollama/vLLM). Flow: file -> OCR if needed
-> redact (existing shield) -> model extraction with a JSON schema -> grounding check (drop ungrounded) -> Agent 2
deterministic checks -> risk flags -> officer view. Documents are sent to a model only after redaction, and only when
a manager has set Live mode.

## 3. Phases, each test-first on synthetic packets (`data/synthetic_apps`, golden outputs)
1. **OCR** (free): install `finai[ocr]`, run RapidOCR on synthetic scans, record accuracy on a golden set.
2. **LLM adapter** (free to build): `AnthropicLLMClient` implementing `LLMClient.extract`, tested with mocked HTTP:
   schema validation, grounding rejection, retries, timeouts, no raw PII in prompts, fail closed to sample.
3. **Classification**: rules first, model fallback, confusion matrix on synthetic docs.
4. **Explanations and officer workflow**: model-written, cited summaries of rule flags; drafts only.
5. **Evaluation harness**: field precision/recall, grounding rate (must be 100%), leak tests, cost per case.
6. **Live trial** with synthetic documents and your key, then a go/no-go review before any real customer file.

## 4. Providers (prices change; indicative, verify before relying)
| Option | Strengths | Indicative price (per 1M tokens in/out) | Privacy notes |
|---|---|---|---|
| Anthropic Claude (already wired for chat) | strong structured output and PDF input; existing adapter | Sonnet class about $2/$10 to $3/$15; Haiku class cheaper | API data not used for training by default; zero-retention by agreement |
| OpenAI | strong vision, broad tooling | flagship about $2.50-$5 / $15-$30; small models far cheaper | similar API terms; check retention |
| Google Gemini | cheapest Flash tier, native PDF/image | Flash about $0.75-$1.50 / $7.50 | use paid tier (free tier may use data to improve products) |
| Local/open source (Ollama, vLLM + Qwen-VL or similar, Docling) | data never leaves your machine | no per-token fee; hardware cost | best privacy; lower accuracy, needs GPU for speed |

Estimate (assumptions: 6 documents x 3 pages x about 1,500 vision tokens, about 6k output tokens per case): roughly
27k in + 6k out per case, about **$0.05-$0.25 per case**, so about $50-$250 per 1,000 cases. Batch mode halves it;
prompt caching cuts repeats. OCR self-hosted has no API fee but needs a 2-4 GB RAM worker.

## 5. Privacy and compliance
Real KYC data is personal data under India's DPDP Act: lawful basis and consent, data-processing agreement with the
provider, zero-retention/no-training terms, data-residency decision, retention and deletion policy, audit of every
view (already built), and bank sign-off. ADR 0001: signatory names currently go to the model unmasked; use a local
model for that field if the bank requires. Do not enable real customer documents until all of this is signed off.

## 6. Who does what
- **Free, I can do now:** phases 2 (mocked), 3, 5 harness, tests for gates and prompts; OCR phase 1 needs a multi-GB
  free download (docling/torch) that I will only do on your OK.
- **Paid:** model API usage for the live trial (small, a few dollars on synthetic data); an always-on OCR worker host
  (about $5-$25/month, unverified); Supabase staging/branches.
- **You:** choose provider and create the API key yourself (stored as a Production secret by you), approve live
  trial, legal/compliance sign-off, decide data residency.
