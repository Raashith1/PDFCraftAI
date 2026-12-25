# PDFCraft AI - Edit, Organize, Annotate and Sign PDFs with Plain English

A Streamlit app that lets you **edit text**, **reorganize pages**, **add annotations** and **collect e-signatures** on a PDF. A Groq LLM plans the change, and PyMuPDF applies it exactly, so the original look of your document is preserved. A small FastAPI service and optional **n8n** workflows automate the signing process end to end.

> Try: `Replace 99% with 100%` | `Swap page 1 and page 10` | `Highlight "revenue" in yellow` | `Draw a red rectangle around "99% accuracy"`

## Features

### 1. Edit Text
- Replace text with a natural-language instruction
- Changes **only the words that differ**, leaving everything else untouched
- Keeps the original **font, font size and text color**
- Keeps the **background** (images and vector shapes), with no white patches
- Handles text that wraps across two lines

### 2. Organize Pages
- **Swap**, **move**, **rotate** and **delete** pages, or **reverse** the page order
- Find pages by content, e.g. `Move the conclusion page to the end`
- Shows the new page order and a log of what was done

### 3. Annotate
Adds real PDF annotations that stay editable in Adobe Acrobat and other viewers:

| Annotation | Example instruction |
|---|---|
| **Highlight** | `Highlight "revenue" in yellow` |
| **Underline** | `Underline "Friday" in blue` |
| **Strikeout** | `Strike out "Remove this sentence" in red` |
| **Rectangle** | `Draw a red rectangle around "99% accuracy"` |
| **Circle** | `Draw a green circle around "conclusion"` |
| **Line** | `Add a red line annotation on page 1` |
| **Free text** | `Add free text "Draft v2" at the bottom-left of page 1` |

The app also supports squiggly underline, hand-drawn ink shapes, rubber stamps and sticky notes. A preview of the annotated page is shown before download.

### 4. Signatures (new)
Two ways to get a document signed. Both start from the **Signatures** tab.

**A. Signature box inside the PDF**
- Choose **which page(s)** get a signature box: `3`, `1,3`, `2-4`, `all`, or leave empty for the last page
- Choose the **position** on the page (bottom right / left / center, top right / left, center) and a **label** such as "Employee signature"
- PyMuPDF draws a **visible "Sign here" box** and places a real **PDF signature field** on top of it
- Preview the page, download the PDF, or **email it** to one or more recipients (one separate email each)
- Recipients can sign the field in Adobe Acrobat / Reader

**B. Web signature panel (tracked, no reply email needed)**
- Each recipient gets a **private, one-time link** that expires after 7 days
- On the page they see the document, **draw their signature**, type their name and tick a consent box
- The signature is placed **inside your signature box** at its exact size and position (the layout adapts to the box size), together with a "Signed by name | email | date | ref" line
- A **Status table** shows pending and signed requests, with a download button for each signed PDF
- An audit record is kept per signature: time, signer name, IP address and a SHA-256 hash of the signed file
- A `/sign/verify` endpoint reports which signature fields in a returned PDF are signed

**Automation with n8n (optional)**
- **Workflow 1, send for signature:** Webhook -> HTTP Request (creates the signing links through the API) -> Split Out -> Send Email (one link per recipient)
- **Workflow 2, signed PDF received:** Webhook (called by the API when someone signs) -> HTTP Request (downloads the signed PDF) -> Send Email (forwards it to you)
- Import the files from the `n8n/` folder, then set your SMTP credential and API key

> **Not a certified digital signature.** The web panel creates a simple electronic signature: a drawn signature image with a time, IP and hash record. It does not use a certificate. For contracts that matter, check what your jurisdiction and the other party require.

Every tool ends with a one-click download of the new PDF.

## Tech Stack

| Area | Tools |
|---|---|
| UI | Streamlit |
| API | FastAPI + Uvicorn (signing service) |
| Automation | n8n (webhooks, email) |
| LLM | Groq (`openai/gpt-oss-120b`) via `langchain-groq` |
| PDF processing | PyMuPDF (`fitz`) |
| Storage | SQLite (signing requests, recipients), local `signed_docs/` folder |
| Email | SMTP with a Gmail App Password (direct sending), or n8n Send Email |
| Config | python-dotenv |

## Project Structure

