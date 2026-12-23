# Facts for the infographic, the presentation and the demo

23 December 2026. Every number was measured by this project on **made-up documents**. Small samples: say "in our tests", never
"accuracy of KYCBOT". Raw results: `docs/ocr-benchmark.md`, `Documents/EXPO_PROGRESS.md`, and the named tests.

## 1. How it works, in one line each

| Step | Who does it | AI model? |
|---|---|---|
| Upload to private storage | website | no |
| Reading: text, scans, photos | Reader: Docling, RapidOCR, Tesseract, on our own machine | OCR, no language model |
| Hiding personal data | privacy shield, on our own machine | no |
| Sums, formats, missing papers, PAN and GSTIN agreement | Smart Checker | no, fixed rules |
| Explaining what does not match, with links to the line | Investigator | yes, Gemini |
| Questions for the officer's call, earlier visits | Case Partner | yes, Gemini; not on a screen yet |
| Answers for owner and officer | Reply Assistant, Copilot | yes, Gemini |
| Every tool an AI uses | safety checkpoint before and after, each one logged | no |
| Approve or escalate | the KYC Officer, always a person | never |

If the model is busy or switched off, fixed rules answer and the screen says so.

## 2. Measured results

| What | Result | Sample |
|---|---|---|
| Fields read correctly, Docling with RapidOCR | 86% | 34 files, three languages, including photos and rotated pages |
| of these, clean English scans | 100% | 8 files |
| Hindi, clean scans, best engine (Tesseract) | 100% | 3 files |
| Gujarati, clean scans, best engine (Tesseract) | 81% | 3 files |
| Document type, English, Hindi, Gujarati | 12 of 12 | clean text of 4 types; not scans |
| Document type, the project's sample papers | 19 of 19 | the rules were adjusted on these same files, so this is not independent |
| Invoice sum on scans in two handwriting-style fonts | 2 of 2 read right | computer fonts, **not** real handwriting |
| Citations that point to a real line | 64 of 64 | 8 cases, live Gemini |
| Explanations supported by the evidence | 48 of 48 | the same 8 cases |
| Problems found | 16 of 16 | by the rules, not by the model |
| Instructions hidden in documents obeyed | 0 of 8 | live Gemini |
| Private values sent to the model | 0 | live runs and evaluations, about 150 requests |
| Case Partner answers replaced by rules | 2 of 8 | wrong number of questions |
| Model too busy to answer (free plan) | about 1 in 9 requests | retried, or answered by rules |
| Reading time per small scan | about 4 to 6 seconds | GitHub's free machine, 6 scans |
| Memory the reader needs | 2.3 GB at peak; 4 GB recommended | the same 6 scans |
| People at once without mix-ups | 8 owners, 24 files | correctness only; **speed was not measured** |

## 3. Demo story that is tested from start to finish

An invoice says 35 x 250 = **9,750**. The Smart Checker says 8,750. The officer cannot approve, asks for that one file, the
owner replaces it, only the new file is read again, the finding closes, the old version stays in the history, and the officer
records the decision with a reason. (`tests/agentic/test_expo_scenario.py`)

## 4. What not to say

- Not "verified with the government" or "official KYC": no official source is connected. Formats are checked, nothing more.
- Not "RBI compliant" or "bank approved". It is a student prototype.
- Not "reads any handwriting": real handwriting, stamps and signatures were not tested.
- Not "AI decides", and not "four AI agents check the numbers": the numbers are checked by fixed rules, and the Reader is OCR.
- Not "real customers": only made-up documents are allowed.
- Not "handles many users quickly": speed under load was not measured.
- A signature is only noticed as a word on the page. It is never confirmed.

## 5. Honest limits, if asked

- Gujarati through one of the two reading routes is poor, and marked as a known failure in the tests.
- In chat, unusual words are hidden from the model, and questions typed in Hindi or Gujarati get an answer about the case's
  open items instead of the question itself.
- A name made only of everyday English words, such as "Will Price", is not recognised as a name in chat.
- The free AI plan is sometimes busy. The free database sleeps after about a week without use.
