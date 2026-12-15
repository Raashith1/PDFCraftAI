"""
rag_index.py  -  RAG LAYER (Retrieval)

  Uses LLM?  NO   (no chat model is called here)
  Uses RAG?  YES  (this file IS the retrieval half of RAG)

RAG = Retrieval-Augmented Generation. Two halves:
  1. RETRIEVAL  (this file)  : find the few passages of the contract that matter
  2. GENERATION (llm_reviewer.py): the LLM reads only those passages

Why bother? A contract can be 50 pages. We do not send all of it to the LLM.
We search it first and hand over only the relevant passages, each labelled
with its page number so we know where to draw the annotation later.

The embedding model (all-MiniLM-L12-v2) turns text into numbers so that
"termination" and "ending the agreement" land close together. It is NOT a
chat LLM: it cannot write or reason, it only measures similarity.
"""
import os
from functools import lru_cache

import fitz  # PyMuPDF
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

CHROMA_DIR = os.getenv("PDFCRAFT_CHROMA_DIR", "chroma_store")


@lru_cache(maxsize=1)
def get_embeddings():
    """[RAG] Load the embedding model once (it is slow to load)."""
    from langchain_huggingface import HuggingFaceEmbeddings
    return HuggingFaceEmbeddings(model_name="all-MiniLM-L12-v2")


def split_into_chunks(pdf_bytes):
    """
    [RAG - indexing, plain Python] Cut the PDF into small pieces, page by page.
    Every piece remembers its page number in metadata. Normal RAG demos lose
    this; we keep it because we need the page to place the annotation.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=100)
    chunks = []
    for page_no, page in enumerate(doc, start=1):
        text = page.get_text().strip()
        if not text:
            continue                                   # scanned/blank page
        for piece in splitter.split_text(text):
            chunks.append(Document(page_content=piece, metadata={"page": page_no}))
    return chunks


def build_index(pdf_bytes, doc_hash):
    """
    [RAG - indexing] Embed the chunks and store them in ChromaDB (on disk).
    Caching: the collection name comes from the PDF hash, so if the same PDF
    is uploaded again the chunks are already there and embedding is skipped.
    """
    store = Chroma(
        collection_name=f"doc_{doc_hash[:16]}",
        embedding_function=get_embeddings(),
        persist_directory=CHROMA_DIR,
    )
    if store._collection.count() == 0:                 # first time we see this PDF
        chunks = split_into_chunks(pdf_bytes)
        if chunks:
            store.add_documents(chunks)
    return store


def retrieve_for_queries(store, queries, k=3, max_passages=20):
    """
    [RAG - retrieval] For each question ("termination clause", "penalty"...),
    fetch the k most similar chunks. Merge, remove duplicates, sort by page.
    """
    seen, passages = set(), []
    for q in queries:
        for doc in store.similarity_search(q, k=k):
            key = (doc.metadata["page"], doc.page_content[:80])
            if key not in seen:
                seen.add(key)
                passages.append(doc)
    passages.sort(key=lambda d: d.metadata["page"])
    return passages[:max_passages]