```
PDFCraftAI/
├── chatUI.py            # Streamlit app (all tabs)
├── pdf_editor.py        # LLM edit plan + text replacement logic
├── page_organizer.py    # LLM page plan + swap / rotate / delete logic
├── annotator.py         # LLM annotation plan + annotation drawing logic
│
├── api.py               # FastAPI app (includes the signing router)
├── signing.py           # Signing API: links, signature page, stamping, verify
├── sign_tab.py          # Streamlit "Signatures" tab
├── pdf_sign_field.py    # PyMuPDF signature boxes + SMTP sending
├── n8n/
│   ├── n8n_send_for_signature.json   # Workflow 1
│   └── n8n_signed_callback.json      # Workflow 2
│
├── requirements.txt
├── .env                 # your keys (NOT committed)
└── README.md
```

## Setup

1. **Clone the repo**
   ```bash
   git clone https://github.com/Raashith1/PDFCraftAI.git
   cd PDFCraftAI
   ```

2. **Create and activate a virtual environment**
   ```bash
   python -m venv .venv
   # Windows
   .venv\Scripts\activate
   # macOS / Linux
   source .venv/bin/activate
   ```

3. **Install dependencies**
   ```bash
   python -m pip install -r requirements.txt
   python -m pip install fastapi uvicorn python-multipart requests
   ```

