"""
study_pipeline.py  -  THE CONDUCTOR for Study Material

  Uses LLM?  CALLS study_llm.py  (steps 3 and 5)
  Uses RAG?  CALLS rag_index.py + study_rag.py (steps 2 and 4)

Flow:
  1. DB   register the PDF (or recognise it from before)           review_db
  2. RAG  index the PDF into ChromaDB (skipped if cached)          rag_index
  3. LLM  understand the request: topics + annotation style        study_llm
  4. RAG  retrieve passages SEPARATELY for each topic              study_rag
  5. LLM  pick the sentences that best explain each topic          study_llm
  5b PY   (strict) drop sentences that do not mention the topic    study_llm
  6. PY   verify each quote exists on its page                     review_annotator
  7. PY   draw one colour per topic, with the key point as comment study_annotator
  8. DB   save the run and every finding                           review_db
"""
import fitz

import rag_index
import review_annotator
import review_db
import study_annotator
import study_llm
import study_rag


def study_annotate(pdf_bytes, filename, request, add_comments=True, style_override=None,
                   strict=True, shape_override=None):
    review_db.init_db()
    pages = len(fitz.open(stream=pdf_bytes, filetype="pdf"))

    doc_id, doc_hash = review_db.get_or_create_document(filename, pdf_bytes, pages)   # 1 DB
    store = rag_index.build_index(pdf_bytes, doc_hash)                                # 2 RAG
    plan = study_llm.plan_request(request)                                            # 3 LLM
    topic_docs = study_rag.retrieve_by_topic(store, plan["topics"], k=4)              # 4 RAG
    if not any(topic_docs.values()):
        return {"error": "No readable text found. Scanned PDFs need OCR first."}

    specs = study_annotator.build_specs(plan, style_override, shape_override)         # dropdown beats LLM
    findings = study_llm.find_quotes(topic_docs)                                      # 5 LLM
    removed = 0
    if strict:                                            # drop sentences about other concepts
        findings, removed = study_llm.keep_on_topic(findings)                         # 5b PY
    findings = review_annotator.verify_findings(pdf_bytes, findings)                  # 6 PY
    annotated = study_annotator.draw_study(pdf_bytes, findings, specs, add_comments)  # 7 PY
    run_id = review_db.save_run(doc_id, f"study: {request.strip()[:200]}", findings)  # 8 DB

    summary = {}
    for t in plan["topics"]:
        hits = [f for f in findings if f["category"] == t and f["verified"]]
        summary[t] = {"count": len(hits), "pages": sorted({f["page"] for f in hits}),
                      "color": specs[t]["color"], "style": specs[t]["style"]}
    return {
        "pdf": annotated, "findings": findings, "plan": plan, "summary": summary,
        "run_id": run_id, "document_id": doc_id,
        "stats": {"proposed": len(findings), "off_topic_removed": removed,
                  "verified": sum(1 for f in findings if f["verified"]),
                  "pages": pages},
    }