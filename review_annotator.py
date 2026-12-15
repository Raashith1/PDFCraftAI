"""
review_annotator.py  -  VERIFY + DRAW LAYER

  Uses LLM?  NO
  Uses RAG?  NO   (plain Python + PyMuPDF)

Two jobs:
  1. VERIFY: LLMs sometimes invent or slightly change quotes. We check that each
     quote really exists on the PDF page. If it does not, it is NOT drawn.
  2. DRAW: add a real highlight annotation with a comment (visible in the
     Acrobat comment panel), coloured by severity.
"""
import fitz  # PyMuPDF

SEVERITY_COLORS = {
    "high": (1, 0, 0),          # red
    "medium": (1, 0.6, 0),      # orange
    "low": (1, 1, 0),           # yellow
    "benefit": (0.2, 0.8, 0.2), # green
}


def _find_quads(page, quote):
    """[PLAIN PYTHON] Search a page for the quote. Falls back to its first 10 words."""
    text = " ".join(quote.split())
    quads = page.search_for(text, quads=True)
    if quads:
        return quads
    words = text.split()
    if len(words) > 10:                         # quote may be cut or slightly different
        return page.search_for(" ".join(words[:10]), quads=True)
    return []


def _locate(doc, page_no, quote):
    """[PLAIN PYTHON] Try the page the LLM named first, then every other page."""
    order = []
    if 1 <= page_no <= len(doc):
        order.append(page_no - 1)
    order += [i for i in range(len(doc)) if i not in order]
    for i in order:
        quads = _find_quads(doc[i], quote)
        if quads:
            return i + 1, quads
    return None, []


def verify_findings(pdf_bytes, findings):
    """
    [PLAIN PYTHON] Mark each finding verified or not. If the quote is on a
    different page than the LLM said, the page number is corrected.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    checked = []
    for f in findings:
        page_no, quads = _locate(doc, f["page"], f["quote"])
        item = dict(f)
        item["verified"] = bool(quads)
        if page_no:
            item["page"] = page_no
        checked.append(item)
    return checked


def draw_review(pdf_bytes, findings):
    """[PLAIN PYTHON] Draw a coloured highlight + comment for every VERIFIED finding."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    for f in findings:
        if not f.get("verified"):
            continue
        _, quads = _locate(doc, f["page"], f["quote"])
        if not quads:
            continue
        page = doc[f["page"] - 1]
        annot = page.add_highlight_annot(quads=quads)
        annot.set_colors(stroke=SEVERITY_COLORS.get(f["severity"], (1, 1, 0)))
        annot.set_info(
            title="PDFCraft AI",
            subject=f["category"],
            content=f"[{f['severity'].upper()}] {f['category']}: {f['comment']}",
        )
        annot.update()
    return doc.tobytes()
