"""One honest way for the orchestration agents to ask a model a typed question.

Every answer carries the execution `mode`:
- `model`        a genuine model call returned this answer (validated later by the caller);
- `sample`       the configured decider is the offline sample generator: nothing was asked of a model;
- `unavailable`  a model is configured but did not answer (down, timeout, bad transport, privacy gate);
- `deterministic` is set by callers when rule code, not a model, produced the result.
Callers never relabel `sample` or `unavailable` output as `model`.
"""

from __future__ import annotations

from dataclasses import dataclass

from finai.agents.decision import DecisionError
from finai.agents.ollama_client import SYSTEMS
from finai.gates import pii_guard

MODES = ("model", "deterministic", "sample", "unavailable", "human_review_required")


@dataclass
class ModelAnswer:
    mode: str  # model | sample | unavailable
    data: dict | None = None
    error: str | None = None  # short code, never document text
    provider: str | None = None


def ask(decider, task: str, payload: dict) -> ModelAnswer:
    if decider is None:
        return ModelAnswer("unavailable", error="no_model_configured")
    name = getattr(decider, "name", "unknown")
    if name == "sample":
        return ModelAnswer("sample", provider="sample")
    if pii_guard(payload) != payload:  # only ids/counts/statuses may leave the process
        return ModelAnswer("unavailable", error="privacy_gate", provider=name)
    try:
        if hasattr(decider, "_ask") and name == "claude":
            out = decider._ask(SYSTEMS[task], payload, 700)
        else:
            out = decider.complete(task, payload)
    except DecisionError:
        return ModelAnswer("unavailable", error="model_error", provider=name)
    except Exception:  # noqa: BLE001 - a broken backend must never break the workflow
        return ModelAnswer("unavailable", error="model_error", provider=name)
    if not isinstance(out, dict):
        return ModelAnswer("unavailable", error="not_an_object", provider=name)
    return ModelAnswer("model", data=out, provider=name)
