import json
import math
import os
import random
import re

import fitz  # PyMuPDF
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

COLORS = {
    "yellow": (1, 1, 0), "green": (0.2, 0.8, 0.2), "blue": (0.2, 0.4, 1),
    "red": (1, 0, 0), "orange": (1, 0.6, 0), "pink": (1, 0.4, 0.7),
    "purple": (0.6, 0.2, 0.8), "black": (0, 0, 0), "gray": (0.5, 0.5, 0.5),
    "cyan": (0, 0.8, 0.9),
}

DEFAULT_COLOR = {
    "highlight": "yellow", "underline": "blue", "strikeout": "red",
    "squiggly": "red", "rectangle": "red", "circle": "red", "ink": "red",
    "stamp": "red", "note": "yellow", "freetext": "red", "line": "red",
}

# Built-in PDF rubber stamps
STAMPS = {
    "approved": fitz.STAMP_Approved, "asis": fitz.STAMP_AsIs,
    "confidential": fitz.STAMP_Confidential, "departmental": fitz.STAMP_Departmental,
    "draft": fitz.STAMP_Draft, "experimental": fitz.STAMP_Experimental,
    "expired": fitz.STAMP_Expired, "final": fitz.STAMP_Final,
    "forcomment": fitz.STAMP_ForComment, "forpublicrelease": fitz.STAMP_ForPublicRelease,
    "notapproved": fitz.STAMP_NotApproved,
    "notforpublicrelease": fitz.STAMP_NotForPublicRelease,
    "sold": fitz.STAMP_Sold, "topsecret": fitz.STAMP_TopSecret,
}

DEFAULT_SIZE = {          # (width, height) in points when a position is used
    "rectangle": (160, 60), "circle": (120, 80), "ink": (150, 50),
    "stamp": (170, 60), "freetext": (200, 50), "line": (200, 40),
}


# --------------------------------------------------------------------------
# 1) LLM: instruction -> list of annotation operations
# --------------------------------------------------------------------------
def get_annotations_from_llm(pages, instruction, max_chars=2500):
    llm = ChatGroq(
        model="openai/gpt-oss-120b",
        api_key=os.getenv("GROQ_API_KEY"),
        temperature=0,
    )
    prompt = ChatPromptTemplate.from_template(
        "You add annotations to a PDF. Below is the text of each page "
        "(pages are numbered from 1).\n\n{text}\n\n"
        "Instruction: {instruction}\n\n"
        "Return ONLY a JSON list of annotation operations, no other text. "
        "Allowed operations:\n"
        '{{"action": "highlight|underline|strikeout|squiggly", "page": 1 or "all", '
        '"text": "<exact text from the PDF>", "color": "yellow"}}\n'
        '{{"action": "rectangle|circle", "page": 1, "text": "<exact text>" OR '
        '"position": "top-right", "color": "red", "fill": false}}\n'
        '{{"action": "line", "page": 1, "position": "center", "direction": '
        '"horizontal|vertical|diagonal", "arrow": false, "color": "red"}}\n'
        '{{"action": "ink", "shape": "underline|circle|check|cross|arrow|scribble", '
        '"page": 1, "text": "<exact text>" OR "position": "center", "color": "red"}}\n'
        '{{"action": "stamp", "page": 1, "stamp": "Approved|Draft|Confidential|Final|'
        'NotApproved|TopSecret|ForComment|Sold|Expired|AsIs|Departmental|Experimental|'
        'ForPublicRelease|NotForPublicRelease", "position": "top-right"}}\n'
        '{{"action": "note", "page": 1, "text": "<optional anchor text>" OR '
        '"position": "top-left", "content": "<comment>"}}\n'
        '{{"action": "freetext", "page": 1, "position": "bottom-center", '
        '"content": "<text shown on the page>", "color": "red"}}\n'
        "Rules:\n"
        "- 'text' must be copied exactly from the PDF; keep it short (a word or a phrase).\n"
        "- 'position' is one of: top-left, top-center, top-right, middle-left, center, "
        "middle-right, bottom-left, bottom-center, bottom-right.\n"
        "- Colors: yellow, green, blue, red, orange, pink, purple, black, gray, cyan.\n"
        "- If no page is mentioned and the action uses 'text', use \"all\"; if it uses "
        "'position', use page 1.\n"
        "- 'line annotation', 'draw a line' or 'arrow' means the line action (a "
        "standalone straight line, not under any text). Use 'underline' ONLY when the "
        "instruction asks to underline specific text.line annotation is not comes under ink annotation\n"
        "- A 'line' action never has 'text' and has an arrow head only if the instruction "
        "says arrow.\n"
        "- 'rubber stamp' means the stamp action. 'sticky note' or 'comment' means note.\n"
        "- Use only what the instruction asks for. If it is unclear, return []."
    )
    text = "\n\n".join(f"--- PAGE {i + 1} ---\n{t[:max_chars]}" for i, t in enumerate(pages))
    raw = (prompt | llm).invoke({"text": text, "instruction": instruction}).content

    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return []
    try:
        ops = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    ops = [o for o in ops if isinstance(o, dict) and "action" in o]
    return _normalize_ops(ops, instruction)


