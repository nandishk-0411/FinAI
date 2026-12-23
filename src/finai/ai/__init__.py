"""AI-assisted KYC pipeline: document reading, privacy shield, durable jobs, checks, investigator.

Everything here is free and local by default. Nothing in this package calls a paid service unless
an operator sets provider credentials, and real-customer processing stays off unless
`FINAI_AI_PIPELINE=1` *and* `FINAI_REAL_KYC_ALLOWED=1` are both set (see docs/ai-pipeline.md).
"""

PIPELINE_VERSION = "ai-1.0.0"
