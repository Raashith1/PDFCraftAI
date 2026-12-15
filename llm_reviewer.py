"""
llm_reviewer.py  -  LLM LAYER (Generation)

  Uses LLM?  YES  (Groq, openai/gpt-oss-120b)
  Uses RAG?  USES THE RESULT of RAG (it receives the retrieved passages)
             but does no searching itself.

Job: read the passages that rag_index.py found and DECIDE which sentences
are risky / important / beneficial. The LLM never touches the PDF. It only
returns JSON, which the plain-Python files validate and draw.
"""
import json
import os
import re

from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq

SEVERITIES = ("high", "medium", "low", "benefit")


def build_prompt():
    """[LLM] The instructions we give the model. {{ }} are literal braces."""
    return ChatPromptTemplate.from_template(
        "You are a careful contract reviewer. Below are passages from a contract, "
        "each labelled with its page number.\n\n"
        "{passages}\n\n"
        "{task}\n"
        "Return ONLY a JSON list, no other text. Each item:\n"
        '{{"page": <int from the label>, "quote": "<exact sentence copied from the passage>", '
        '"category": "<short label, e.g. Termination, Penalty, Payment>", '
        '"severity": "high|medium|low|benefit", '
        '"comment": "<why it matters, max 25 words>"}}\n'
        "Rules:\n"
        "- 'quote' must be copied EXACTLY from the passage, one or two sentences at most.\n"
        "- Use only the passages above. Do not invent clauses.\n"
        "- Follow the task above exactly; do not add points outside its scope.\n"
        "- high = serious risk, medium = needs attention, low = minor/informational, "
        "benefit = good for the signer.\n"
        "- Return at most 12 items. If nothing is relevant, return []."
    )


GENERAL_TASK = (
    "Task: review the whole contract. Find the important points: risky clauses, "
    "unfair or one-sided terms, penalties, hidden costs, important dates and amounts, "
    "and also clauses that benefit the signer."
)


def build_task(focus):
    """[PLAIN PYTHON] Full review if no focus; otherwise ONLY the requested topic."""
    if focus and focus.strip():
        return (f"Task: report ONLY points about this topic: \"{focus.strip()}\". "
                "Ignore every other clause, even if it is risky. "
                "If the passages contain nothing on this topic, return [].")
    return GENERAL_TASK


def format_passages(docs):
    """[PLAIN PYTHON] Turn retrieved chunks into '[Page 2] text' lines for the prompt."""
    return "\n\n".join(
        f"[Page {d.metadata['page']}] {' '.join(d.page_content.split())}" for d in docs
    )


def get_findings_from_llm(docs, focus=""):
    """[LLM] Send passages + instructions to Groq and return a cleaned list of findings."""
    llm = ChatGroq(
        model="openai/gpt-oss-120b",
        api_key=os.getenv("GROQ_API_KEY"),
        temperature=0,
    )
    raw = (build_prompt() | llm).invoke(
        {"passages": format_passages(docs), "task": build_task(focus)}
    ).content
    return parse_findings(raw)


def parse_findings(raw):
    """[PLAIN PYTHON] Pull the JSON list out of the reply and drop malformed items."""
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return []
    try:
        items = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []

    clean = []
    for it in items:
        if not isinstance(it, dict):
            continue
        quote = str(it.get("quote", "")).strip()
        page = it.get("page")
        if not quote or not isinstance(page, int):
            continue
        severity = str(it.get("severity", "medium")).lower()
        clean.append({
            "page": page,
            "quote": quote,
            "category": str(it.get("category", "General")).strip() or "General",
            "severity": severity if severity in SEVERITIES else "medium",
            "comment": str(it.get("comment", "")).strip(),
        })
    return clean