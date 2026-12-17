"""TEMPORARY demo role resolver. TODO(security-pass): replace with real authentication (ADR-0008).

No passwords, no real identities: only synthetic demo ids such as CLIENT-DEMO-01.
"""

import re
from dataclasses import dataclass
from typing import Literal, Protocol

DEMO_BANNER = (
    "DEMO ONLY: upload synthetic documents only. Real personal or business KYC data must not be "
    "used here."
)


@dataclass(frozen=True)
class Identity:
    role: Literal["client", "officer"]
    session_label: str


class AuthProvider(Protocol):
    def resolve(self, demo_id: str | None) -> Identity | None: ...


class DemoAuthProvider:
    _RX = re.compile(r"^(CLIENT|OFFICER)-DEMO-\d{2}$")

    def resolve(self, demo_id: str | None) -> Identity | None:
        m = self._RX.match(demo_id or "")
        return Identity(m.group(1).lower(), demo_id) if m else None  # type: ignore[arg-type]
