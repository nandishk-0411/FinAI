# FinAI

AI-assisted compliance and credit-risk tooling for Indian lenders. Two products share this repo: the branch KYB onboarding checker, and the Borrower Detective, which tests whether an odd-looking borrower's numbers can be trusted.

## Borrower Detective

**Analyst**:
The credit analyst who decides on a loan and uses the Detective's output. The analyst, not the Detective, makes the decision.
_Avoid_: User, officer (the branch officer belongs to the KYB checker)

**Borrower**:
The business applying for or holding a loan whose figures are under review.
_Avoid_: Customer, client, applicant

**Figures**:
The borrower's reported numbers by period, read from `figures.csv`.
_Avoid_: Financials, data, numbers

**Evidence**:
A single sourced finding about the borrower, one row of `evidence.csv`, identified by an ID such as E1. Written by the analyst.
_Avoid_: Fact, proof, note

**Owner's account**:
What the borrower's owner says explains the numbers. It is Evidence, but only ever a claim by an interested party.
_Avoid_: Story, explanation (an Explanation is the Detective's, not the owner's)

**Source rank**:
The fixed, visible ordering of how far a kind of source is believed: statutory records, then bank statements, then third-party documents, then the borrower's own statements.
_Avoid_: Credibility score, weight

**Anomaly**:
A deviation in the Figures flagged by a fixed ratio check, for example receivables growing faster than sales. Only Anomalies are investigated.
_Avoid_: Red flag, issue, alert

**Source type**:
The kind of source an Evidence row comes from, one of statutory, bank, third_party or borrower, set by the analyst. It decides the row's Source rank.
_Avoid_: Source category, origin

**Catalogue**:
The written list of Explanations the Detective works through for each kind of Anomaly, each tagged benign or adverse. The model may add its own, marked model-added, and these can never alone drive the Risk band.
_Avoid_: Playbook, library, taxonomy

**Signature**:
The full set of things Evidence must show for a Catalogue Explanation to be supported. A partial match leaves the Explanation untested, with the matched part noted.
_Avoid_: Pattern, fingerprint

**Explanation**:
A candidate reason for an Anomaly proposed by the Detective, tested against Evidence.
_Avoid_: Hypothesis, theory, scenario

**Verdict**:
The status of an Explanation after testing: **supported**, **contradicted** or **untested**, with the Evidence IDs that decide it. Supported needs a row of bank rank or above, or two independent third-party rows; borrower-rank Evidence alone leaves it untested and marked claimed. A benign and an adverse Explanation can both be supported. An Explanation that cites no Evidence is dropped.
_Avoid_: Conclusion, finding

**Risk band**:
The Detective's overall reading of the borrower, derived by fixed rules from the Verdicts: high if any adverse Explanation is supported; elevated if none is supported but any is untested; low only if every adverse one is contradicted and a benign one is supported (or no Anomaly was found). The model can never lower it. Never an approve or decline recommendation.
_Avoid_: Score, rating, grade

**Next check**:
A piece of missing Evidence that the Catalogue names as settling an Explanation, listed for untested or competing Explanations and ordered by how many open adverse Explanations it settles.
_Avoid_: Follow-up, recommendation, to-do

**Outcome**:
How the loan actually turned out (repaid, late or defaulted, and the real cause), recorded later against a stored Review. Kept for future calibration; nothing learns from it yet.
_Avoid_: Result, feedback

**Review**:
One run of the Detective for one borrower, from the two input files to the Verdicts, Risk band and Next checks. Its inputs and outputs are stored for audit.
_Avoid_: Analysis, session, case
