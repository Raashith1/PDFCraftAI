"""
study_annotator.py  -  DRAW LAYER for Study Material

  Uses LLM?  NO
  Uses RAG?  NO   (plain Python + PyMuPDF)

Verification (does the quote really exist on that page?) is re-used from
review_annotator.py. This file draws, and every TOPIC has its own spec:
    {"style": ..., "color": ..., "shape": ...}

Styles:
  text markup : highlight, underline, squiggly, strikeout
  shapes      : rectangle (box around the passage), circle (ellipse around it)
  line        : a straight LINE annotation in the left margin beside the passage
  arrow       : a LINE annotation with an arrow head pointing at the passage
  ink         : hand-drawn (shape: underline, circle, arrow, check, cross, scribble)
  note        : a sticky note at the start of the passage
"""
import fitz  # PyMuPDF

from annotator import _ink_strokes
from review_annotator import _locate

# Soft colours for highlights (text stays readable).
COLOR_RGB = {
    "yellow": (1, 1, 0.4), "green": (0.55, 0.9, 0.55), "blue": (0.55, 0.8, 1),
    "pink": (1, 0.65, 0.8), "orange": (1, 0.75, 0.4), "purple": (0.8, 0.65, 1),
    "cyan": (0.5, 0.95, 0.95), "red": (1, 0.5, 0.5),
}
# Stronger colours for lines, boxes and ink (soft colours are too faint as a thin line).
STRONG_RGB = {
    "yellow": (0.95, 0.75, 0), "green": (0.1, 0.65, 0.2), "blue": (0.1, 0.4, 0.9),
    "pink": (0.9, 0.2, 0.5), "orange": (1, 0.5, 0), "purple": (0.5, 0.2, 0.8),
    "cyan": (0, 0.7, 0.8), "red": (0.9, 0.1, 0.1),
}
PALETTE = ["yellow", "green", "blue", "pink", "orange", "purple"]


def build_specs(plan, style_override=None, shape_override=None):
    """
    [PLAIN PYTHON] topic -> {"style", "shape", "color"}.
    The dropdown (override) wins over the LLM's reading of the request.
    Topics without a named colour get a different palette colour each.
    """
    specs = {}
    for i, topic in enumerate(plan["topics"]):
        spec = dict(plan["specs"][topic])
        if style_override:
            spec["style"] = style_override
        if spec["style"] == "ink":
            spec["shape"] = shape_override or spec.get("shape") or "underline"
        else:
            spec["shape"] = None
        spec["color"] = spec.get("color") or PALETTE[i % len(PALETTE)]
        specs[topic] = spec
    return specs


def _union(rects):
    box = fitz.Rect(rects[0])
    for r in rects[1:]:
        box.include_rect(r)
    return box


def _create(page, style, spec, rects, content):
    """[PLAIN PYTHON] Create ONE annotation for one passage and return it."""
    strong = STRONG_RGB[spec["color"]]
    box = _union(rects)
    first = rects[0]

    if style in ("highlight", "underline", "squiggly", "strikeout"):
        raise ValueError("text markup is handled by the caller")

    if style == "rectangle":
        annot = page.add_rect_annot(fitz.Rect(box.x0 - 2, box.y0 - 2, box.x1 + 2, box.y1 + 2))
        annot.set_colors(stroke=strong)
        annot.set_border(width=1.5)

    elif style == "circle":
        cx, cy = (box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2
        hw, hh = box.width / 2 * 1.4 + 4, box.height / 2 * 1.4 + 4     # 1.4 so corners fit inside
        oval = fitz.Rect(cx - hw, cy - hh, cx + hw, cy + hh) & page.rect
        annot = page.add_circle_annot(oval)
        annot.set_colors(stroke=strong)
        annot.set_border(width=1.5)

    elif style == "line":
        x = max(8, box.x0 - 8)
        annot = page.add_line_annot(fitz.Point(x, box.y0), fitz.Point(x, box.y1))
        annot.set_colors(stroke=strong)
        annot.set_border(width=2)

    elif style == "arrow":
        tip = fitz.Point(max(10, first.x0 - 3), (first.y0 + first.y1) / 2)
        tail = fitz.Point(max(4, tip.x - 45), max(4, tip.y - 28))
        annot = page.add_line_annot(tail, tip)
        annot.set_colors(stroke=strong)
        annot.set_border(width=2)
        annot.set_line_ends(fitz.PDF_ANNOT_LE_NONE, fitz.PDF_ANNOT_LE_OPEN_ARROW)

    elif style == "ink":
        shape = spec.get("shape") or "underline"
        if shape == "underline":                         # one wavy stroke under every line
            strokes = [s for r in rects for s in _ink_strokes("underline", r)]
        elif shape == "check":                           # tick in the left margin
            x = max(5, box.x0 - 26)
            strokes = _ink_strokes("check", fitz.Rect(x, box.y0, x + 20, box.y0 + 20))
        elif shape == "arrow":
            strokes = _ink_strokes("arrow", first)
        else:                                            # circle, cross, scribble
            strokes = _ink_strokes(shape, box)
        annot = page.add_ink_annot(strokes)
        annot.set_colors(stroke=strong)
        annot.set_border(width=2)

    elif style == "note":
        annot = page.add_text_annot(fitz.Point(max(5, box.x0 - 22), box.y0), content, icon="Note")
        annot.set_colors(stroke=strong)

    else:
        raise ValueError(f"unknown style {style}")
    return annot


def draw_study(pdf_bytes, findings, topic_specs, add_comments=True):
    """[PLAIN PYTHON] Draw one annotation per VERIFIED finding, in its topic's style."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    for f in findings:
        if not f.get("verified"):
            continue
        _, quads = _locate(doc, f["page"], f["quote"])
        if not quads:
            continue
        page = doc[f["page"] - 1]
        spec = topic_specs[f["category"]]
        style = spec["style"]
        content = f"[{f['category']}] {f['comment']}" if add_comments and f["comment"] else f["category"]

        if style in ("highlight", "underline", "squiggly", "strikeout"):
            add = {"highlight": page.add_highlight_annot, "underline": page.add_underline_annot,
                   "squiggly": page.add_squiggly_annot, "strikeout": page.add_strikeout_annot}[style]
            annot = add(quads=quads)
            palette = COLOR_RGB if style == "highlight" else STRONG_RGB
            annot.set_colors(stroke=palette[spec["color"]])
        else:
            annot = _create(page, style, spec, [q.rect for q in quads], content)

        annot.set_info(title="PDFCraft AI", subject=f["category"], content=content)
        annot.update()
    return doc.tobytes()