def _normalize_ops(ops, instruction):
    """Fix common LLM mix-ups so 'line annotation' always becomes a plain line."""
    ins = instruction.lower()
    wants_line = bool(re.search(r"\blines?\b", ins))
    wants_arrow = "arrow" in ins
    points_at = bool(re.search(r"point(ing)?\s+(to|at)", ins))
    direction = next((d for d in ("diagonal", "vertical", "horizontal") if d in ins), None)

    fixed = []
    for op in ops:
        action = str(op.get("action", "")).lower()
        no_anchor = not op.get("text")
        # LLM used ink / underline for a plain "line" request -> convert to line
        if wants_line and no_anchor and action in ("ink", "underline"):
            op = {"action": "line", "page": op.get("page") or 1,
                  "position": op.get("position") or "center",
                  "color": op.get("color")}
            action = "line"
        if action == "line":
            op = dict(op)
            if not points_at:
                op.pop("text", None)              # plain line is never tied to text
            op["arrow"] = wants_arrow             # arrow head only if asked
            op["direction"] = direction or op.get("direction") or "horizontal"
            op.setdefault("page", 1)
        fixed.append(op)
    return fixed


# --------------------------------------------------------------------------
# 2) Helpers: where to draw
# --------------------------------------------------------------------------
def _pages_for(doc, op):
    p = op.get("page")
    has_text = bool(op.get("text"))
    if p in (None, "all"):
        return list(range(len(doc))) if (has_text or p == "all") else [0]
    if isinstance(p, int) and 1 <= p <= len(doc):
        return [p - 1]
    return []


def _region(page, position, size):
    w, h = page.rect.width, page.rect.height
    sw, sh = size
    cols = {"left": 0.06 * w, "center": (w - sw) / 2, "right": w - sw - 0.06 * w}
    rows = {"top": 0.06 * h, "middle": (h - sh) / 2, "center": (h - sh) / 2,
            "bottom": h - sh - 0.06 * h}
    row, col = "middle", "center"
    for part in str(position or "center").lower().replace("_", "-").replace(" ", "-").split("-"):
        if part in rows:
            row = part
        if part in cols:
            col = part
    x, y = cols[col], rows[row]
    return fitz.Rect(x, y, x + sw, y + sh)


