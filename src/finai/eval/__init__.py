"""Evaluation harness for KYCBOT's AI: golden outputs on synthetic packets, free to run.

`python -m finai.eval` runs the pipeline with the deterministic sample client or a scripted mock
of the model (no network, no key) and reports extraction precision/recall, grounding, PII leaks,
citation validity, refusal/fallback behaviour and an estimated cost per case."""
