from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

DocumentType = Literal[
    "PAN",
    "GST_CERTIFICATE",
    "UDYAM",
    "SHOP_ACT_LICENCE",
    "PARTNERSHIP_DEED",
    "UTILITY_BILL",
    "UNKNOWN",
]
FieldName = Literal[
    "legal_name",
    "trade_name",
    "pan",
    "gstin",
    "udyam_number",
    "business_address",
    "issue_date",
    "expiry_date",
    "authorized_signatories",
]
FieldStatus = Literal["FOUND", "NOT_PRESENT", "UNGROUNDED", "ON_UNREADABLE_PAGE"]
PageStatus = Literal["OK", "UNREADABLE_NEEDS_RESCAN"]
PageFlag = Literal["SUSPECTED_INJECTION"]
DocumentStatus = Literal["OK", "REDACTION_FAILED"]
PacketStatus = Literal["COMPLETE", "NEEDS_ATTENTION"]
HitCategory = Literal[
    "aadhaar",
    "phone",
    "email",
    "non_business_pan",
    "pre_masked",
    "rescan_hit",
]
Text = Annotated[str, StringConstraints(max_length=300)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Citation(Strict):
    source_file: str
    page: int = Field(ge=1)
    line: int | None = Field(default=None, ge=1)  # .txt and .pdf
    json_pointer: str | None = None  # .json

    @model_validator(mode="after")
    def _one_locator(self):
        if self.line is not None and self.json_pointer is not None:
            raise ValueError("line and json_pointer are mutually exclusive")
        return self


class ExtractedField(Strict):
    value: Text | list[Text] | None
    status: FieldStatus
    citation: Citation | None

    @model_validator(mode="after")
    def _status_matches_shape(self):
        c = self.citation
        located = c is not None and (c.line is not None or c.json_pointer is not None)
        ok = {
            "FOUND": self.value is not None and located,
            "NOT_PRESENT": self.value is None and c is None,
            "UNGROUNDED": c is not None,
            "ON_UNREADABLE_PAGE": self.value is None and c is not None,
        }[self.status]
        if not ok:
            raise ValueError(f"field shape does not match status {self.status}")
        return self


class Page(Strict):
    page: int = Field(ge=1)
    status: PageStatus
    flags: list[PageFlag] = Field(default_factory=list)


class Document(Strict):
    type: DocumentType
    source_file: str
    status: DocumentStatus
    pages: list[Page]
    fields: dict[FieldName, ExtractedField]

    @model_validator(mode="after")
    def _checks(self):
        if self.status == "REDACTION_FAILED" and self.fields:
            raise ValueError("a withheld document has no fields")
        for name, f in self.fields.items():
            if isinstance(f.value, list) != (
                name == "authorized_signatories" and f.value is not None
            ):
                raise ValueError(f"{name}: list values are only for authorized_signatories")
        return self


class RedactionCounts(Strict):
    aadhaar: int = Field(ge=0)
    phone: int = Field(ge=0)
    email: int = Field(ge=0)
    non_business_pan: int = Field(ge=0)


class PageRedaction(Strict):
    source_file: str
    page: int = Field(ge=1)
    counts: RedactionCounts
    pre_masked: int = Field(ge=0)


class RedactionHit(Strict):
    category: HitCategory
    citation: Citation  # location only, never a value


class RedactionLog(Strict):
    counts: RedactionCounts  # totals
    pre_masked: int = Field(ge=0)
    pages: list[PageRedaction]
    hits: list[RedactionHit]


class SkippedFile(Strict):
    source_file: str
    reason: Literal["UNSUPPORTED_EXTENSION", "UNPARSEABLE", "OCR_UNAVAILABLE"]


class SanitizedPacket(Strict):
    schema_version: Literal["1.0"]
    packet_id: str
    status: PacketStatus
    documents: list[Document]
    skipped_files: list[SkippedFile]
    redaction_log: RedactionLog

    @model_validator(mode="after")
    def _status_is_derived(self):
        clean = (
            not self.skipped_files
            and all(d.status == "OK" for d in self.documents)
            and all(p.status == "OK" and not p.flags for d in self.documents for p in d.pages)
            and all(
                f.status in ("FOUND", "NOT_PRESENT")
                for d in self.documents
                for f in d.fields.values()
            )
        )
        if (self.status == "COMPLETE") != clean:
            raise ValueError("status does not match contents")
        return self
