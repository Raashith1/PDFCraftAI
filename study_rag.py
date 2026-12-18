"""
study_rag.py  -  RAG LAYER for Study Material

  Uses LLM?  NO
  Uses RAG?  YES (retrieval only)

The contract reviewer asked ONE merged question. A student asks several
separate topics ("Atoms", "Molecules", "Periodic table"), and we must keep
each topic's passages SEPARATE, so each topic can get its own colour.
Indexing is re-used from rag_index.py (same chunks, same ChromaDB cache).
"""


def retrieve_by_topic(store, topics, k=4):
    """
    [RAG - retrieval] For every topic, fetch the k most similar chunks.
    Returns {topic: [chunks sorted by page]}.
    """
    result = {}
    for topic in topics:
        docs = store.similarity_search(topic, k=k)
        docs.sort(key=lambda d: d.metadata["page"])
        result[topic] = docs
    return result
