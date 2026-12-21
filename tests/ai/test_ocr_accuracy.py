"""Genuine OCR on the synthetic scans from the OCR-fixtures session (PNG and image-only PDF).

Measures how many ground-truth values our reader recovers verbatim. Synthetic machine print only:
real photos, handwriting and stamps will score lower.
"""

import pytest

from finai.ai.ocr import rapidocr_installed  # noqa: E402

if not rapidocr_installed():  # the classic package or the newer `rapidocr` both qualify
    pytest.skip("no RapidOCR package installed", allow_module_level=True)
pytest.importorskip("pypdfium2")
from finai.agent1.synth_scans import make_synthetic_scans  # noqa: E402
from finai.ai.docread import read_document  # noqa: E402
from finai.ai.ocr import make_engine  # noqa: E402


def value_exact(truth: list[str], text: str) -> float:
    vals = [ln.split(": ", 1)[1].strip() for ln in truth if ": " in ln]
    flat = " ".join(text.split())
    return sum(v in flat for v in vals) / max(len(vals), 1)


@pytest.fixture(scope="module")
def scans(tmp_path_factory):
    return make_synthetic_scans(tmp_path_factory.mktemp("scans"))


@pytest.fixture(scope="module")
def results(scans):
    eng = make_engine("rapidocr")
    out: dict[tuple[str, str], list[float]] = {}
    for s in scans:
        if s["variant"] not in ("clean", "skew"):
            continue
        r = read_document(s["path"].name, s["path"].read_bytes(), document_id="doc-acc", engine=eng)
        assert r.status.value in ("ok", "needs_review"), (s["path"].name, r.status)
        out.setdefault((s["path"].suffix, s["variant"]), []).append(
            value_exact(s["truth"], r.text())
        )
    return out


@pytest.mark.parametrize(
    "key", [(".png", "clean"), (".pdf", "clean"), (".png", "skew"), (".pdf", "skew")]
)
def test_value_recovery_on_synthetic_scans(results, key):
    scores = results[key]
    avg = sum(scores) / len(scores)
    print(f"value-exact {key}: {avg:.3f} over {len(scores)} docs")
    assert len(scores) == 5 and avg >= 0.80
