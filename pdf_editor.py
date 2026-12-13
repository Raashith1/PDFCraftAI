import json
import re
import os
import difflib
import fitz  # PyMuPDF
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from dotenv import load_dotenv

def extract_pages(pdf_bytes):
    """Return a list of text, one entry per page."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    return [page.get_text() for page in doc]


def get_edits_from_llm(pages, instruction):
    load_dotenv()
    """Ask the LLM which exact strings to replace."""
    llm = ChatGroq(
        model="openai/gpt-oss-120b",
        api_key=os.getenv("GROQ_API_KEY"),
        temperature=0,
    )
    prompt = ChatPromptTemplate.from_template(
        "You edit documents. Below is the PDF text, page by page.\n"
        "Instruction: {instruction}\n\n"
        "Return ONLY a JSON list, no other text. Each item: "
        '{{"page": <0-based int>, "original": "<exact text copied from the PDF>", '
        '"replacement": "<new text>"}}\n'
        "Rules:\n"
        "- 'original' must be copied word for word from the PDF, including punctuation "
        "and special characters like curly apostrophes.\n"
        "- 'replacement' must be identical to 'original' except for the words you change.\n"
        "- Keep 'original' short: the changed words plus one or two neighbouring words "
        "for context, never more than one sentence.\n"
        "- Do not change, reorder or reformat any words the instruction did not mention.\n"
        "- If the same text appears more than once, return one item for each page it is on.\n\n"
        "{text}"
    )
    text = "\n\n".join(f"--- PAGE {i} ---\n{t}" for i, t in enumerate(pages))
    raw = (prompt | llm).invoke({"instruction": instruction, "text": text}).content
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    return json.loads(match.group(0)) if match else []


def _color_to_rgb(c):
    """PyMuPDF stores text color as one int; convert to (r, g, b) floats."""
    return ((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255


def _find_span(page, rect):
    """Return the text span that overlaps the found rectangle the most."""
    best, best_area = None, 0
    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for span in line["spans"]:
                inter = fitz.Rect(span["bbox"]) & rect
                area = 0 if inter.is_empty else inter.width * inter.height
                if area > best_area:
                    best, best_area = span, area
    return best


def _base14_fallback(span):
    """Closest built-in font when the original can't be reused."""
    name = span["font"].lower()
    flags = span["flags"]
    bold = bool(flags & 16) or "bold" in name
    italic = bool(flags & 2) or "italic" in name or "oblique" in name
    if flags & 8 or "courier" in name or "mono" in name:
        family = {"": "cour", "b": "cobo", "i": "coit", "bi": "cobi"}
    elif flags & 4 or "times" in name or "serif" in name:
        family = {"": "tiro", "b": "tibo", "i": "tiit", "bi": "tibi"}
    else:
        family = {"": "helv", "b": "hebo", "i": "heit", "bi": "hebi"}
    return family[("b" if bold else "") + ("i" if italic else "")]


def _get_font(doc, page, span, text):
    """
    Try to reuse the PDF's own embedded font (exact match).
    Falls back to a similar built-in font if the embedded font
    doesn't contain every character of the new text.
    Returns (fontname_for_insert_text, is_custom, fitz.Font or None)
    """
    target = span["font"].split("+")[-1].lower()   # strip subset prefix like ABCDEF+
    for f in page.get_fonts(full=True):
        xref, basefont = f[0], f[3].split("+")[-1].lower()
        if basefont == target:
            try:
                _, ext, _, content = doc.extract_font(xref)
                if content and ext not in ("n/a", ""):
                    font = fitz.Font(fontbuffer=content)
                    if all(font.has_glyph(ord(ch)) for ch in text if ch != "\n"):
                        page.insert_font(fontname="orig_" + str(xref), fontbuffer=content)
                        return "orig_" + str(xref), True, font
            except Exception:
                pass
    return _base14_fallback(span), False, None


def _text_width(text, fontname, custom_font, size):
    if custom_font is not None:
        return custom_font.text_length(text, fontsize=size)
    return fitz.get_text_length(text, fontname=fontname, fontsize=size)


def apply_edits(pdf_bytes, edits):
    """Change only the words that differ, keeping font, size, color and background."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    applied = 0

    for e in edits:
        page = doc[e["page"]]
        old_t = e["original"].split()
        new_t = e["replacement"].split()
        if not old_t:
            continue

        # every word on the page: (x0, y0, x1, y1, text, block, line, word_no)
        words = page.get_text("words")
        texts = [w[4] for w in words]
        n = len(old_t)

        # find where the full original text sits (works even if it wraps across lines)
        starts = [k for k in range(len(words) - n + 1) if texts[k:k + n] == old_t]

        # which words differ between original and replacement
        ops = [o for o in difflib.SequenceMatcher(None, old_t, new_t).get_opcodes()
               if o[0] != "equal"]

        # 1) READ everything first (styles, positions) before removing anything
        jobs = []
        for k in starts:
            for tag, i1, i2, j1, j2 in ops:
                if i1 == i2:                      # pure insertion: attach to a neighbour word
                    if i1 > 0:
                        i1 -= 1; j1 -= 1
                    else:
                        i2 += 1; j2 += 1
                old = words[k + i1:k + i2]
                new = " ".join(new_t[j1:j2])
                first, last = old[0], old[-1]
                key = (first[5], first[6])
                same_line = all((w[5], w[6]) == key for w in old)

                tail = []                         # words after the change on the same line
                if same_line:
                    tail = [w for w in words
                            if (w[5], w[6]) == key and w[7] > last[7]]

                jobs.append({
                    "old": old, "new": new, "tail": tail,
                    "span": _find_span(page, fitz.Rect(first[:4])),
                    "tail_spans": [_find_span(page, fitz.Rect(w[:4])) for w in tail],
                    "same_line": same_line,
                })

        #  REMOVE only those words (no fill, keep background)
        for j in jobs:
            for w in j["old"] + j["tail"]:
                r = fitz.Rect(w[:4])
                r = fitz.Rect(r.x0 + 0.5, r.y0 + 0.5, r.x1 - 0.5, r.y1 - 0.5)  # shrink slightly
                page.add_redact_annot(r, fill=False)
        page.apply_redactions(
            images=fitz.PDF_REDACT_IMAGE_NONE,
            graphics=fitz.PDF_REDACT_LINE_ART_NONE,
        )

        #  WRITE the new words, then re-place the shifted tail words
        for j in jobs:
            first, last = j["old"][0], j["old"][-1]
            span = j["span"]
            if span is None:
                continue
            x = first[0]

            if j["new"]:
                fontname, _, cfont = _get_font(doc, page, span, j["new"])
                page.insert_text(
                    (x, span["origin"][1]), j["new"],
                    fontname=fontname, fontsize=span["size"],
                    color=_color_to_rgb(span["color"]),
                )
                new_end = x + _text_width(j["new"], fontname, cfont, span["size"])
            else:
                new_end = x

            if j["same_line"]:
                shift = new_end - last[2]         # how far the rest of the line moves
                for w, tspan in zip(j["tail"], j["tail_spans"]):
                    if tspan is None:
                        continue
                    tname, _, _ = _get_font(doc, page, tspan, w[4])
                    page.insert_text(
                        (w[0] + shift, tspan["origin"][1]), w[4],
                        fontname=tname, fontsize=tspan["size"],
                        color=_color_to_rgb(tspan["color"]),
                    )
            applied += 1

    return doc.tobytes(), applied