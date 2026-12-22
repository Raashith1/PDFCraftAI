"""
signing.py  -  SIGNATURE PANEL for PDFCraft AI  (FastAPI router)

Flow:
  1. n8n (or you) POSTs a PDF to /sign/create          -> one unique signing link per recipient
  2. n8n emails each link
  3. Recipient opens /sign/<token>, draws a signature  -> signed copy is stamped onto the PDF
  4. API calls the n8n "signed" webhook                -> n8n fetches /sign/<token>/signed and forwards it

Plain Python + PyMuPDF. No LLM, no RAG.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import threading
import urllib.request
from contextlib import closing
from datetime import datetime, timedelta
from html import escape
from pathlib import Path

import fitz  # PyMuPDF
from fastapi import APIRouter, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel
from dotenv import load_dotenv
load_dotenv()
DB_PATH = os.getenv("PDFCRAFT_DB", "pdfcraft.db")
CONTACTS_DB = os.getenv("PDFCRAFT_CONTACTS_DB", "contacts.db")   # all email ids live here
SIGN_DIR = Path(os.getenv("PDFCRAFT_SIGN_DIR", "signed_docs"))
BASE_URL = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
CALLBACK_URL = os.getenv("N8N_SIGNED_WEBHOOK", "")
EXPIRY_DAYS = 7
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

router = APIRouter(prefix="/sign", tags=["signing"])


# ------------------------------------------------------------------ database
def _db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS sign_requests (
            token TEXT PRIMARY KEY, doc_id TEXT, filename TEXT, email TEXT,
            status TEXT, created_at TEXT, expires_at TEXT,
            signed_at TEXT, signer_name TEXT, signer_ip TEXT, signed_sha256 TEXT, downloaded_at TEXT);
    """)
    cols = [r[1] for r in conn.execute("PRAGMA table_info(sign_requests)")]
    if "downloaded_at" not in cols:                       # database made by an older version
        conn.execute("ALTER TABLE sign_requests ADD COLUMN downloaded_at TEXT")
        conn.commit()
    return conn


def _contacts_db():
    new = not os.path.exists(CONTACTS_DB)
    conn = sqlite3.connect(CONTACTS_DB)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS recipients (email TEXT PRIMARY KEY, name TEXT, created_at TEXT)")
    if new and os.path.exists(DB_PATH):          # first run: copy contacts saved in the old database
        with closing(sqlite3.connect(DB_PATH)) as old:
            if old.execute("SELECT 1 FROM sqlite_master WHERE name='recipients'").fetchone():
                conn.executemany("INSERT OR IGNORE INTO recipients VALUES (?,?,?)",
                                 old.execute("SELECT email, name, created_at FROM recipients").fetchall())
        conn.commit()
    return conn


def _save_contacts(emails, name=""):
    """Add new addresses; never create duplicates or erase an existing name."""
    with closing(_contacts_db()) as conn, conn:
        conn.executemany("INSERT INTO recipients VALUES (?,?,?) ON CONFLICT(email) DO UPDATE SET "
                         "name=COALESCE(NULLIF(excluded.name,''), name)",
                         [(e, name, _now()) for e in emails])


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _check_key(key):
    expected = os.getenv("PDFCRAFT_API_KEY")
    if not expected or not key or not secrets.compare_digest(key, expected):
        raise HTTPException(401, "Bad or missing API key")


def _emails_from(text):
    return [e.lower() for e in EMAIL_RE.findall(text or "")]


# ------------------------------------------------------------------ admin endpoints (API key)
@router.post("/recipients")
def add_recipient(email: str = Form(...), name: str = Form(""), x_api_key: str = Header(None)):
    _check_key(x_api_key)
    found = _emails_from(email)
    if not found:
        raise HTTPException(422, "Not a valid email")
    found = list(dict.fromkeys(found))
    _save_contacts(found, name if len(found) == 1 else "")
    return {"added": ", ".join(found)}


