"""
scanpdf.py - ScanIt pages to one PDF (version 1.6).

The phone does the image work (finding the page, straightening it, black-and-white, compression) with OpenCV.js
in the browser. It sends the finished JPEG pages here only when the person wants one PDF file. This module:

    * checks every page really is a JPEG or PNG picture (Pillow opens it; other files are refused)
    * puts each page on an A4 sheet (or a sheet as big as the picture), keeping its shape
    * can write a light diagonal watermark ("COPY", "Only for the bank" ...)
    * can lock the file with a password (AES, 128-bit, the PDF standard that every reader opens)

Nothing is kept on the server: the PDF is made in memory and sent back at once.
"""

import io

from PIL import Image, UnidentifiedImageError
from reportlab.lib.pagesizes import A4
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

MAX_PAGES = 20
MAX_PIXELS = 30_000_000


class ScanError(ValueError):
    pass


def check_image(data):
    if not data:
        raise ScanError("A page is empty.")
    try:
        img = Image.open(io.BytesIO(data))
        img.verify()                                   # broken or fake pictures fail here
        img = Image.open(io.BytesIO(data))
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ScanError("Only JPEG and PNG pictures can be pages.")
    if img.format not in ("JPEG", "PNG"):
        raise ScanError("Only JPEG and PNG pictures can be pages.")
    if img.width * img.height > MAX_PIXELS:
        raise ScanError("A page is too big (more than 30 million pixels).")
    return img


def build_pdf(pages, title="Scan", size="a4", watermark="", password=""):
    """pages: list of bytes (JPEG or PNG). Returns the PDF bytes."""
    if not pages:
        raise ScanError("Add at least one page.")
    if len(pages) > MAX_PAGES:
        raise ScanError(f"At most {MAX_PAGES} pages.")
    watermark = (watermark or "").strip()[:40]
    password = password or ""
    if password and not 4 <= len(password) <= 64:
        raise ScanError("The password must have 4 to 64 characters.")
    images = [check_image(p) for p in pages]
    import pdfreport
    pdfreport._register()                              # DejaVu: watermarks in Russian and French too
    buf = io.BytesIO()
    enc = StandardEncryption(password, canPrint=1, canModify=0, canCopy=1, strength=128) if password else None
    pdf = canvas.Canvas(buf, pagesize=A4, encrypt=enc)
    pdf.setTitle((title or "Scan")[:80])
    pdf.setCreator("CalcWise ScanIt 1.6")
    for img, raw in zip(images, pages):
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        if size == "fit":
            pw, ph = img.width * 72 / 150, img.height * 72 / 150        # the picture at 150 dpi
            pdf.setPageSize((pw, ph))
            x, y, w, h = 0, 0, pw, ph
        else:
            portrait = img.height >= img.width
            pw, ph = A4 if portrait else (A4[1], A4[0])
            pdf.setPageSize((pw, ph))
            margin = 18
            scale = min((pw - 2 * margin) / img.width, (ph - 2 * margin) / img.height)
            w, h = img.width * scale, img.height * scale
            x, y = (pw - w) / 2, (ph - h) / 2
        out = io.BytesIO()
        img.save(out, "JPEG", quality=85, optimize=False)
        out.seek(0)
        pdf.drawImage(ImageReader(out), x, y, w, h)
        if watermark:
            pdf.saveState()
            pdf.setFillColorRGB(0.85, 0.1, 0.1, alpha=0.18)
            pdf.setFont("DejaVu-Bold", max(24, min(pw, ph) / max(len(watermark), 6) * 1.4))
            pdf.translate(pw / 2, ph / 2)
            pdf.rotate(35)
            pdf.drawCentredString(0, 0, watermark)
            pdf.restoreState()
        pdf.showPage()
    pdf.save()
    return buf.getvalue()
