"""
study_llm.py  -  LLM LAYER for Study Material

  Uses LLM?  YES (Groq, openai/gpt-oss-120b)  - TWO separate calls
  Uses RAG?  find_quotes() RECEIVES the passages that RAG retrieved.

Call 1  plan_request : turn the student's sentence into topics + annotation style.
                       (happens BEFORE RAG, because RAG needs the topics to search)
Call 2  find_quotes  : read the retrieved passages and pick the sentences that
                       best explain each topic.

The LLM never touches the PDF. It returns JSON; plain Python verifies and draws.
"""
import json
import os
import re

from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

STYLES = ("highlight", "underline", "squiggly", "strikeout", "rectangle",
          "circle", "line", "arrow", "ink", "note")
INK_SHAPES = ("underline", "circle", "arrow", "check", "cross", "scribble")
COLOR_NAMES = ("yellow", "green", "blue", "pink", "orange", "purple", "cyan", "red")


def _llm():
    return ChatGroq(model="openai/gpt-oss-120b", api_key=os.getenv("GROQ_API_KEY"), temperature=0)


# --------------------------------------------------------------------------
# Call 1: understand the request
# --------------------------------------------------------------------------
def build_plan_prompt():
    """[LLM] Instructions for splitting the request into topics, each with its OWN annotation."""
    return ChatPromptTemplate.from_template(
        "A student uploaded study material and typed a request. Extract what they want.\n"
        "Request: {request}\n\n"
        "Return ONLY a JSON object, no other text:\n"
        '{{"topics": [{{"topic": "<topic>", "style": "highlight", "color": null, "shape": null}}]}}\n'
        "Rules:\n"
        "- One item per separate concept. Split a list into separate topics (for example "
        "'atoms, molecules and the periodic table' -> 'Atoms', 'Molecules', 'Periodic table'). "
        "Maximum 6.\n"
        "- Remove filler words such as 'what is', 'explain', 'need', 'in highlight annotation'.\n"
        "- 'style' is one of: highlight, underline, squiggly, strikeout, rectangle, circle, line, "
        "arrow, ink, note. Words: box/border = rectangle; oval/ellipse = circle; "
        "pen/freehand/hand-drawn/drawing = ink; sticky note/comment = note; "
        "margin line/straight line = line; pointer = arrow.\n"
        "- If the student names ONE style for everything, use it for every topic. If they name "
        "different styles for different topics, give each topic its own. Default highlight.\n"
        "- 'shape' only when style is ink: underline, circle, arrow, check, cross or scribble "
        "(default underline). Otherwise null.\n"
        "- 'color' is one of: yellow, green, blue, pink, orange, purple, cyan, red if the student "
        "named a colour for that topic, otherwise null."
    )


def parse_plan(raw, request):
    """
    [PLAIN PYTHON] Safe parsing. Returns
      {"topics": [names], "specs": {topic: {"style", "color", "shape"}}}
    If anything is wrong, fall back to one topic + highlight.
    """
    def spec(style, color, shape):
        style = str(style or "highlight").lower()
        style = style if style in STYLES else "highlight"
        color = str(color or "").lower()
        shape = str(shape or "").lower()
        return {
            "style": style,
            "color": color if color in COLOR_NAMES else None,
            "shape": (shape if shape in INK_SHAPES else "underline") if style == "ink" else None,
        }

    fallback_topic = request.strip()
    fallback = {"topics": [fallback_topic], "specs": {fallback_topic: spec("highlight", None, None)}}
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        return fallback
    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return fallback

    topics, specs = [], {}
    for item in data.get("topics", []):
        if isinstance(item, str):                      # plain string topic
            item = {"topic": item}
        if not isinstance(item, dict):
            continue
        name = str(item.get("topic", "")).strip()
        if not name or name in specs:
            continue
        specs[name] = spec(item.get("style") or data.get("style"),
                           item.get("color") or data.get("color"), item.get("shape"))
        topics.append(name)
        if len(topics) == 6:
            break
    return {"topics": topics, "specs": specs} if topics else fallback


