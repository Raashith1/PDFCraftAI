"""
pdf_sign_field.py  -  put SIGNATURE FIELDS inside a PDF (PyMuPDF) on the pages you choose, and e-mail it.

Each field has two parts:
  * a VISIBLE blue box with "Sign here" (so every viewer shows where to sign)
  * a real, empty PDF signature field on top of it (Adobe Acrobat / Reader can sign it)
Plain Python + PyMuPDF + smtplib. No LLM, no RAG.
"""
import os
import smtplib
from email.message import EmailMessage

import fitz  # PyMuPDF

POSITIONS = {
    "Bottom right": "bottom-right", "Bottom left": "bottom-left", "Bottom center": "bottom-center",
    "Top right": "top-right", "Top left": "top-left", "Center": "center",
}
BOX_W, BOX_H, MARGIN = 200, 60, 40


def parse_pages(text, total):
    """[PLAIN PYTHON] '3' / '1,3' / '2-4' / 'all' / 'last' (or empty = last) -> sorted unique page numbers."""
    t = (text or "").strip().lower().replace(" ", "")
    if t in ("", "last"):
        return [total]
    if t == "all":
        return list(range(1, total + 1))
    pages = []
    try:
        for part in t.split(","):
            if "-" in part:
                a, b = part.split("-", 1)
                pages += list(range(int(a), int(b) + 1))
            else:
                pages.append(int(part))
    except ValueError:
        raise ValueError("Write pages as numbers like 3, or 1,3, or 2-4, or 'all'.")
    for p in pages:
        if not 1 <= p <= total:
            raise ValueError(f"Page {p} does not exist. This document has {total} page(s).")
    return sorted(set(pages))


def _box(page, position):
    w, h = page.rect.width, page.rect.height
    x0 = {"left": MARGIN, "center": (w - BOX_W) / 2, "right": w - MARGIN - BOX_W}[
        "left" if "left" in position else "right" if "right" in position else "center"]
    y0 = {"top": MARGIN + 20, "center": (h - BOX_H) / 2, "bottom": h - MARGIN - BOX_H}[
        "top" if position.startswith("top") else "center" if position == "center" else "bottom"]
    return fitz.Rect(x0, y0, x0 + BOX_W, y0 + BOX_H)


def add_signature_fields(pdf_bytes, pages, label="Signature", position="bottom-right"):
    """[PYMUPDF] Add a visible box + a real signature field on every page number in `pages` (1-based)."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    for n in pages:
        if not 1 <= n <= len(doc):
            raise ValueError(f"Page {n} does not exist. This document has {len(doc)} page(s).")
        page = doc[n - 1]
        box = _box(page, position)
        page.draw_rect(box, color=(0.1, 0.3, 0.8), fill=(0.93, 0.96, 1), width=1)
        page.insert_text((box.x0, box.y0 - 6), f"{label}:", fontsize=9, color=(0.2, 0.2, 0.2))
        page.insert_text((box.x0 + 6, box.y0 + 14), "Sign here", fontsize=8, color=(0.4, 0.4, 0.6))
        widget = fitz.Widget()
        widget.field_type = fitz.PDF_WIDGET_TYPE_SIGNATURE
        widget.field_name = f"Signature_page{n}"
        widget.rect = box
        page.add_widget(widget)
    return doc.tobytes()


def list_signature_fields(pdf_bytes):
    """[PYMUPDF] (page, field name, signed?) for every signature field in the PDF."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    return [(p.number + 1, w.field_name, bool(w.is_signed))
            for p in doc for w in (p.widgets() or []) if w.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE]


def send_pdf_to_many(pdf_bytes, filename, emails, subject="Please sign this document",
                     body="Hello,\n\nPlease sign the attached PDF in the marked box and reply with the signed file."):
    """[SMTP] One separate email per recipient. Returns [(email, error or None)]."""
    user, password = os.getenv("SMTP_USER"), os.getenv("SMTP_APP_PASSWORD")
    if not user or not password:
        raise RuntimeError("Set SMTP_USER and SMTP_APP_PASSWORD in .env (a Gmail App Password), then restart.")
    results = []
    with smtplib.SMTP_SSL(os.getenv("SMTP_HOST", "smtp.gmail.com"), int(os.getenv("SMTP_PORT", "465"))) as s:
        s.login(user, password)
        for to in emails:
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = user, to, subject
            msg.set_content(body)
            msg.add_attachment(pdf_bytes, maintype="application", subtype="pdf", filename=filename)
            try:
                s.send_message(msg)
                results.append((to, None))
            except Exception as e:
                results.append((to, str(e)))
    return results