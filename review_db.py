"""
review_db.py  -  DATABASE LAYER (SQLite)

  Uses LLM?  NO
  Uses RAG?  NO   (plain Python + SQL only)

Job: remember every document and every review so nothing is lost
when the app restarts, and so the same PDF is recognised again.

Three tables:
  documents    one row per unique PDF (identified by its SHA-256 hash)
  runs         one row per review we ran on a document
  annotations  one row per finding (quote, severity, comment, verified?)
"""
import hashlib
import os
import sqlite3
from contextlib import closing
from datetime import datetime

DB_PATH = os.getenv("PDFCRAFT_DB", "pdfcraft.db")


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row          # rows behave like dicts
    return conn


def init_db():
    """[PLAIN PYTHON] Create the tables if they do not exist yet."""
    with closing(_connect()) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS documents (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                file_hash  TEXT UNIQUE NOT NULL,
                filename   TEXT,
                pages      INTEGER,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS runs (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL REFERENCES documents(id),
                task        TEXT,
                total       INTEGER,
                verified    INTEGER,
                created_at  TEXT
            );
            CREATE TABLE IF NOT EXISTS annotations (
                id       INTEGER PRIMARY KEY AUTOINCREMENT,
                run_id   INTEGER NOT NULL REFERENCES runs(id),
                page     INTEGER,
                quote    TEXT,
                category TEXT,
                severity TEXT,
                comment  TEXT,
                verified INTEGER
            );
            """
        )


def file_hash(pdf_bytes):
    """[PLAIN PYTHON] Fingerprint of the PDF. Same file -> same hash."""
    return hashlib.sha256(pdf_bytes).hexdigest()


def get_or_create_document(filename, pdf_bytes, pages):
    """[PLAIN PYTHON] Return (document_id, hash). Re-uses the row if the PDF was seen before."""
    h = file_hash(pdf_bytes)
    with closing(_connect()) as conn, conn:
        row = conn.execute("SELECT id FROM documents WHERE file_hash = ?", (h,)).fetchone()
        if row:
            return row["id"], h
        cur = conn.execute(
            "INSERT INTO documents (file_hash, filename, pages, created_at) VALUES (?,?,?,?)",
            (h, filename, pages, datetime.now().isoformat(timespec="seconds")),
        )
        return cur.lastrowid, h


def save_run(document_id, task, findings):
    """[PLAIN PYTHON] Save one review and all its findings. Returns the run id."""
    verified = sum(1 for f in findings if f.get("verified"))
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO runs (document_id, task, total, verified, created_at) VALUES (?,?,?,?,?)",
            (document_id, task, len(findings), verified,
             datetime.now().isoformat(timespec="seconds")),
        )
        run_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO annotations (run_id, page, quote, category, severity, comment, verified) "
            "VALUES (?,?,?,?,?,?,?)",
            [(run_id, f["page"], f["quote"], f["category"], f["severity"],
              f["comment"], 1 if f.get("verified") else 0) for f in findings],
        )
        return run_id


def list_runs(document_id):
    """[PLAIN PYTHON] All past reviews of one document, newest first."""
    with closing(_connect()) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM runs WHERE document_id = ? ORDER BY id DESC", (document_id,))]


def get_run_annotations(run_id):
    """[PLAIN PYTHON] All findings saved for one review."""
    with closing(_connect()) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM annotations WHERE run_id = ? ORDER BY page, id", (run_id,))]