4. **Create a `.env` file** in the project folder:
   ```
   GROQ_API_KEY=your_groq_key
   PDFCRAFT_API_KEY=choose-a-long-random-secret

   PDFCRAFT_API_URL=http://127.0.0.1:8000
   PUBLIC_BASE_URL=http://127.0.0.1:8000

   # only if you send the PDF itself by email from Python
   SMTP_USER=you@gmail.com
   SMTP_APP_PASSWORD=your16letterapppassword

   # only if you use n8n
   N8N_SEND_WEBHOOK=http://127.0.0.1:5678/webhook/send-for-signature
   N8N_SIGNED_WEBHOOK=http://127.0.0.1:5678/webhook/pdf-signed
   ```
   - `GROQ_API_KEY`: free key at [console.groq.com](https://console.groq.com)
   - `PDFCRAFT_API_KEY`: a password you invent for your own signing API (not your Groq key)
   - `SMTP_APP_PASSWORD`: a Google **App Password** (requires 2-Step Verification), without spaces

5. **Run the app** (each in its own terminal, with the virtual environment active)
   ```bash
   streamlit run chatUI.py            # the UI        -> http://localhost:8501
   uvicorn api:app --port 8000        # signing API   -> http://127.0.0.1:8000/docs
   npx n8n                            # optional n8n  -> http://localhost:5678
   ```
   Restart `uvicorn` and Streamlit after changing `.env` or any `.py` file.

### n8n setup (optional)
1. Install Node.js (LTS), then run `npx n8n` and create your account at `http://localhost:5678`.
2. Import both workflows from the `n8n/` folder (**Import from file**).
3. In Workflow 1 and 2, set the `x-api-key` header to your `PDFCRAFT_API_KEY` and create an SMTP credential (Gmail: host `smtp.gmail.com`, port `465`, SSL on, App Password).
4. Turn both workflows **Active**. The webhook paths must be exactly `send-for-signature` and `pdf-signed`.
5. Use `127.0.0.1` instead of `localhost` in n8n URLs, and `host.docker.internal` if n8n runs in Docker.

## How to Use

1. Pick a tab: **Edit Text**, **Organize Pages**, **Annotate** or **Signatures**
2. Upload a PDF
3. Type an instruction in plain English (Signatures: pick the page, position and recipients instead)
4. Click the action button, review the result, and download the new PDF

Page numbers start at 1, the same as in a PDF viewer.

**To collect signatures:** open **Signatures** -> **Signature box inside the PDF** -> choose page(s) and position -> **Create signature box** -> under *Collect the signature on the web* enter the recipients and click **Create signing links** (or **Send via n8n**). Recipients open their link and sign. Download each signed PDF from the **Status** table.

## How It Works

The key design choice: **the LLM plans, the code executes.** The model never touches the PDF directly. It only returns structured JSON, which the code validates and applies. A bad instruction is skipped and logged instead of silently damaging the document. The signing feature uses no LLM at all: it is plain Python and PyMuPDF.

**Edit Text**
```
PDF -> extract text per page -> LLM returns JSON [{page, original, replacement}]
    -> diff original vs replacement word by word
    -> read font, size and color of the old words
    -> remove only the changed words (no background fill)
    -> write new words in the same style -> download
```

**Organize Pages**
```
PDF -> short preview of every page -> LLM returns JSON operations
    -> [{"action": "swap", "pages": [1, 10]}, {"action": "rotate", ...}]
    -> code applies operations in order, skipping invalid page numbers
    -> rebuild the PDF -> download
```

**Annotate**
```
PDF -> page text -> LLM returns JSON
    -> [{"action": "highlight", "text": "revenue", "color": "yellow"}, ...]
    -> code normalizes the plan (e.g. "line annotation" always becomes a plain line)
    -> finds the text on the page and adds real PDF annotations
    -> preview the page -> download
```

**Signatures: web signing**
```
Streamlit: choose pages + position -> PyMuPDF adds a visible box + signature field
    -> POST /sign/create (API key) -> one random token + link per recipient
    -> link is emailed (n8n Send Email, or copied from the app)
Recipient: opens /sign/<token> -> draws signature + name + consent
    -> API reads the field's rectangle, removes the empty field,
       places the signature image + "Signed by ..." line inside it
    -> stores signed PDF, SHA-256, IP, time -> calls the n8n "signed" webhook
n8n / app: GET /sign/<token>/signed (API key) -> forward or download the signed PDF
```

**Signatures: box inside the PDF**
```
PDF + pages ("2,4") + position -> PyMuPDF draws a "Sign here" box
    -> adds an empty signature field on each chosen page
    -> download, or email as an attachment (one email per recipient)
    -> recipient signs the field in Acrobat / Reader
```

## API Endpoints

All endpoints marked "key" need the header `x-api-key: <PDFCRAFT_API_KEY>`. Interactive docs are at `/docs`.

| Endpoint | Auth | Purpose |
|---|---|---|
| `POST /sign/create` | key | Upload a PDF, get one signing link per recipient |
| `POST /sign/recipients` / `GET /sign/recipients` | key | Add or list saved recipients |
| `GET /sign/requests` | key | Status of every signing request |
| `GET /sign/{token}/signed` | key | Download a signed PDF |
| `POST /sign/verify` | key | Report which signature fields in a PDF are signed |
| `GET /sign/{token}` | token | The signing page recipients open |
| `POST /sign/{token}` | token | Submit a signature |

## Known Limitations

- Text editing and text-anchored annotations need **text-based PDFs**. Scanned PDFs need OCR first
- A much longer replacement can run past the page edge (no text reflow yet)
- If the original font lacks a needed character, the closest built-in font is used
- Text must match the PDF exactly for highlight, underline and strikeout
- A rectangle or circle around text that wraps across lines is drawn once per line
- Without a position, line and shape annotations are placed at the center of the page
- **Signatures:** the web panel creates a simple electronic signature (drawn image plus an audit record), not a certified digital signature
- Each recipient's signature is placed in **every** empty signature box of their copy, so one document cannot yet have different signers in different boxes
- `/sign/verify` checks that a field contains a signature. It does not validate a certificate or detect later edits
- A signature drawn with Acrobat's "Fill & Sign" tool is an image, not a signature field, so it is reported as unsigned
- Recipients outside your computer need `PUBLIC_BASE_URL` set to a public **HTTPS** address, because `localhost` links only work on your own machine
- The n8n "Send for signature" workflow emails the **saved recipients**. Typed emails work with **Create signing links** in the app
- The signature box can cover existing text on the page, so choose another position if needed
- LLM output can occasionally be wrong, so review the result before using it

## Roadmap

- [ ] OCR support for scanned PDFs
- [ ] Text reflow for longer replacements
- [ ] Page thumbnails with before/after preview
- [ ] Merge pages from multiple PDFs
- [ ] Remove-all-annotations button and edit history
- [ ] Place the signature box next to a chosen text, such as "The Employee:"
- [ ] Different signers for different boxes in one document
- [ ] Real digital signatures with a certificate (for example with pyHanko)
- [ ] Reminder emails for recipients who have not signed

## Security Note

Never commit your `.env` file, `pdfcraft.db` or the `signed_docs/` folder. Make sure all three are listed in `.gitignore`.

Signing links are random, single-use and expire after 7 days, but anyone who has a link can sign as that recipient, so send each link only to its recipient. The signing service stores signer names, email addresses, IP addresses and the signed documents. Do not run it with real contracts on a public server without HTTPS and access controls.

## License

MIT
