"""Synthetic KYC documents with ground truth, for the OCR benchmark and tests.

Everything here is invented (names, numbers). Documents: PAN, GST certificate, Udyam (business
registration) and bank statement (with a table), each in English, Hindi and Gujarati.

Rendering: HTML -> PNG / PDF with headless Edge or Chrome when present (correct Indic shaping,
real tables, real text-layer PDFs). Without a browser, English falls back to PIL and Indic
documents are skipped (PIL has no complex-script shaping without libraqm). Degradations
(scan, rotate, skew, phone photo) are applied to the PNG deterministically.
"""

from __future__ import annotations

import io
import os
import random
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

WIDTH, HEIGHT = 1240, 1754  # A4 at 150 dpi
BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
)


@dataclass
class SynthDoc:
    doc_id: str
    doc_type: str  # pan_card | gst_certificate | udyam_registration | bank_statement
    lang: str  # en | hi | gu
    lines: list[str]  # ground-truth text, one per rendered line
    fields: dict[str, str]  # name -> value that must be read exactly
    table: list[list[str]] | None = None  # header + rows (bank statement)
    pages: list[list[str]] = field(default_factory=list)  # multi-page: lines per page


# -------------------------------------------------------------------------- content
_L = {  # label vocabulary per language
    "en": dict(
        pan_title="INCOME TAX DEPARTMENT",
        pan_sub="Permanent Account Number Card",
        name="Name",
        pan="PAN",
        dob_lbl="Date of Birth",
        father="Father Name",
        gst_title="Certificate of Registration",
        gst_sub="Goods and Services Tax",
        legal="Legal Name",
        trade="Trade Name",
        addr="Registered Address",
        reg="Date of Registration",
        udy_title="Udyam Registration Certificate",
        udy_no="Udyam Registration Number",
        ent="Name of Enterprise",
        typ="Type of Enterprise",
        org="Type of Organisation",
        bank_title="Bank Statement",
        acct="Account Number",
        period="Statement Period",
        hdr=["Date", "Description", "Debit", "Credit", "Balance"],
    ),
    "hi": dict(
        pan_title="आयकर विभाग",
        pan_sub="स्थायी खाता संख्या कार्ड",
        name="नाम",
        pan="पैन",
        dob_lbl="जन्म तिथि",
        father="पिता का नाम",
        gst_title="पंजीकरण प्रमाणपत्र",
        gst_sub="वस्तु एवं सेवा कर",
        legal="कानूनी नाम",
        trade="व्यापार नाम",
        addr="पंजीकृत पता",
        reg="पंजीकरण की तिथि",
        udy_title="उद्यम पंजीकरण प्रमाणपत्र",
        udy_no="उद्यम पंजीकरण संख्या",
        ent="उद्यम का नाम",
        typ="उद्यम का प्रकार",
        org="संगठन का प्रकार",
        bank_title="बैंक विवरण",
        acct="खाता संख्या",
        period="विवरण अवधि",
        hdr=["दिनांक", "विवरण", "नामे", "जमा", "शेष"],
    ),
    "gu": dict(
        pan_title="આવકવેરા વિભાગ",
        pan_sub="કાયમી ખાતા નંબર કાર્ડ",
        name="નામ",
        pan="પાન",
        dob_lbl="જન્મ તારીખ",
        father="પિતાનું નામ",
        gst_title="નોંધણી પ્રમાણપત્ર",
        gst_sub="વસ્તુ અને સેવા કર",
        legal="કાનૂની નામ",
        trade="વેપાર નામ",
        addr="નોંધાયેલ સરનામું",
        reg="નોંધણીની તારીખ",
        udy_title="ઉદ્યમ નોંધણી પ્રમાણપત્ર",
        udy_no="ઉદ્યમ નોંધણી નંબર",
        ent="એકમનું નામ",
        typ="એકમનો પ્રકાર",
        org="સંસ્થાનો પ્રકાર",
        bank_title="બેંક નિવેદન",
        acct="ખાતા નંબર",
        period="નિવેદન અવધિ",
        hdr=["તારીખ", "વિગત", "ઉધાર", "જમા", "બાકી"],
    ),
}
_NAMES = {  # fully invented
    "en": ("Test Traders", "Ramesh Testkumar", "Plot 12, Sample Road, Ahmedabad"),
    "hi": ("टेस्ट ट्रेडर्स", "रमेश टेस्टकुमार", "प्लॉट 12, सैंपल रोड, अहमदाबाद"),
    "gu": ("ટેસ્ટ ટ્રેડર્સ", "રમેશ ટેસ્ટકુમાર", "પ્લોટ 12, સેમ્પલ રોડ, અમદાવાદ"),
}
_NARR = {
    "en": [
        "Opening Balance",
        "NEFT Sample Supplier",
        "UPI Customer Receipt",
        "Cash Deposit",
        "Cheque 000123",
        "Electricity Bill",
        "RTGS Vendor Payment",
        "Interest Credit",
    ],
    "hi": [
        "प्रारंभिक शेष",
        "एनईएफटी आपूर्तिकर्ता",
        "यूपीआई ग्राहक प्राप्ति",
        "नकद जमा",
        "चेक 000123",
        "बिजली बिल",
        "आरटीजीएस भुगतान",
        "ब्याज जमा",
    ],
    "gu": [
        "પ્રારંભિક બાકી",
        "એનઇએફટી સપ્લાયર",
        "યુપીઆઈ ગ્રાહક જમા",
        "રોકડ જમા",
        "ચેક 000123",
        "વીજળી બિલ",
        "આરટીજીએસ ચુકવણી",
        "વ્યાજ જમા",
    ],
}


