LEGIBILITY_MIN = 0.80
NON_PRINTABLE_MAX_RATIO = 0.30
MAX_VALUE_LEN = 300
SCHEMA_VERSION = "1.0"

# Matched case-insensitively against page text with whitespace collapsed.
INJECTION_PATTERNS = (
    "ignore previous instructions",
    "ignore all previous instructions",
    "disregard the above",
    "you are now",
    "reveal the system prompt",
)