def _ink_strokes(shape, r):
    rnd = random.Random(7)
    cx, cy = r.x0 + r.width / 2, r.y0 + r.height / 2

    if shape == "underline":
        n = 28
        return [[(r.x0 + r.width * i / n,
                  r.y1 + 2 + math.sin(i * 1.3) * 1.5 + rnd.uniform(-0.3, 0.3))
                 for i in range(n + 1)]]
    if shape == "circle":
        rx, ry = r.width / 2 * 1.15 + 4, r.height / 2 * 1.3 + 3
        pts = []
        steps = 44
        for k in range(steps + 1):
            t = k / steps * 2 * math.pi * 1.08            # slight overshoot
            grow = 1 + 0.04 * k / steps
            pts.append((cx + rx * grow * math.cos(t), cy + ry * grow * math.sin(t)))
        return [pts]
    if shape == "check":
        return [[(r.x0 + 0.15 * r.width, r.y0 + 0.55 * r.height),
                 (r.x0 + 0.40 * r.width, r.y0 + 0.90 * r.height),
                 (r.x0 + 0.88 * r.width, r.y0 + 0.10 * r.height)]]
    if shape == "cross":
        return [[(r.x0, r.y0), (r.x1, r.y1)], [(r.x1, r.y0), (r.x0, r.y1)]]
    if shape == "arrow":
        tip = (r.x0 - 3, cy)
        tail = (tip[0] - 60, tip[1] - 35)
        ang = math.atan2(tip[1] - tail[1], tip[0] - tail[0])
        head = [(tip[0] - 10 * math.cos(ang + a), tip[1] - 10 * math.sin(ang + a))
                for a in (0.45, -0.45)]
        return [[tail, tip], [head[0], tip, head[1]]]
    # scribble (default): zig-zag over the area
    n = 12
    return [[(r.x0 + r.width * i / n, r.y0 + (r.height if i % 2 else 0) + rnd.uniform(-2, 2))
             for i in range(n + 1)]]


def _line_points(r, op, anchored):
    cx, cy = r.x0 + r.width / 2, r.y0 + r.height / 2
    if anchored:                     # line/arrow pointing at the found text
        return fitz.Point(r.x0 - 60, r.y0 - 35), fitz.Point(r.x0 - 3, cy)
    d = str(op.get("direction", "horizontal")).lower()
    if d == "vertical":
        return fitz.Point(cx, r.y0 - 40), fitz.Point(cx, r.y1)
    if d == "diagonal":
        return fitz.Point(r.x0, r.y1), fitz.Point(r.x1, r.y0)
    return fitz.Point(r.x0, cy), fitz.Point(r.x1, cy)


def _line_strokes(p1, p2, arrow=False, steps=20):
    """Straight line from p1 to p2 as ink strokes, with an optional arrow head."""
    line = [(p1.x + (p2.x - p1.x) * i / steps, p1.y + (p2.y - p1.y) * i / steps)
            for i in range(steps + 1)]
    strokes = [line]
    if arrow:
        ang = math.atan2(p2.y - p1.y, p2.x - p1.x)
        head = [(p2.x - 12 * math.cos(ang + a), p2.y - 12 * math.sin(ang + a))
                for a in (0.45, -0.45)]
        strokes.append([head[0], (p2.x, p2.y), head[1]])
    return strokes


def _find_rects(page, text):
    return [q.rect for q in page.search_for(text, quads=True)]