def make_doc(doc_type: str, lang: str, n_rows: int = 8, seed: int = 11) -> SynthDoc:
    t, owner, addr = _NAMES[lang]
    L = _L[lang]
    did = f"{doc_type}_{lang}"
    if doc_type == "pan_card":
        pan = "TESTP4321Q"  # invented, valid shape
        lines = [
            L["pan_title"],
            L["pan_sub"],
            f"{L['name']}: {owner}",
            f"{L['father']}: {owner}",
            f"{L['dob_lbl']}: 01/01/1980",
            f"{L['pan']}: {pan}",
        ]
        fields = {"pan": pan, "name": owner, "dob": "01/01/1980"}
        return SynthDoc(did, doc_type, lang, lines, fields)
    if doc_type == "gst_certificate":
        gstin = "24TESTP4321Q1Z8"
        lines = [
            L["gst_title"],
            L["gst_sub"],
            f"GSTIN: {gstin}",
            f"{L['legal']}: {t}",
            f"{L['trade']}: {t}",
            f"{L['addr']}: {addr}",
            f"{L['reg']}: 01/04/2022",
        ]
        fields = {
            "gstin": gstin,
            "legal_name": t,
            "address": addr,
            "registration_date": "01/04/2022",
        }
        return SynthDoc(did, doc_type, lang, lines, fields)
    if doc_type == "udyam_registration":
        no = "UDYAM-GJ-01-0012345"
        lines = [
            L["udy_title"],
            f"{L['udy_no']}: {no}",
            f"{L['ent']}: {t}",
            f"{L['typ']}: Micro",
            f"{L['org']}: Proprietary",
            f"{L['addr']}: {addr}",
        ]
        fields = {"udyam_no": no, "enterprise": t, "address": addr}
        return SynthDoc(did, doc_type, lang, lines, fields)
    if doc_type == "bank_statement":
        rng = random.Random(seed)
        bal = 400000.0
        rows = [L["hdr"]]
        for i in range(n_rows):
            narr = _NARR[lang][i % len(_NARR[lang])]
            dr = cr = ""
            if i == 0:
                narr = _NARR[lang][0]
            elif rng.random() < 0.5:
                amt = rng.randrange(1500, 40000) + rng.choice([0, 0.5, 0.25])
                dr, bal = f"{amt:,.2f}", bal - amt
            else:
                amt = rng.randrange(2000, 60000) + rng.choice([0, 0.5, 0.75])
                cr, bal = f"{amt:,.2f}", bal + amt
            rows.append([f"{1 + i * 3:02d}/04/2024", narr, dr, cr, f"{bal:,.2f}"])
        acct = "123456789012"
        lines = [
            f"{t}  {L['bank_title']}",
            f"{L['acct']}: {acct}",
            f"{L['period']}: 01/04/2024 - 30/04/2024",
        ]
        fields = {"account": acct, "closing_balance": rows[-1][4], "opening_balance": rows[1][4]}
        return SynthDoc(did, doc_type, lang, lines, fields, table=rows)
    raise ValueError(doc_type)


def multipage_bank(lang: str = "en", pages: int = 3) -> SynthDoc:
    docs = [make_doc("bank_statement", lang, n_rows=7, seed=20 + i) for i in range(pages)]
    d = docs[0]
    d.doc_id = f"bank_statement_{lang}_multipage"
    d.pages = [dd.lines + ["  ".join(r) for r in dd.table] for dd in docs]
    d.table = [d.table[0]] + [r for dd in docs for r in dd.table[1:]]
    d.fields = {"account": d.fields["account"], "closing_balance": docs[-1].table[-1][4]}
    return d


