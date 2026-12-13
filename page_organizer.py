import json
import os
import re

import fitz  # PyMuPDF
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq


def get_page_previews(pdf_bytes, n_chars=150):
    """Return (page_count, previews). previews[i] = first words of page i+1."""
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    previews = []
    for page in doc:
        text = " ".join(page.get_text().split())
        previews.append(text[:n_chars] if text else "(no text / image page)")
    return len(doc), previews


def get_operations_from_llm(previews, instruction):
    """Ask the LLM to turn the instruction into a list of page operations."""
    llm = ChatGroq(
        model="openai/gpt-oss-120b",
        api_key=os.getenv("GROQ_API_KEY"),
        temperature=0,
    )
    prompt = ChatPromptTemplate.from_template(
        "You organize PDF pages. The PDF has {count} pages (numbered from 1).\n"
        "Short preview of each page:\n{previews}\n\n"
        "Instruction: {instruction}\n\n"
        "Return ONLY a JSON list of operations, no other text. Allowed operations:\n"
        '{{"action": "swap", "pages": [a, b]}}          swap page a with page b\n'
        '{{"action": "move", "page": a, "to": b}}       move page a so it becomes page b\n'
        '{{"action": "delete", "pages": [a, b, ...]}}   remove pages\n'
        '{{"action": "reverse"}}                         reverse the whole page order\n'
        '{{"action": "rotate", "pages": [a, ...] or "all", "degrees": 90|180|270}}\n'
        "Rules:\n"
        "- Page numbers are 1-based and refer to the CURRENT order after the "
        "previous operations in your list.\n"
        "- If the instruction refers to a page by its content (for example "
        "'the conclusion page'), use the previews to find its number.\n"
        "- Wording like 'replace page 1 with page 10', 'exchange' or 'interchange' "
        "means swap those two pages.\n"
        "- Use only the operations the instruction asks for.\n"
        "- If the instruction is unclear or impossible, return []."
    )
    numbered = "\n".join(f"Page {i + 1}: {p}" for i, p in enumerate(previews))
    raw = (prompt | llm).invoke(
        {"count": len(previews), "previews": numbered, "instruction": instruction}
    ).content

    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return []
    try:
        ops = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []
    return [o for o in ops if isinstance(o, dict) and "action" in o]


def apply_operations(pdf_bytes, ops):
    """
    Apply the operations in order and build the new PDF.
    Returns (new_pdf_bytes, new_order, log)
      new_order: original page numbers (1-based) in their new positions
      log: human-readable list of what was done or skipped
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    total = len(doc)
    order = list(range(total))   # order[i] = original page index at position i
    rotation = {}                # original page index -> extra degrees
    log = []

    def valid(p):
        return isinstance(p, int) and 1 <= p <= len(order)

    for op in ops:
        action = op.get("action")

        if action == "swap":
            a, b = (op.get("pages") or [None, None])[:2]
            if valid(a) and valid(b):
                order[a - 1], order[b - 1] = order[b - 1], order[a - 1]
                log.append(f"Swapped page {a} and page {b}")
            else:
                log.append(f"Skipped swap: invalid pages {op.get('pages')}")

        elif action == "move":
            a, to = op.get("page"), op.get("to")
            if valid(a) and valid(to):
                order.insert(to - 1, order.pop(a - 1))
                log.append(f"Moved page {a} to position {to}")
            else:
                log.append(f"Skipped move: invalid pages {a} -> {to}")

        elif action == "delete":
            pages = [p for p in op.get("pages", []) if valid(p)]
            if pages and len(pages) < len(order):
                order = [o for i, o in enumerate(order, start=1) if i not in pages]
                log.append(f"Deleted page(s) {sorted(pages)}")
            else:
                log.append("Skipped delete: invalid pages (or would remove every page)")

        elif action == "reverse":
            order.reverse()
            log.append("Reversed page order")

        elif action == "rotate":
            pages = op.get("pages")
            degrees = op.get("degrees")
            if degrees not in (90, 180, 270):
                log.append(f"Skipped rotate: invalid degrees {degrees}")
                continue
            targets = range(1, len(order) + 1) if pages == "all" else pages or []
            done = [p for p in targets if valid(p)]
            for p in done:
                idx = order[p - 1]
                rotation[idx] = (rotation.get(idx, 0) + degrees) % 360
            log.append(f"Rotated page(s) {done} by {degrees} degrees")

        else:
            log.append(f"Skipped unknown action: {action}")

    doc.select(order)  # reorder / drop pages
    for new_pos, orig_idx in enumerate(order):
        if orig_idx in rotation:
            page = doc[new_pos]
            page.set_rotation((page.rotation + rotation[orig_idx]) % 360)

    return doc.tobytes(), [o + 1 for o in order], log