@router.get("/recipients")
def list_recipients(x_api_key: str = Header(None)):
    _check_key(x_api_key)
    with closing(_contacts_db()) as conn:
        return [dict(r) for r in conn.execute("SELECT email, name FROM recipients ORDER BY email")]


@router.post("/create")
def create(file: UploadFile, emails: str = Form(""), use_database: bool = Form(False),
           extract_from_pdf: bool = Form(False), x_api_key: str = Header(None)):
    """One signing link per recipient. Recipients = typed emails + database table + emails found in the PDF."""
    _check_key(x_api_key)
    pdf = file.file.read()
    try:
        doc = fitz.open(stream=pdf, filetype="pdf")
        pdf_text = " ".join(p.get_text() for p in doc) if extract_from_pdf else ""
    except Exception:
        raise HTTPException(422, "Not a readable PDF")

    people = _emails_from(emails) + _emails_from(pdf_text)
    _save_contacts(_emails_from(emails))                      # remember typed addresses
    if use_database:
        with closing(_contacts_db()) as conn:
            people += [r["email"] for r in conn.execute("SELECT email FROM recipients")]
    people = list(dict.fromkeys(people))                      # remove duplicates, keep order
    if not people:
        raise HTTPException(422, "No recipient emails found")

    SIGN_DIR.mkdir(exist_ok=True)
    doc_id = secrets.token_hex(8)
    (SIGN_DIR / f"{doc_id}.pdf").write_bytes(pdf)

    out = []
    with closing(_db()) as conn, conn:
        for email in people:
            token = secrets.token_urlsafe(24)
            expires = (datetime.now() + timedelta(days=EXPIRY_DAYS)).isoformat(timespec="seconds")
            conn.execute("INSERT INTO sign_requests (token, doc_id, filename, email, status, created_at, expires_at) "
                         "VALUES (?,?,?,?,?,?,?)", (token, doc_id, file.filename, email, "pending", _now(), expires))
            out.append({"email": email, "token": token, "link": f"{BASE_URL}/sign/{token}", "expires_at": expires})
    return {"document_id": doc_id, "requests": out}


@router.post("/verify")
def verify(file: UploadFile, x_api_key: str = Header(None)):
    """Check which signature fields in a returned PDF are signed (does NOT validate the certificate)."""
    _check_key(x_api_key)
    try:
        doc = fitz.open(stream=file.file.read(), filetype="pdf")
    except Exception:
        raise HTTPException(422, "Not a readable PDF")
    fields = [{"page": p.number + 1, "name": w.field_name, "signed": bool(w.is_signed)}
              for p in doc for w in (p.widgets() or []) if w.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE]
    signed = sum(1 for f in fields if f["signed"])
    return {"fields": fields, "total": len(fields), "signed": signed,
            "all_signed": bool(fields) and signed == len(fields)}


@router.get("/requests")
def list_requests(x_api_key: str = Header(None)):
    _check_key(x_api_key)
    with closing(_db()) as conn:
        return [dict(r) for r in conn.execute(
            "SELECT token, filename, email, status, created_at, signed_at, signer_name, downloaded_at "
            "FROM sign_requests ORDER BY created_at DESC")]


@router.post("/{token}/downloaded")
def mark_downloaded(token: str, x_api_key: str = Header(None)):
    """The app calls this when YOU download the signed copy, so it stops showing in the waiting list.
    (n8n fetching /signed does not count, because it never calls this.)"""
    _check_key(x_api_key)
    _get(token)
    with closing(_db()) as conn, conn:
        conn.execute("UPDATE sign_requests SET downloaded_at=? WHERE token=? AND status='signed'",
                     (_now(), token))
    return {"marked": token}