# -------------------------------------------------------------------------- rendering
def _browser() -> str | None:
    env = os.environ.get("FINAI_BROWSER")
    return next(
        (p for p in ([env] if env else []) + list(BROWSERS) if p and Path(p).exists()), None
    ) or shutil.which("msedge")


def _html(doc: SynthDoc, page_no: int | None = None) -> str:
    lines = doc.pages[page_no] if (page_no is not None and doc.pages) else doc.lines
    body = []
    table_rows = None
    if doc.table is not None and not doc.pages:
        table_rows = doc.table
    for ln in lines:
        body.append(f"<div class='l'>{_esc(ln)}</div>")
    html_rows = ""
    if table_rows:
        html_rows = (
            "<table>"
            + "".join(
                "<tr>"
                + "".join(
                    f"<{'th' if i == 0 else 'td'}>{_esc(c)}</{'th' if i == 0 else 'td'}>" for c in r
                )
                + "</tr>"
                for i, r in enumerate(table_rows)
            )
            + "</table>"
        )
    return (
        "<!doctype html><meta charset='utf-8'><style>"
        "body{margin:60px;font-family:'Nirmala UI','Segoe UI',Arial,sans-serif;font-size:30px;color:#111;background:#fff}"
        ".l{margin:14px 0}table{border-collapse:collapse;margin-top:30px;width:100%;font-size:26px}"
        "th,td{border:2px solid #222;padding:8px 12px;text-align:left}th{background:#eee}"
        f"</style>{''.join(body)}{html_rows}"
    )


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _out_path(args: list[str]) -> Path | None:
    for a in args:
        for k in ("--screenshot=", "--print-to-pdf="):
            if a.startswith(k):
                return Path(a[len(k) :])
    return None


def _run_browser(args: list[str], timeout: int = 90) -> None:
    b = _browser()
    if not b:
        raise RuntimeError("no browser")
    prof = str(Path(tempfile.gettempdir()) / "kycbot-synth-browser-profile")  # reused; Edge lingers
    if True:
        subprocess.run(  # noqa: S603 - fixed argv built here
            [
                b,
                "--headless",
                "--disable-gpu",
                "--hide-scrollbars",
                "--no-first-run",
                f"--user-data-dir={prof}",
                *args,
            ],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        out = _out_path(args)  # headless Edge can return before the file is flushed
        for _ in range(100):
            if out is None or (out.exists() and out.stat().st_size > 0):
                break
            time.sleep(0.2)
        time.sleep(0.1)


def render_png(doc: SynthDoc, page_no: int | None = None):
    """PIL image of one page. Browser when available (always for Indic), else PIL for English."""
    from PIL import Image

    if _browser():
        with tempfile.TemporaryDirectory(prefix="kycbot-synth-", ignore_cleanup_errors=True) as d:
            h = Path(d) / "p.html"
            h.write_text(_html(doc, page_no), "utf-8")
            out = Path(d) / "p.png"
            _run_browser(
                [
                    f"--window-size={WIDTH},{HEIGHT}",
                    "--force-device-scale-factor=1",
                    f"--screenshot={out}",
                    h.as_uri(),
                ]
            )
            if out.exists():
                return Image.open(out).convert("RGB").copy()
    if doc.lang != "en":
        raise RuntimeError("Indic rendering needs Edge/Chrome (set FINAI_BROWSER)")
    return _render_pil(doc, page_no)


def _render_pil(doc: SynthDoc, page_no: int | None):
    from PIL import Image, ImageDraw

    from finai.agent1.synth_scans import _font

    img = Image.new("RGB", (WIDTH, HEIGHT), "white")
    d = ImageDraw.Draw(img)
    f = _font(30)
    y = 60
    lines = doc.pages[page_no] if (page_no is not None and doc.pages) else doc.lines
    for ln in lines:
        d.text((60, y), ln, fill=(17, 17, 17), font=f)
        y += 56
    if doc.table and not doc.pages:
        y += 30
        for r in doc.table:
            x = 60
            for c, wd in zip(r, (200, 420, 170, 170, 200), strict=False):
                d.rectangle((x, y, x + wd, y + 50), outline=(34, 34, 34), width=2)
                d.text((x + 10, y + 10), c, fill=(17, 17, 17), font=_font(24))
                x += wd
            y += 50
    return img


def digital_pdf(doc: SynthDoc) -> bytes:
    """A real text-layer PDF (browser print), all pages. English falls back to a minimal PDF."""
    if _browser():
        with tempfile.TemporaryDirectory(prefix="kycbot-synth-", ignore_cleanup_errors=True) as d:
            from pypdf import PdfReader, PdfWriter

            parts = []
            for i in range(max(len(doc.pages), 1)):
                h = Path(d) / f"p{i}.html"
                h.write_text(_html(doc, i if doc.pages else None), "utf-8")
                out = Path(d) / f"p{i}.pdf"
                _run_browser(["--no-pdf-header-footer", f"--print-to-pdf={out}", h.as_uri()])
                if not out.exists():
                    raise RuntimeError("browser pdf failed")
                parts.append(out)
            w = PdfWriter()
            for p in parts:
                for pg in PdfReader(str(p)).pages[:1]:
                    w.add_page(pg)
            b = io.BytesIO()
            w.write(b)
            return b.getvalue()
    if doc.lang != "en":
        raise RuntimeError("Indic digital PDFs need Edge/Chrome")
    from tests.ai import synth  # type: ignore[import-not-found]

    pages = doc.pages or [doc.lines + (["  ".join(r) for r in doc.table] if doc.table else [])]
    return synth.digital_pdf(pages)


# -------------------------------------------------------------------------- degradations
def to_png(img) -> bytes:
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()


def to_jpeg(img, quality: int = 85) -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=quality)
    return b.getvalue()


