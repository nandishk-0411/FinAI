"""Indian identifiers and phone numbers, however a scan or a typist mangles the surroundings.

Each string must be unreadable after the model-egress sanitiser and must be refused raw by the
egress gate. The redactors use the same detector, so a page cannot keep what a prompt would drop.
"""

import re

import pytest

from finai.ai.privacy import PrivacyBlocked, PrivacyGate
from finai.pii import sensitive_spans

PHONE = "9876543210"
CASES = {
    # phones
    "underscore": "Ph_9876543210",
    "underscore_both": "tel_9876543210_home",
    "letters_before": "mob9876543210",
    "letters_after": "9876543210home",
    "punct": "(9876543210).",
    "colon": "Mobile:9876543210",
    "plus91": "+91-98765-43210",
    "plus91_glued": "tel+919876543210",
    "zero_prefix": "09876543210",
    "double_zero_cc": "00919876543210",
    "extra_digits_after": "98765432101",
    "extra_digits_before": "19876543210",
    "spaces": "98765   43210",
    "newline": "98765\n43210",
    "dots": "98765.43210",
    "slashes": "987-654-3210",
    "brackets": "(+91) 98765 43210",
    "nbsp": "98765\u00a043210",
    "ocr_O": "987654321O",
    "ocr_l": "98765432lO",
    "ocr_I_S_B": "9B765432I0",
    "fullwidth": "\uff19\uff18\uff17\uff16\uff15\uff14\uff13\uff12\uff11\uff10",
    "devanagari": "\u096f\u096e\u096d\u096c\u096b\u096a\u0969\u0968\u0967\u0966",
    "zero_width": "98765\u200b43210",
    # aadhaar
    "aadhaar": "2345 6789 0123",
    "aadhaar_underscore": "uid_234567890123_x",
    "aadhaar_dashes": "2345-6789-0123",
    "aadhaar_dots": "2345.6789.0123",
    "aadhaar_ocr": "2345 6789 O123",
    # PAN
    "pan": "ABCDE1234F",
    "pan_underscore": "file_ABCDE1234F_scan",
    "pan_letters": "panABCDE1234Fx",
    "pan_lower": "abcde1234f",
    "pan_mixed": "AbCdE1234f",
    "pan_spaced": "ABCDE 1234 F",
    "pan_ocr_digit": "ABCDE12E4F".replace("E4F", "34F").replace("1234", "I234"),
    "pan_ocr_O": "ABCDE1O34F",
    # other
    "email_underscore": "id_asha.k@example.com_1",
    "email_spaced": "asha.k @ example.com",
    "email_upper": "ASHA@EXAMPLE.COM",
    "account": "A/c No: 00112233445566",
    "gstin_lower": "24abcde1234f1z5",
    "voter": "XYZ1234567",
}

SAFE = [
    "Total: 1,50,000.00",
    "Invoice date 01/04/2022 to 31/03/2023",
    "GSTIN registration shape was checked",
    "Page 2 of 14, line 37",
    "Opening balance 100000 closing 150000",
    "Finding C-07 and evidence E12",
    "Rupees 4500000 received in October 2026",
    "Recorded 2026-12-22T10:15:30+00:00",
    "Seen on 22.12.2026 10:15 and 01-04-2022 - 31-03-2023",
    "Totals 1500000.00 2000000.00",
]


def normal(s: str) -> str:
    return re.sub(r"[\W_]+", "", s).lower()


@pytest.mark.parametrize("name", CASES)
def test_identifier_is_removed_and_refused_raw(name):
    raw = CASES[name]
    out = PrivacyGate().sanitize_text(raw)
    assert sensitive_spans(out) == [], out
    for digits in re.findall(r"[0-9]{6,}", normal(out)):
        assert digits not in normal(raw), out
    PrivacyGate().egress_check({"x": out})
    with pytest.raises(PrivacyBlocked):
        PrivacyGate().egress_check({"x": raw})


@pytest.mark.parametrize("text", SAFE)
def test_ordinary_case_text_is_left_alone(text):
    assert sensitive_spans(text) == []
    PrivacyGate().egress_check({"x": text})
