# PDFCraft AI - Edit and Organize PDFs with Plain English

A Streamlit app that lets you **edit text inside a PDF** and **reorganize its pages** by typing an instruction. A Groq LLM plans the change, and PyMuPDF applies it exactly, so the original look of your document is preserved.

> Try: `Replace 99% with 100%` | `Swap page 1 and page 10` | `Rotate page 3 by 90 degrees` | `Delete pages 4 and 5`

## Features

### Edit Text
- Replace text with a natural-language instruction
- Changes **only the words that differ**, leaving everything else untouched
- Keeps the original **font, font size and text color**
- Keeps the **background** (images and vector shapes), with no white patches
- Handles text that wraps across two lines

### Organize Pages
- **Swap** two pages
- **Rotate** one page or all pages (90, 180 or 270 degrees)
- **Delete** one or more pages
- **Move** a page to any position and **reverse** the page order
- Find pages by content, e.g. `Move the conclusion page to the end`
- Shows the new page order and a log of what was done

Both tools end with a one-click download of the new PDF.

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
├── chatUI.py           # Streamlit app (Edit Text + Organize Pages tabs)
├── pdf_editor.py       # LLM edit plan + text replacement logic
├── page_organizer.py   # LLM page plan + swap / rotate / delete logic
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

**Edit Text**
1. Open the *Edit Text* tab and upload a text-based PDF
2. Type an instruction, e.g. `Replace "Acme" with "Zenith"`
3. Click **Apply edit**, then download the edited PDF

**Organize Pages**
1. Open the *Organize Pages* tab and upload a PDF
2. Type an instruction, e.g. `Swap page 1 and page 10` or `Delete pages 4 and 5`
3. Click **Organize pages**, check the new order, then download the PDF

Page numbers start at 1, the same as in a PDF viewer.

## How It Works

The key design choice: **the LLM plans, the code executes.** The model never touches the PDF directly, which keeps results predictable.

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

## Known Limitations

- Works on **text-based PDFs** for text editing. Scanned PDFs need OCR first
- A much longer replacement can run past the page edge (no text reflow yet)
- If the original font lacks a needed character, the closest built-in font is used
- Finding pages by content works only when pages have extractable text
- LLM output can occasionally be wrong, so review the result before using it

## Roadmap

- [ ] OCR support for scanned PDFs
- [ ] Text reflow for longer replacements
- [ ] Page thumbnails with before/after preview
- [ ] Merge pages from multiple PDFs
- [ ] Undo and multi-step edit history

## Security Note

Never commit your `.env` file. Make sure `.env` is listed in `.gitignore`.

## License

MIT
