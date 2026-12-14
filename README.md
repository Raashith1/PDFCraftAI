# PDFCraft AI - Edit, Organize and Annotate PDFs with Plain English

A Streamlit app that lets you **edit text**, **reorganize pages** and **add annotations** to a PDF by typing an instruction. A Groq LLM plans the change, and PyMuPDF applies it exactly, so the original look of your document is preserved.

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

Every tool ends with a one-click download of the new PDF.

## Tech Stack

| Area | Tools |
|---|---|
| UI | Streamlit |
| LLM | Groq (`openai/gpt-oss-120b`) via `langchain-groq` |
| PDF processing | PyMuPDF (`fitz`) |
| Config | python-dotenv |

## Project Structure

```
pdfcraft-ai/
├── chatUI.py           # Streamlit app (Edit Text, Organize Pages, Annotate tabs)
├── pdf_editor.py       # LLM edit plan + text replacement logic
├── page_organizer.py   # LLM page plan + swap / rotate / delete logic
├── annotator.py        # LLM annotation plan + annotation drawing logic
├── requirements.txt
├── .env                # your API key (NOT committed)
└── README.md
```

## Setup

1. **Clone the repo**
   ```bash
   git clone https://github.com/<your-username>/pdfcraft-ai.git
   cd pdfcraft-ai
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
   ```

4. **Add your Groq API key**

   Create a `.env` file in the project folder:
   ```
   GROQ_API_KEY=your_key_here
   ```
   Get a free key at [console.groq.com](https://console.groq.com).

5. **Run the app**
   ```bash
   streamlit run chatUI.py
   ```

## How to Use

1. Pick a tab: **Edit Text**, **Organize Pages** or **Annotate**
2. Upload a PDF
3. Type an instruction in plain English
4. Click the action button, review the result, and download the new PDF

Page numbers start at 1, the same as in a PDF viewer.

## How It Works

The key design choice: **the LLM plans, the code executes.** The model never touches the PDF directly. It only returns structured JSON, which the code validates and applies. A bad instruction is skipped and logged instead of silently damaging the document.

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

## Known Limitations

- Text editing and text-anchored annotations need **text-based PDFs**. Scanned PDFs need OCR first
- A much longer replacement can run past the page edge (no text reflow yet)
- If the original font lacks a needed character, the closest built-in font is used
- Text must match the PDF exactly for highlight, underline and strikeout
- A rectangle or circle around text that wraps across lines is drawn once per line
- Without a position, line and shape annotations are placed at the center of the page
- LLM output can occasionally be wrong, so review the result before using it

## Roadmap

- [ ] OCR support for scanned PDFs
- [ ] Text reflow for longer replacements
- [ ] Page thumbnails with before/after preview
- [ ] Merge pages from multiple PDFs
- [ ] Remove-all-annotations button and edit history

## Security Note

Never commit your `.env` file. Make sure `.env` is listed in `.gitignore`.

## License

MIT