@router.delete("/{token}")
def delete_request(token: str, x_api_key: str = Header(None)):
    """Permanently delete a request and its files (pending or signed)."""
    _check_key(x_api_key)
    row = _get(token)
    with closing(_db()) as conn, conn:
        conn.execute("DELETE FROM sign_requests WHERE token=?", (token,))
        left = conn.execute("SELECT COUNT(*) FROM sign_requests WHERE doc_id=?", (row["doc_id"],)).fetchone()[0]
    (SIGN_DIR / f"{token}_signed.pdf").unlink(missing_ok=True)
    if not left:                                   # nobody else is using the original PDF
        (SIGN_DIR / f"{row['doc_id']}.pdf").unlink(missing_ok=True)
    return {"deleted": token}


@router.get("/{token}/signed")
def download_signed(token: str, x_api_key: str = Header(None)):
    _check_key(x_api_key)
    row = _get(token)
    path = SIGN_DIR / f"{token}_signed.pdf"
    if row["status"] != "signed" or not path.exists():
        raise HTTPException(404, "Not signed yet")
    return Response(path.read_bytes(), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="signed_{row["filename"]}"'})


# ------------------------------------------------------------------ recipient endpoints (token = access)
def _get(token):
    with closing(_db()) as conn:
        row = conn.execute("SELECT * FROM sign_requests WHERE token = ?", (token,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown signing link")
    return dict(row)


def _check_open(row):
    if row["status"] == "signed":
        raise HTTPException(409, "This document is already signed")
    if datetime.fromisoformat(row["expires_at"]) < datetime.now():
        raise HTTPException(410, "This signing link has expired")


@router.get("/{token}/pdf")
def view_pdf(token: str):
    row = _get(token)
    path = SIGN_DIR / (f"{token}_signed.pdf" if row["status"] == "signed" else f"{row['doc_id']}.pdf")
    return Response(path.read_bytes(), media_type="application/pdf")


class SignBody(BaseModel):
    name: str
    signature: str          # data URL: data:image/png;base64,....
    consent: bool = False


# Lookup tables used to find the "ink" pixels of the drawn signature.
_ALPHA_INK = bytes(1 if i > 20 else 0 for i in range(256))     # transparent PNG: alpha above 20 = ink
_DARK_INK = bytes(1 if i < 235 else 0 for i in range(256))     # opaque PNG: not-white = ink


def _crop_to_ink(png):
    """
    The browser canvas is big and mostly empty, so a signature drawn in one corner of it
    would end up tiny and off-centre in the PDF box. Cut away the empty border first.
    Returns (png_bytes, width_px, height_px). Falls back to the original image on any problem.
    """
    try:
        pix = fitz.Pixmap(png)
        w, h, n = pix.width, pix.height, pix.n
        samples = pix.samples
        mask = (samples[n - 1::n].translate(_ALPHA_INK) if pix.alpha
                else samples[0::n].translate(_DARK_INK))
        x_min, x_max, y_min, y_max = w, -1, h, -1
        for y in range(h):
            row = mask[y * w:(y + 1) * w]
            if not row.strip(b"\x00"):
                continue                                        # empty row
            y_min, y_max = min(y_min, y), y
            x_min = min(x_min, len(row) - len(row.lstrip(b"\x00")))
            x_max = max(x_max, len(row.rstrip(b"\x00")) - 1)
        if x_max < 0:
            return png, w, h                                    # nothing drawn: keep as is
        pad = 4
        box = fitz.IRect(max(0, x_min - pad), max(0, y_min - pad),
                         min(w, x_max + pad + 1), min(h, y_max + pad + 1))
        cropped = fitz.Pixmap(pix.colorspace, box, pix.alpha)
        cropped.copy(pix, box)
        return cropped.tobytes("png"), box.width, box.height
    except Exception:
        try:
            p = fitz.Pixmap(png)
            return png, p.width, p.height
        except Exception:
            return png, None, None


def _stamp(pdf_bytes, png, name, email, token):
    """
    Put the drawn signature INSIDE every empty signature field of the PDF (the boxes made by
    pdf_sign_field.py). The empty field is removed and replaced by a clean signed box:

        +---------------------------------+
        |        (signature, centred)     |
        |---------------------------------|
        | Signed by NAME                  |
        | email | date | ref              |
        +---------------------------------+

    If the PDF has no signature field, fall back to the last page, bottom right.
    """
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    ink_png, ink_w, ink_h = _crop_to_ink(png)

    def fit(text, width, size):
        """Shrink the font until the text fits inside the box width."""
        need = fitz.get_text_length(text, fontname="helv", fontsize=size)
        return size if need <= width else max(3.5, size * width / need)

    def place(page, box):
        # 1. hide the old blue "Sign here" box completely, then draw one thin clean frame
        page.draw_rect(fitz.Rect(box.x0 - 1.5, box.y0 - 1.5, box.x1 + 1.5, box.y1 + 1.5),
                       color=None, fill=(1, 1, 1))
        page.draw_rect(box, color=(0.35, 0.35, 0.35), width=0.6)

        # 2. split the box: signature area on top, two text lines below
        pad = 4
        text_h = min(24, box.height * 0.4)
        area = fitz.Rect(box.x0 + pad, box.y0 + pad, box.x1 - pad, box.y1 - text_h)

        # 3. signature: as large as fits, never blown up much past natural size, centred
        if ink_w and ink_h:
            scale = min(area.width / ink_w, area.height / ink_h, 0.75)      # 0.75 pt per pixel max
            tw, th = ink_w * scale, ink_h * scale
            cx, cy = (area.x0 + area.x1) / 2, (area.y0 + area.y1) / 2
            page.insert_image(fitz.Rect(cx - tw / 2, cy - th / 2, cx + tw / 2, cy + th / 2),
                              stream=ink_png)
        else:
            page.insert_image(area, stream=ink_png, keep_proportion=True)

        # 4. thin divider and the two text lines
        page.draw_line((box.x0 + pad, box.y1 - text_h + 1), (box.x1 - pad, box.y1 - text_h + 1),
                       color=(0.8, 0.8, 0.8), width=0.4)
        width = box.width - 2 * pad
        line1 = f"Signed by {name}"
        line2 = f"{email}  |  {datetime.now():%Y-%m-%d %H:%M}  |  ref {token[:8]}"
        page.insert_text((box.x0 + pad, box.y1 - text_h + 9.5), line1,
                         fontsize=fit(line1, width, 7.5), color=(0.12, 0.12, 0.12))
        page.insert_text((box.x0 + pad, box.y1 - 4.5), line2,
                         fontsize=fit(line2, width, 5.8), color=(0.3, 0.3, 0.3))

    placed = 0
    for page in doc:
        for w in list(page.widgets() or []):
            if w.field_type == fitz.PDF_WIDGET_TYPE_SIGNATURE and not w.is_signed:
                box = fitz.Rect(w.rect)
                page.delete_widget(w)
                place(page, box)
                placed += 1
    if not placed:                                           # no field in this PDF: old behaviour
        page = doc[-1]
        w, h = page.rect.width, page.rect.height
        place(page, fitz.Rect(w - 230, h - 140, w - 40, h - 80))
    return doc.tobytes()


def _notify(payload):
    if not CALLBACK_URL:
        return
    def run():
        try:
            req = urllib.request.Request(CALLBACK_URL, data=json.dumps(payload).encode(),
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10)
        except Exception:
            pass                                             # never break signing because n8n is down
    threading.Thread(target=run, daemon=True).start()


@router.post("/{token}")
def submit_signature(token: str, body: SignBody, request: Request):
    row = _get(token)
    _check_open(row)
    if not body.consent or not body.name.strip():
        raise HTTPException(422, "Name and consent are required")
    if not body.signature.startswith("data:image/png;base64,"):
        raise HTTPException(422, "Signature must be a PNG")
    png = base64.b64decode(body.signature.split(",", 1)[1])
    if len(png) > 1_000_000 or not png.startswith(b"\x89PNG"):
        raise HTTPException(422, "Invalid signature image")

    original = (SIGN_DIR / f"{row['doc_id']}.pdf").read_bytes()
    signed = _stamp(original, png, body.name.strip()[:80], row["email"], token)
    (SIGN_DIR / f"{token}_signed.pdf").write_bytes(signed)

    ip = request.client.host if request.client else ""
    with closing(_db()) as conn, conn:
        conn.execute("UPDATE sign_requests SET status='signed', signed_at=?, signer_name=?, signer_ip=?, signed_sha256=? "
                     "WHERE token=? AND status='pending'",
                     (_now(), body.name.strip()[:80], ip, hashlib.sha256(signed).hexdigest(), token))
    _notify({"event": "signed", "token": token, "email": row["email"], "name": body.name.strip(),
             "filename": row["filename"], "download_url": f"{BASE_URL}/sign/{token}/signed"})
    return {"status": "signed"}


PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign document</title><style>
body{font-family:system-ui,sans-serif;max-width:780px;margin:24px auto;padding:0 16px}
iframe{width:100%;height:480px;border:1px solid #ccc;border-radius:6px}
canvas{border:1px dashed #888;border-radius:6px;width:100%;height:160px;touch-action:none;background:#fff}
input[type=text]{width:100%;padding:8px;margin:6px 0;box-sizing:border-box}
button{padding:10px 18px;margin-right:8px;border:0;border-radius:6px;cursor:pointer}
#go{background:#1a56db;color:#fff}#msg{margin-top:12px;font-weight:600}</style></head><body>
<h2>Sign: __FILE__</h2><p>For <b>__EMAIL__</b></p>
<iframe src="/sign/__TOKEN__/pdf"></iframe>
<h3>Your signature</h3><canvas id="pad"></canvas>
<button id="clear">Clear</button>
<input id="name" type="text" placeholder="Type your full name">
<label><input id="consent" type="checkbox"> I agree to sign this document electronically.</label><br><br>
<button id="go">Sign document</button><div id="msg"></div>
<script>
const c=document.getElementById('pad'),x=c.getContext('2d');let draw=false,drawn=false;
function size(){const r=c.getBoundingClientRect();c.width=r.width*2;c.height=r.height*2;x.scale(2,2);x.lineWidth=2;x.lineCap='round';x.strokeStyle='#111'}
size();
function pos(e){const r=c.getBoundingClientRect();return[e.clientX-r.left,e.clientY-r.top]}
c.onpointerdown=e=>{draw=true;drawn=true;const[a,b]=pos(e);x.beginPath();x.moveTo(a,b)};
c.onpointermove=e=>{if(!draw)return;const[a,b]=pos(e);x.lineTo(a,b);x.stroke()};
window.onpointerup=()=>draw=false;
document.getElementById('clear').onclick=()=>{x.clearRect(0,0,c.width,c.height);drawn=false};
document.getElementById('go').onclick=async()=>{
 const m=document.getElementById('msg');
 if(!drawn){m.textContent='Please draw your signature.';return}
 const r=await fetch('/sign/__TOKEN__',{method:'POST',headers:{'Content-Type':'application/json'},
  body:JSON.stringify({name:document.getElementById('name').value,signature:c.toDataURL('image/png'),
  consent:document.getElementById('consent').checked})});
 const j=await r.json().catch(()=>({}));
 m.textContent=r.ok?'Signed. Thank you - you can close this page.':(j.detail||'Could not sign');
 if(r.ok)setTimeout(()=>location.reload(),1500)};
</script></body></html>"""


@router.get("/{token}", response_class=HTMLResponse)
def signing_page(token: str):
    row = _get(token)
    if row["status"] == "signed":
        return HTMLResponse("<h3>This document is already signed. Thank you.</h3>")
    _check_open(row)
    return HTMLResponse(PAGE.replace("__TOKEN__", token).replace("__FILE__", escape(row["filename"] or ""))
                        .replace("__EMAIL__", escape(row["email"])))