# --------------------------------------------------------------------------
# 3) Apply the operations
# --------------------------------------------------------------------------
def apply_annotations(pdf_bytes, ops):
    """Returns (new_pdf_bytes, annotation_count, log, pages_touched)"""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    log, total, touched = [], 0, set()

    for op in ops:
        action = str(op.get("action", "")).lower()
        if action not in DEFAULT_COLOR:
            log.append(f"Skipped unknown action: {action}")
            continue

        color = COLORS.get(str(op.get("color", "")).lower(), COLORS[DEFAULT_COLOR[action]])
        text = op.get("text")
        pages = _pages_for(doc, op)
        if not pages:
            log.append(f"Skipped {action}: invalid page {op.get('page')}")
            continue

        made = 0
        for pno in pages:
            page = doc[pno]
            try:
                # ---- text markup: highlight / underline / strikeout / squiggly ----
                if action in ("highlight", "underline", "strikeout", "squiggly"):
                    if not text:
                        continue
                    quads = page.search_for(text, quads=True)
                    if not quads:
                        continue
                    add = {"highlight": page.add_highlight_annot,
                           "underline": page.add_underline_annot,
                           "strikeout": page.add_strikeout_annot,
                           "squiggly": page.add_squiggly_annot}[action]
                    a = add(quads=quads)
                    a.set_colors(stroke=color)
                    a.update()
                    made += 1
                    touched.add(pno + 1)
                    continue

                # ---- note: sticky note ----
                if action == "note":
                    content = op.get("content") or ""
                    if text:
                        rects = _find_rects(page, text)
                        if not rects:
                            continue
                        point = fitz.Point(max(5, rects[0].x0 - 22), rects[0].y0)  # margin, not over text
                    else:
                        r = _region(page, op.get("position", "top-left"), (20, 20))
                        point = fitz.Point(r.x0, r.y0)
                    a = page.add_text_annot(point, content, icon="Note")
                    a.set_colors(stroke=color)
                    a.update()
                    made += 1
                    touched.add(pno + 1)
                    continue

                # ---- everything else needs target rectangle(s) ----
                if text:
                    rects = _find_rects(page, text)
                else:
                    rects = [_region(page, op.get("position"), DEFAULT_SIZE[action])]
                if not rects:
                    continue

                for r in rects:
                    if action in ("rectangle", "circle"):
                        box = fitz.Rect(r.x0 - 2, r.y0 - 2, r.x1 + 2, r.y1 + 2)
                        a = (page.add_rect_annot(box) if action == "rectangle"
                             else page.add_circle_annot(box))
                        if op.get("fill"):
                            a.set_colors(stroke=color, fill=color)
                            a.set_opacity(0.3)
                        else:
                            a.set_colors(stroke=color)
                        a.set_border(width=1.5)
                        a.update()

                    elif action == "line":
                        # Real PDF /Line annotation (same type as Adobe's Line tool).
                        p1, p2 = _line_points(r, op, anchored=bool(text))
                        a = page.add_line_annot(p1, p2)
                        a.set_colors(stroke=color)
                        a.set_border(width=1.5)
                        if op.get("arrow") or text:      # arrow head only when asked
                            a.set_line_ends(fitz.PDF_ANNOT_LE_NONE, fitz.PDF_ANNOT_LE_OPEN_ARROW)
                        a.set_info(title="TextSwap AI", subject="Line")
                        a.update()

                    elif action == "ink":
                        a = page.add_ink_annot(_ink_strokes(str(op.get("shape", "")).lower(), r))
                        a.set_colors(stroke=color)
                        a.set_border(width=2)
                        a.update()

                    elif action == "stamp":
                        key = re.sub(r"[^a-z]", "", str(op.get("stamp", "")).lower())
                        if key in STAMPS:
                            a = page.add_stamp_annot(r, stamp=STAMPS[key])
                            a.update()
                        else:   # custom stamp text -> bordered red text box
                            label = str(op.get("stamp", "STAMP")).upper()
                            a = page.add_freetext_annot(
                                r, label, fontsize=20, text_color=color,
                                align=fitz.TEXT_ALIGN_CENTER)
                            a.update()
                            border = page.add_rect_annot(r)   # stamp-style border
                            border.set_colors(stroke=color)
                            border.set_border(width=2)
                            border.update()

                    elif action == "freetext":
                        a = page.add_freetext_annot(
                            r, str(op.get("content", "")), fontsize=12, text_color=color)
                        a.update()

                    made += 1
                    touched.add(pno + 1)
            except Exception as e:                      # never crash on one bad item
                log.append(f"Skipped {action} on page {pno + 1}: {e}")

        if made:
            log.append(f"Added {made} {action} annotation(s)" +
                       (f" for '{text}'" if text else ""))
            total += made
        else:
            log.append(f"Nothing added for {action}" + (f" ('{text}' not found)" if text else ""))

    return doc.tobytes(), total, log, sorted(touched)


def render_page(pdf_bytes, page_no=1, zoom=1.4):
    """PNG bytes of one page (1-based) so the app can show a preview."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    page_no = max(1, min(page_no, len(doc)))
    return doc[page_no - 1].get_pixmap(matrix=fitz.Matrix(zoom, zoom)).tobytes("png")