def plan_request(request):
    """[LLM] Call 1: sentence -> {topics, style, color}."""
    raw = (build_plan_prompt() | _llm()).invoke({"request": request}).content
    return parse_plan(raw, request)


# --------------------------------------------------------------------------
# Call 2: pick the sentences to annotate
# --------------------------------------------------------------------------
def build_quote_prompt():
    """[LLM] Instructions for choosing the best sentences per topic."""
    return ChatPromptTemplate.from_template(
        "You are helping a student study. For each topic below you are given passages from "
        "the student's study material, each labelled with its page.\n\n"
        "{sections}\n\n"
        "For each topic, pick the sentences that best explain or define it: definitions, "
        "key facts and important rules.\n"
        "Return ONLY a JSON list, no other text. Each item:\n"
        '{{"topic": "<topic exactly as written above>", "page": <int from the label>, '
        '"quote": "<exact text copied from the passage>", "note": "<key takeaway, max 20 words>"}}\n'
        "Rules:\n"
        "- 'quote' must be copied EXACTLY from the passage: one to three consecutive sentences.\n"
        "- Use only the passages listed under that topic. Do not invent text.\n"
        "- Pick ONLY sentences that are about the topic itself. A sentence about a DIFFERENT "
        "concept must not be picked, even if it sits right next to the topic (for example, when "
        "the topic is 'Mass number', do not pick the sentence that defines 'Atomic number').\n"
        "- Prefer the sentence that defines the topic. Add more sentences only if they also talk "
        "about that same topic.\n"
        "- At most 3 items per topic. If a topic is not covered in its passages, return no item for it.\n"
        "- Skip passages that only mention the topic in passing."
    )


def format_sections(topic_docs):
    """[PLAIN PYTHON] Build '### TOPIC: X' blocks, each with its own '[Page n] text' lines."""
    blocks = []
    for topic, docs in topic_docs.items():
        lines = "\n".join(
            f"[Page {d.metadata['page']}] {' '.join(d.page_content.split())}" for d in docs
        )
        blocks.append(f"### TOPIC: {topic}\n{lines}")
    return "\n\n".join(blocks)


def parse_quotes(raw, topics):
    """[PLAIN PYTHON] Extract the JSON list and keep only well-formed items for known topics."""
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return []
    try:
        items = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []

    lookup = {t.lower(): t for t in topics}
    clean = []
    for it in items:
        if not isinstance(it, dict):
            continue
        topic = lookup.get(str(it.get("topic", "")).strip().lower())
        quote = str(it.get("quote", "")).strip()
        page = it.get("page")
        if not topic or not quote or not isinstance(page, int):
            continue
        clean.append({
            "page": page,
            "quote": quote,
            "category": topic,             # topic name (re-uses the database column)
            "severity": "study",
            "comment": str(it.get("note", "")).strip(),
        })
    return clean


_STOPWORDS = {"a", "an", "the", "of", "and", "or", "in", "on", "to", "is", "are", "what", "about"}


def _stem(word):
    """[PLAIN PYTHON] Very small stemmer: 'molecules' -> 'molecule', 'isotopes' -> 'isotope'."""
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def keep_on_topic(findings):
    """
    [PLAIN PYTHON] Strict filter. Keep a sentence only if it contains EVERY meaningful word
    of its topic ('Mass number' needs both 'mass' and 'number'). This removes neighbouring
    sentences about a different concept, such as the 'atomic number' sentence.
    Returns (kept, removed_count).
    """
    kept = []
    for f in findings:
        words = [_stem(w) for w in re.findall(r"[a-z0-9]+", f["category"].lower())
                 if w not in _STOPWORDS]
        text = f["quote"].lower()
        if all(w in text for w in words):
            kept.append(f)
    return kept, len(findings) - len(kept)


def find_quotes(topic_docs):
    """[LLM] Call 2: retrieved passages -> sentences worth annotating."""
    raw = (build_quote_prompt() | _llm()).invoke(
        {"sections": format_sections(topic_docs)}
    ).content
    return parse_quotes(raw, list(topic_docs.keys()))