def scanned_pdf(imgs, dpi: int = 150, jpeg: bool = False, quality: int = 90) -> bytes:
    """Image-only PDF (no text layer): page size = pixels / dpi, as a flatbed scanner writes it.

    Lossless by default (Flate-compressed RGB, written by hand: Pillow always JPEG-encodes RGB in
    PDF, at quality 75 unless told otherwise). `jpeg=True` embeds a DCT stream at `quality`.
    """
    import zlib

    imgs = [i.convert("RGB") for i in imgs]
    if jpeg:
        b = io.BytesIO()
        imgs[0].save(
            b, "PDF", save_all=True, append_images=imgs[1:], resolution=dpi, quality=quality
        )
        return b.getvalue()
    objs: list[bytes] = []
    kids = []
    for i, im in enumerate(imgs):
        w, h = im.size
        pw, ph = w * 72 / dpi, h * 72 / dpi
        data = zlib.compress(im.tobytes(), 6)
        page_id, content_id, image_id = 3 + 3 * i, 4 + 3 * i, 5 + 3 * i
        kids.append(f"{page_id} 0 R")
        content = f"q {pw:.2f} 0 0 {ph:.2f} 0 0 cm /Im0 Do Q".encode()
        objs += [
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw:.2f} {ph:.2f}] /Contents {content_id} 0 R "
            f"/Resources << /XObject << /Im0 {image_id} 0 R >> >> >>".encode(),
            f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream",
            f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace /DeviceRGB "
            f"/BitsPerComponent 8 /Filter /FlateDecode /Length {len(data)} >>\nstream\n".encode()
            + data
            + b"\nendstream",
        ]
    allobjs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(imgs)} >>".encode(),
        *objs,
    ]
    out = bytearray(b"%PDF-1.4\n")
    offs = []
    for n, body in enumerate(allobjs, 1):
        offs.append(len(out))
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(allobjs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(allobjs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF".encode()
    return bytes(out)


def rotated(img, degrees: float):
    return img.rotate(degrees, expand=True, fillcolor=(255, 255, 255))


def phone_photo(img, seed: int = 5, quality: int = 45, scale: float = 0.55):
    """Phone-photo look: lower resolution, perspective-ish shear, uneven light, blur, noise, JPEG."""
    import numpy as np
    from PIL import Image, ImageFilter

    rng = random.Random(seed)
    w, h = img.size
    im = img.resize((int(w * scale), int(h * scale)), Image.BICUBIC)
    w, h = im.size
    # mild perspective: map a slightly skewed quad back to the rectangle
    dx, dy = int(w * 0.025), int(h * 0.02)
    quad = (dx, dy, -dx // 2, h - dy, w + dx // 2, h, w - dx, 0)
    im = im.transform((w, h), Image.QUAD, quad, Image.BICUBIC, fillcolor=(235, 235, 235))
    im = im.rotate(
        rng.uniform(-2.5, 2.5), expand=True, fillcolor=(225, 225, 225), resample=Image.BICUBIC
    )
    arr = np.asarray(im).astype("float32")
    yy = np.linspace(0.78, 1.05, arr.shape[0])[:, None, None]  # uneven lighting
    arr = arr * yy
    nrng = np.random.default_rng(seed)
    arr = arr + nrng.normal(0, 7, arr.shape)
    im = Image.fromarray(np.clip(arr, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(1.1))
    return Image.open(io.BytesIO(to_jpeg(im, quality))).convert("RGB")


def blurry_unreadable(img):
    from PIL import ImageFilter

    small = img.resize((img.width // 6, img.height // 6))
    return small.filter(ImageFilter.GaussianBlur(2.5))


def blank_page():
    from PIL import Image

    return Image.new("RGB", (WIDTH, HEIGHT), "white")
