# Turning on Gemini

Carried out on 24 December 2026; results are in `EXPO_PROGRESS.md`.
deployed site. An earlier test on a laptop (22 December, `docs/live-gemini-test.md`) used this model and passed.

## Which agent runs where

| Agent | Runs on | Uses Gemini | Also needs the manager's "Live" switch |
|---|---|---|---|
| Investigator (case report behind the findings) | Azure reader | yes | no |
| Investigator's explanations, Case Partner | Azure reader; Vercel when an officer presses Analyse | yes | **yes** |
| Supervisor, officer choice, wording of owner messages | Azure reader; Vercel for steps started by a click | yes | **yes** |
| Copilot | Vercel | yes | no |
| Case report text ("refresh": server route only, no button in the screens, so visitors always see the fixed-rules text) | Vercel | not in use | no |
| Reply Assistant (owner and officer chat) | Vercel | yes | **yes** |
| Reader (Docling and OCR) | Azure reader | never | no |
| Smart Checker | Azure reader | never | no |
| Approval, rejection, request for more | a person | never | no |

Both places need the setting. **On the live site a manager chose "Sample" on 23 December, and that choice is stored**: with a key but without the
switch to Live, half of the agents would go on without a model, and say so.

## What protects people

- Only masked text leaves; each request passes the privacy gate, and a value it does not trust stops the call. Files and images are never sent.
- One gate for all model traffic (`src/finai/egress.py`). With `FINAI_AI_EXTERNAL=0` nothing leaves, whatever else is set.
- The free Gemini tier may use what is sent to improve Google's products, and people may read it. So: **made-up documents only**.
  Calls are refused if real documents are ever allowed without a paid project.
- Blocked cases (`FINAI_HOLD_CASES`) never reach a model, not in chat, copilot or reports either.
- An answer that cites a line that does not exist is thrown away. No model can approve, reject or change a check.
- Limits: 10 chat questions, copilot questions and report refreshes a minute for each person; three tries when Google is busy, then the plain answer, marked as not AI.
  Google's own free limits count per project, are not published for this model, and are shown in AI Studio under "Rate limit". The daily count
  starts again at midnight Pacific time, about 13:30 in India.

Tests: `tests/security/test_model_egress.py`, `test_gemini.py`, `test_ai_unavailable.py`, `tests/ai/test_azure_worker.py`.

## Steps (**owner** where marked)

Do this after the live workflow test (`EXPO_LIVE_TEST.md`) has passed without Gemini.

1. PR 74 is live, and the reader has been updated to the same version. The switch and the protection of blocked cases are in it.
2. **Owner:** open https://aistudio.google.com/apikey, "Create API key", in a project **without billing**. Look at its limits under
   "Rate limit". The account holder must be 18 or older. Keep the key to yourself: not in chat, not in a file in this repository.
3. **Owner approves** sending masked text of made-up documents to Google.
4. Vercel, project `finai`, Settings, Environment Variables, **Production only**:
   - without secrets: `FINAI_LLM_PROVIDER` = `gemini`, `FINAI_LLM_MODEL` = `gemini-3.5-flash-lite`, `FINAI_LLM_TIMEOUT` = `8`, and
     `FINAI_AI_EXTERNAL` changed from `0` to `1`;
   - the **owner** adds `GEMINI_API_KEY`, marked Sensitive.
   A page may take 60 seconds at most on Vercel, so three tries must fit in it. If Google hangs for all of them, "Analyse" can still run out
   of time; press it again.
5. Build the live version again and promote it. Settings act only on a new build.
6. Cloud Shell, in `~/FinAI`: `python3 worker/azure/azure_worker.py gemini-on`. Type `turn Gemini on`, then the **owner** pastes the key; only dots
   are shown. Google is asked only whether key and model exist; if it says no, nothing changes. `ACCEPTED` means it is on.
7. **Manager:** Governance, System, AI mode, **Live**.

## Proving that it is live

One new case with the made-up papers in `C:\Users\Nandi\KYCBOT-demo-papers-gemini`, taken through steps 2 to 12 of `EXPO_LIVE_TEST.md`; ask the
copilot "Why was the invoice flagged?" and, as the owner, "What do I still have to send?" on the way. An agent counts as live only when its own
record says so:

| Agent | Record |
|---|---|
| Reader's connection | `worker_heartbeats.ai_mode` = `live`; Manager, Workers, "AI mode" |
| Investigator | `ai_case_results.provider` = `gemini` and status not `model_unavailable` |
| Supervisor | `agent_actions.mode` = `model`; Manager, "What ran the agents" |
| Officer choice | `mode` = `model` in the assignment list |
| Owner messages | `communication_log.generation_mode` = `model` |
| Explanations, Case Partner | the "by" note in the audit history names Gemini |
| Copilot | the answer's provider is Gemini, with a citation that opens the right line |
| Reply Assistant | the answer is not marked "sample" or "rules only" |

Then switch to Sample and check that the same pages say so. A step that stayed on rules or was refused by Google is reported as that.

## Turning it off

Fastest: the manager's switch to Sample stops the agents marked "yes" in the last column at once. Fully: `gemini-off` in Cloud Shell (also removes the
key there), `FINAI_AI_EXTERNAL=0` on Vercel, and a new build. Revoking the key in AI Studio stops everything at once; the site then falls back to rules.
