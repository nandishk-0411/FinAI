"""Model transports and a validated structured call. Free options first.

Providers (all optional; nothing is called unless configured):
- `anthropic`: Anthropic Messages API (paid, only with the operator's key).
- `openai_compat`: any OpenAI-style /chat/completions server. This is the free route: a local
  Ollama or LM Studio (`http://localhost:11434/v1`), or a free-tier hosted endpoint. Hosted free
  tiers may train on prompts, so use them with synthetic data only.
- `sample`: deterministic offline answers for tests and demos. Its output is always labelled
  `sample`; it can never be reported as completed live AI.
The caller sees one failure type, `LlmError`, with a short code and no document text.
"""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from typing import Protocol, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from finai import egress

T = TypeVar("T", bound=BaseModel)


class LlmError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code  # timeout | http_error | not_json | invalid_output | not_configured


class Transport(Protocol):
    name: str  # provider label shown to managers
    model: str
    mode: str  # live | local | sample
    external: bool  # True when data leaves this machine

    def complete(self, system: str, user: str, max_tokens: int) -> str: ...


def _is_local(url: str) -> bool:
    return egress.is_local(url)


@dataclass
class AnthropicTransport:
    key: str
    model: str = "claude-sonnet-5-5"
    client: httpx.Client | None = None
    name: str = "anthropic"
    mode: str = "live"
    external: bool = True
    URL = "https://api.anthropic.com/v1/messages"

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        if not self.key:
            raise LlmError("not_configured")
        http = self.client or egress.client(self.URL, 40)
        try:
            r = egress.send(
                http,
                "POST",
                self.URL,
                headers={
                    "x-api-key": self.key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "system": system,
                    "messages": [{"role": "user", "content": user}],
                },
            )
            r.raise_for_status()
            return "".join(
                b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text"
            )
        except egress.ExternalBlocked:
            raise LlmError("external_processing_disabled") from None
        except httpx.TimeoutException:
            raise LlmError("timeout") from None
        except (httpx.HTTPError, ValueError, AttributeError):
            raise LlmError("http_error") from None


@dataclass
class OpenAiCompatTransport:
    base_url: str
    model: str
    key: str = ""
    client: httpx.Client | None = None
    name: str = "openai_compat"

    @property
    def external(self) -> bool:
        return not _is_local(self.base_url)

    @property
    def mode(self) -> str:
        return "local" if _is_local(self.base_url) else "live"

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        http = self.client or egress.client(self.base_url, 120)  # local models are slow on CPU
        headers = {"Authorization": f"Bearer {self.key}"} if self.key else {}
        try:
            r = egress.send(
                http,
                "POST",
                self.base_url.rstrip("/") + "/chat/completions",
                headers=headers,
                json={
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                },
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"] or ""
        except egress.ExternalBlocked:
            raise LlmError("external_processing_disabled") from None
        except httpx.TimeoutException:
            raise LlmError("timeout") from None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            raise LlmError("http_error") from None


GEMINI_MODEL = "gemini-3.5-flash-lite"  # free tier; answered reliably where flash was busy


@dataclass
class GeminiTransport:
    """Google Gemini `generateContent`. A hosted model: blocked unless external AI is allowed."""

    key: str
    model: str = GEMINI_MODEL
    client: httpx.Client | None = None
    name: str = "gemini"
    mode: str = "live"
    external: bool = True
    backoff: float = 2.0  # seconds, doubled each time; free tiers are small and often busy
    attempts: int = 3  # timeouts, 429 and 5xx; after that the caller keeps the case retryable
    timeout: float = 120.0  # flash models on the free tier have been seen to take over 60 s
    BASE = "https://generativelanguage.googleapis.com/v1beta/models/"

    def complete(self, system: str, user: str, max_tokens: int = 1500) -> str:
        if not self.key:
            raise LlmError("not_configured")
        if not re.fullmatch(r"[a-z0-9][a-z0-9.\-]*", self.model):
            raise LlmError("not_configured")  # the model id becomes part of the URL
        url = f"{self.BASE}{self.model}:generateContent"
        http = self.client or egress.client(url, self.timeout)
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                # thinking tokens count against the output budget, so leave room and think little
                "maxOutputTokens": max(max_tokens, 4096),
                "thinkingConfig": {"thinkingLevel": "low"},
            },
        }
        try:
            for attempt in range(self.attempts):
                last = attempt == self.attempts - 1
                wait = self.backoff * (2**attempt)
                try:
                    r = egress.send(
                        http, "POST", url, headers={"x-goog-api-key": self.key}, json=body
                    )
                except httpx.TimeoutException:
                    if last:
                        raise
                    time.sleep(wait)
                    continue
                if (r.status_code == 429 or r.status_code >= 500) and not last:
                    asked = r.headers.get("retry-after", "")
                    time.sleep(min(30.0, float(asked)) if asked.isdigit() else wait)
                    continue
                break
            if r.status_code == 429:
                raise LlmError("rate_limited")
            r.raise_for_status()
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        except egress.ExternalBlocked:
            raise LlmError("external_processing_disabled") from None
        except httpx.TimeoutException:
            raise LlmError("timeout") from None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise LlmError("http_error") from None
        return text


def transport_from_env(env=os.environ) -> Transport | None:
    """None means no model is configured (the pipeline then reports rule-based mode)."""
    p = (env.get("FINAI_LLM_PROVIDER") or "").lower()
    if p == "anthropic" and env.get("ANTHROPIC_API_KEY"):
        return AnthropicTransport(
            env["ANTHROPIC_API_KEY"], env.get("FINAI_CLAUDE_MODEL", "claude-sonnet-5-5")
        )
    if p == "gemini":
        key = env.get("FINAI_LLM_KEY") or env.get("GEMINI_API_KEY") or ""
        if key:
            return GeminiTransport(
                key,
                env.get("FINAI_LLM_MODEL") or GEMINI_MODEL,
                timeout=float(env.get("FINAI_LLM_TIMEOUT") or 120),
            )
        return None
    if p in ("openai_compat", "ollama"):
        url = env.get("FINAI_LLM_BASE_URL") or (
            "http://localhost:11434/v1" if p == "ollama" else ""
        )
        if url and env.get("FINAI_LLM_MODEL"):
            return OpenAiCompatTransport(url, env["FINAI_LLM_MODEL"], env.get("FINAI_LLM_KEY", ""))
    return None


def extract_json(raw: str) -> dict:
    m = re.search(r"\{.*\}", raw or "", re.S)
    if not m:
        raise LlmError("not_json")
    try:
        out = json.loads(m.group(0))
    except ValueError:
        raise LlmError("not_json") from None
    if not isinstance(out, dict):
        raise LlmError("not_json")
    return out


def structured_call(
    transport: Transport, system: str, payload: dict, schema: type[T], *, retries: int = 1
) -> T:
    """One validated structured answer. Re-asks once with the validation error, then fails."""
    user = json.dumps(payload, ensure_ascii=False)
    last = ""
    for _ in range(retries + 1):
        raw = transport.complete(
            system, user + (f"\n\nYour previous reply was invalid: {last}" if last else ""), 1500
        )
        try:
            return schema.model_validate(extract_json(raw))
        except ValidationError as e:
            last = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:4])[
                :300
            ]
        except LlmError as e:
            last = e.code
    raise LlmError("invalid_output")
