"""Synthetic test documents. Every page is stamped as test data; nothing here is a real person."""

import io
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

TEST_MARK = "SYNTHETIC TEST DATA"
_FONT_DIRS = [
    r"C:\Windows\Fonts",
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/truetype/noto",
]


def font(size=34, names=("arial.ttf", "DejaVuSans.ttf")):
    for d in _FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def indic_font(script: str, size=36):
    names = {
        "hi": ("Nirmala.ttc", "NirmalaUI.ttf", "mangal.ttf", "NotoSansDevanagari-Regular.ttf"),
        "gu": ("Nirmala.ttc", "shruti.ttf", "NotoSansGujarati-Regular.ttf"),
    }[script]
    for d in _FONT_DIRS:
        for n in names:
            p = os.path.join(d, n)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
    return None


def page_image(lines, *, size=(1240, 900), fnt=None, rotate=0, blur=0.0, mark=True):
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    f = fnt or font()
    y = 50
    for ln in ([TEST_MARK] if mark else []) + list(lines):
        d.text((60, y), ln, font=f, fill="black")
        y += 70
    if rotate:
        im = im.rotate(rotate, expand=True, fillcolor="white")
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    return im


def png(im) -> bytes:
    b = io.BytesIO()
    im.save(b, "PNG")
    return b.getvalue()


def jpeg(im) -> bytes:
    b = io.BytesIO()
    im.convert("RGB").save(b, "JPEG", quality=85)
    return b.getvalue()


def scanned_pdf(pages) -> bytes:
    ims = [page_image(p) for p in pages]
    b = io.BytesIO()
    ims[0].save(b, "PDF", save_all=True, append_images=ims[1:], resolution=150)
    return b.getvalue()


def _esc(t):
    return t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def digital_pdf(pages) -> bytes:
    """Minimal text-layer PDF (Helvetica), one content stream per page."""
    objs, kids = [], []
    n_pages = len(pages)
    for i, lines in enumerate(pages):
        body = (
            "BT /F1 12 Tf 14 TL 50 780 Td\n"
            + "\n".join(f"({_esc(t)}) Tj T*" for t in [TEST_MARK, *lines])
            + "\nET"
        )
        pg, st = 3 + 2 * i, 4 + 2 * i
        kids.append(f"{pg} 0 R")
        objs.append(
            (
                pg,
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents {st} 0 R /Resources << /Font << /F1 {3 + 2 * n_pages} 0 R >> >> >>",
            )
        )
        objs.append((st, f"<< /Length {len(body)} >>\nstream\n{body}\nendstream"))
    objs.append((3 + 2 * n_pages, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"))
    out = bytearray(b"%PDF-1.4\n")
    offs = {}
    allobjs = [
        (1, "<< /Type /Catalog /Pages 2 0 R >>"),
        (2, f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {n_pages} >>"),
        *sorted(objs),
    ]
    for num, body in allobjs:
        offs[num] = len(out)
        out += f"{num} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(allobjs) + 1}\n0000000000 65535 f \n".encode()
    for num in range(1, len(allobjs) + 1):
        out += f"{offs[num]:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(allobjs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def mixed_pdf(digital_lines, scanned_lines) -> bytes:
    from pypdf import PdfReader, PdfWriter

    w = PdfWriter()
    for blob in (digital_pdf([digital_lines]), scanned_pdf([scanned_lines])):
        for p in PdfReader(io.BytesIO(blob)).pages:
            w.add_page(p)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


# a GSTIN with a valid mod-36 check character, built from a made-up PAN
def valid_gstin(pan="ABCDE1234F", state="24"):
    from finai.agent2.identifiers import gstin_check_char

    first14 = f"{state}{pan}1Z"
    return first14 + gstin_check_char(first14)


GST_LINES = [
    "Certificate of Registration  Goods and Services Tax",
    f"GSTIN: {valid_gstin()}",
    "Legal Name: Test Traders",
    "Constitution of Business: Proprietorship",
    "Registered Address: 12 Test Lane Ahmedabad Gujarat",
    "Date of Registration: 01/04/2022",
]
PAN_LINES = [
    "Income Tax Department  Permanent Account Number Card",
    "PAN: ABCDE1234F",
    "Name: Test Traders",
]
