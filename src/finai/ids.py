"""Random ids that the outbound privacy gate cannot mistake for a phone or Aadhaar number.

The gate withholds any ten-digit run, so ids are shaped to avoid one. The gate itself stays strict.
"""

import re
import secrets
import uuid

from finai.pii import sensitive_spans

_NO_DIGITS = str.maketrans("0123456789", "ghijklmnop")


def opaque_id(prefix: str) -> str:
    """`prefix-abcdefxghijklxmnopqr`: separators keep every digit run at six or fewer."""
    h = uuid.uuid4().hex
    return f"{prefix}-{h[:6]}x{h[6:12]}x{h[12:18]}"


def letters_only_id() -> str:
    """32 characters with no digits at all, for ids that had no prefix."""
    return uuid.uuid4().hex.translate(_NO_DIGITS)


def letters_only(hexdigest: str) -> str:
    """A digest as letters: the privacy checks read some hex runs as a PAN and would mask them."""
    return hexdigest.translate(_NO_DIGITS)


def invite_code() -> str:
    while True:
        code = "PD-" + secrets.token_hex(5).upper()
        if not re.search(r"\d{10}", code) and not sensitive_spans(code):
            return code
