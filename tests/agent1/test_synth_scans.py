import pytest

from finai.agent1.synth_scans import VARIANTS, json_lines, make_synthetic_scans


def test_json_lines_flattens_and_skips_marker():
    assert json_lines({"synthetic": True, "pan": "X", "a": {"b": 1}, "l": [{"n": "Z"}]}) == [
        "pan: X",
        "a_b: 1",
        "l_0_n: Z",
    ]


def test_make_synthetic_scans(tmp_path):
    pytest.importorskip("PIL")  # pillow is in the optional ocr extra, not in CI's dev install
    out = make_synthetic_scans(tmp_path)
    assert len(out) == 5 * len(VARIANTS) * 2  # 5 docs x variants x (png, pdf)
    assert all(o["path"].exists() and o["truth"] for o in out)
    png = next(o for o in out if o["path"].suffix == ".png")
    assert png["path"].read_bytes()[:4] == b"\x89PNG"
    pdf = next(o for o in out if o["path"].suffix == ".pdf")
    assert pdf["path"].read_bytes()[:5] == b"%PDF-"
    from pypdf import PdfReader

    assert not (PdfReader(str(pdf["path"])).pages[0].extract_text() or "").strip()  # image only
