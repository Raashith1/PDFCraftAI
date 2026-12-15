"""
review_pipeline.py  -  THE CONDUCTOR

  Uses LLM?  CALLS llm_reviewer.py (step 4)
  Uses RAG?  CALLS rag_index.py   (steps 2-3)
  Itself:    plain Python that runs the steps in order.

Flow:
  1. DB   : register the PDF (or recognise it from before)
  2. RAG  : index the PDF into ChromaDB (skipped if cached)
  3. RAG  : retrieve passages for each risk topic
  4. LLM  : decide which sentences are risky / beneficial  -> JSON
  5. PY   : verify every quote exists on the page
  6. PY   : draw coloured highlights + comments
  7. DB   : save the run and every finding
"""
import fitz

import llm_reviewer
import rag_index
import review_annotator
import review_db

# What the retriever searches for. Each line is one "question" to the PDF.
RISK_QUERIES = [
    "termination of the agreement and notice period",
    "penalty, late fee or liquidated damages",
    "limitation of liability, indemnity and warranties",
    "payment terms, salary, fees and amounts",
    "automatic renewal and contract duration",
    "non-compete, exclusivity and confidentiality obligations",
    "governing law, jurisdiction and dispute resolution",
    "intellectual property ownership",
    "unilateral changes or amendment rights",
    "important dates, deadlines and expiry",
]


def review_contract(pdf_bytes, filename, focus=""):
    review_db.init_db()
    pages = len(fitz.open(stream=pdf_bytes, filetype="pdf"))

    doc_id, doc_hash = review_db.get_or_create_document(filename, pdf_bytes, pages)   # 1 DB
    store = rag_index.build_index(pdf_bytes, doc_hash)                                # 2 RAG

    if focus.strip():      # focused review: search only for the topic the user typed
        queries, k = [focus.strip()], 4
    else:                  # full review: search for every standard risk topic
        queries, k = RISK_QUERIES, 3
    passages = rag_index.retrieve_for_queries(store, queries, k=k)                    # 3 RAG
    if not passages:
        return {"error": "No readable text found. Scanned PDFs need OCR first."}

    findings = llm_reviewer.get_findings_from_llm(passages, focus)                    # 4 LLM
    findings = review_annotator.verify_findings(pdf_bytes, findings)                  # 5 PY
    annotated = review_annotator.draw_review(pdf_bytes, findings)                     # 6 PY

    task = "contract review" + (f": {focus.strip()}" if focus.strip() else "")
    run_id = review_db.save_run(doc_id, task, findings)                               # 7 DB

    verified = sum(1 for f in findings if f["verified"])
    return {
        "pdf": annotated,
        "findings": findings,
        "run_id": run_id,
        "document_id": doc_id,
        "stats": {"proposed": len(findings), "verified": verified,
                  "passages_used": len(passages), "pages": pages},
    }