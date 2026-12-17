"""Pluggable extraction client. v1 ships the interface and a deterministic fake only."""

from dataclasses import dataclass, field
from typing import Protocol

EXPECTED_FIELDS: dict[str, tuple[str, ...]] = {
    "PAN": ("legal_name", "pan"),
    "GST_CERTIFICATE": ("legal_name", "trade_name", "gstin", "business_address"),
    "UDYAM": ("trade_name", "pan", "udyam_number", "business_address"),
    "SHOP_ACT_LICENCE": ("issue_date", "expiry_date"),
    "PARTNERSHIP_DEED": ("legal_name", "trade_name", "business_address", "authorized_signatories"),
    "UTILITY_BILL": ("trade_name", "business_address", "issue_date"),
    "UNKNOWN": (),
}


@dataclass(frozen=True)
class RequestPage:
    page: int
    lines: list[str]  # redacted; empty for a page already known to be unreadable


@dataclass(frozen=True)
class ExtractionRequest:
    source_file: str
    pages: list[RequestPage]
    expected_fields: dict[str, tuple[str, ...]] = field(default_factory=lambda: EXPECTED_FIELDS)

    def prompt(self) -> str:
        """Redacted text inside clear delimiters; a real client sends this with no tools."""
        body = "\n".join(
            f"<<<PAGE {p.page}>>>\n"
            + "\n".join(f"{n}: {t}" for n, t in enumerate(p.lines, 1))
            + "\n<<<END PAGE>>>"
            for p in self.pages
        )
        return f"<<<DOCUMENT {self.source_file}>>>\n{body}\n<<<END DOCUMENT>>>"


@dataclass(frozen=True)
class Scope:
    pointer_prefix: str | None = None  # JSON sources
    lines: tuple[int, int] | None = None  # inclusive line range, text sources
    page: int | None = None  # None = every page of the file


@dataclass(frozen=True)
class RawField:
    value: str | list[str] | None
    page: int
    line: int | None = None
    json_pointer: str | None = None


@dataclass(frozen=True)
class Segment:
    type: str
    scope: Scope
    fields: dict[str, RawField]


@dataclass(frozen=True)
class ExtractionResponse:
    segments: list[Segment]
    legibility: dict[int, float]  # page -> 0..1


class LLMClient(Protocol):
    def extract(self, request: ExtractionRequest) -> ExtractionResponse: ...


class FakeLLMClient:
    """Keyed by source_file; raises on an unknown file; records every request."""

    def __init__(self, responses: dict[str, ExtractionResponse]):
        self.responses = responses
        self.calls: list[ExtractionRequest] = []

    def extract(self, request: ExtractionRequest) -> ExtractionResponse:
        self.calls.append(request)
        if request.source_file not in self.responses:
            raise KeyError(f"no fake response for {request.source_file}")
        return self.responses[request.source_file]
