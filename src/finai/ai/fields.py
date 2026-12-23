"""Typed extraction results. Every field keeps where it came from and how sure the reading is.

Rules enforced by the types, not by convention:
- `observed` is the text exactly as read; `normalized` is only ever a lossless re-formatting
  (case, spacing), never a correction. A suspected misread is reported, not repaired.
- `reading_uncertainty` is about how well the characters were READ. It says nothing about whether
  the document is genuine; no field type carries an "authentic" flag.
- Missing fields are absent. There is no placeholder value.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Short = Annotated[str, StringConstraints(max_length=400)]


class Verification(StrEnum):
    """Vocabulary shared by every check. Kept deliberately small and literal."""

    FORMAT_CHECKED = "format_checked"  # shape/checksum valid; says nothing about the real world
    MATCHED = "information_matched"  # agrees with another document in this file
    EXTERNALLY_VERIFIED = "externally_verified"  # authorised source confirmed (never in this build)
    NOT_VERIFIED = "not_verified"
    DISCREPANCY = "discrepancy_found"
    UNREADABLE = "unable_to_read"


Method = Literal["text_layer", "ocr", "json", "plain_text"]


class Evidence(BaseModel):
    """Pointer to the exact place a value came from. IDs are stable within one document version."""

    model_config = ConfigDict(frozen=True)
    evidence_id: str  # e.g. "doc_ab12:v1:p2:l5"
    document_id: str
    version: int
    page: int = Field(ge=1)
    line: int = Field(ge=1)
    bbox: tuple[float, float, float, float] | None = None  # x0,y0,x1,y1 as 0..1 of the page


class ExtractedField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(min_length=1, max_length=60)]
    observed: Short
    normalized: Short | None = None
    method: Method
    document_id: str
    document_version: int
    page: int
    evidence: Evidence
    reading_uncertainty: float = Field(ge=0, le=1)  # 0 = every character read with high confidence
    reason: Short
    verification: Verification = Verification.NOT_VERIFIED
    suspected_injection: bool = False


class PageRead(BaseModel):
    page: int
    method: Method | Literal["none"]
    line_count: int
    mean_confidence: float | None = None
    rotation_degrees: int = 0
    deskew_degrees: float = 0.0
    quality: Literal["ok", "low", "unreadable"] = "ok"
    languages: list[str] = []


class QrCode(BaseModel):
    """How a QR code compares with the print. Its contents are deliberately not here."""

    model_config = ConfigDict(extra="forbid")
    page: int
    result: Literal["agrees", "differs", "not_comparable", "unreadable", "instructions"]
    agrees: list[str] = []  # names of the printed details, never their values
    differs: list[str] = []
    evidence_ids: list[str] = []


class ReadStatus(StrEnum):
    OK = "ok"
    NEEDS_REVIEW = "needs_review"  # readable in part; ask for a clearer copy or have a person look
    UNREADABLE = "unreadable"
    PASSWORD_PROTECTED = "password_protected"
    CORRUPT = "corrupt"
    UNSUPPORTED = "unsupported"
    REJECTED = "rejected"  # failed a safety check (size, pages, active content, bomb)
    OCR_UNAVAILABLE = "ocr_unavailable"


class TableRow(BaseModel):
    page: int
    line: int
    cells: list[str]
    amounts: list[str] = []  # numeric-looking cells, exactly as written
