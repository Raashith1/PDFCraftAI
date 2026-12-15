

import warnings

import streamlit as st
from dotenv import load_dotenv

from pdf_editor import extract_pages, get_edits_from_llm, apply_edits
from page_organizer import get_page_previews, get_operations_from_llm, apply_operations
from annotator import get_annotations_from_llm, apply_annotations, render_page
import review_db
from annotator import render_page
from review_pipeline import review_contract

load_dotenv()
warnings.filterwarnings("ignore")

st.set_page_config(page_title="PDFCraft AI", page_icon="✏️")
st.title("PDFCraft AI")
st.caption("Edit text, reorder pages and annotate your PDF using plain English")

tab_edit, tab_pages, tab_annot ,tab_review= st.tabs(["✏️ Edit Text", "📄 Organize Pages", "🖍️ Annotate","📄 Review Document"])
SEVERITY_LABEL = {"high": "🔴 High", "medium": "🟠 Medium", "low": "🟡 Low", "benefit": "🟢 Benefit"}


def render_contract_tab():
    st.info("AI-assisted review to help you spot points to check. "
            "It is **not legal advice**. Always have important contracts reviewed by a professional.")

    file = st.file_uploader("Upload a contract (text-based PDF)", type="pdf", key="rv_pdf")
    focus = st.text_input(
        "Focus on one topic (optional). Leave empty for a full review.",
        placeholder="e.g. Termination and Resignation",
        key="rv_focus",
    )

    if file and st.button("Review contract", key="rv_btn"):
        try:
            with st.spinner("Indexing, searching and reviewing (first run is slower)..."):
                st.session_state.rv_result = review_contract(file.read(), file.name, focus)
        except Exception as e:
            st.session_state.rv_result = None
            st.error(f"Review failed: {e}")

    result = st.session_state.get("rv_result")
    if not result:
        return
    if "error" in result:
        st.warning(result["error"])
        return

    s = result["stats"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Findings proposed", s["proposed"])
    c2.metric("Verified in PDF", s["verified"])
    c3.metric("Passages searched", s["passages_used"])
    if s["proposed"] > s["verified"]:
        st.caption(f"{s['proposed'] - s['verified']} finding(s) were dropped because their quote "
                   "could not be found in the PDF (possible AI mistake).")

    rows = [{"Page": f["page"], "Severity": SEVERITY_LABEL.get(f["severity"], f["severity"]),
             "Category": f["category"], "Comment": f["comment"], "Quote": f["quote"],
             "Verified": "✅" if f["verified"] else "❌"} for f in result["findings"]]
    st.dataframe(rows, use_container_width=True)

    pages_with_marks = sorted({f["page"] for f in result["findings"] if f["verified"]})
    if pages_with_marks:
        page_no = st.selectbox("Preview page", pages_with_marks, key="rv_preview")
        st.image(render_page(result["pdf"], page_no), use_container_width=True)
        st.download_button("⬇️ Download reviewed PDF", result["pdf"],
                           file_name="reviewed.pdf", mime="application/pdf", key="rv_download")

    with st.expander("📚 Review history for this document"):
        for run in review_db.list_runs(result["document_id"]):
            st.write(f"Run #{run['id']} · {run['created_at']} · {run['task']} · "
                     f"{run['verified']}/{run['total']} verified")
# ---------------------------------------------------------------
# TAB 1: replace text inside the PDF
# ---------------------------------------------------------------
with tab_edit:
    file = st.file_uploader("Upload a PDF to edit", type="pdf", key="edit_pdf")
    instruction = st.text_input(
        "What should I replace?",
        placeholder="Replace original text with modified text",
        key="edit_instruction",
    )

    if file and instruction and st.button("Apply edit", key="edit_btn"):
        try:
            pdf_bytes = file.read()
            with st.spinner("Asking the LLM..."):
                edits = get_edits_from_llm(extract_pages(pdf_bytes), instruction)
            new_pdf, count = apply_edits(pdf_bytes, edits)
            st.session_state.edit_result = (new_pdf, count, edits)
        except Exception as e:
            st.error(f"Edit failed: {e}")

    if "edit_result" in st.session_state:
        new_pdf, count, edits = st.session_state.edit_result
        if count == 0:
            st.warning("No matching text found.")
        else:
            st.success(f"Made {count} change(s).")
            st.download_button(
                "⬇️ Download edited PDF", new_pdf,
                file_name="edited.pdf", mime="application/pdf",
                key="edit_download",
            )

# ---------------------------------------------------------------
# TAB 2: reorder / swap / delete / rotate pages
# ---------------------------------------------------------------
with tab_pages:
    org_file = st.file_uploader("Upload a PDF to organize", type="pdf", key="org_pdf")
    org_instruction = st.text_input(
        "What should I do with the pages?",
        placeholder="Swap / Rotate / Delete pages",
        key="org_instruction",
    )

    if org_file and org_instruction and st.button("Organize pages", key="org_btn"):
        try:
            pdf_bytes = org_file.read()
            count, previews = get_page_previews(pdf_bytes)
            with st.spinner("Asking the LLM..."):
                ops = get_operations_from_llm(previews, org_instruction)
            if not ops:
                st.session_state.org_result = None
                st.warning("I couldn't understand that instruction. Try rephrasing it.")
            else:
                new_pdf, new_order, log = apply_operations(pdf_bytes, ops)
                st.session_state.org_result = (new_pdf, new_order, log, count)
        except Exception as e:
            st.error(f"Organizing failed: {e}")

    result = st.session_state.get("org_result")
    if result:
        new_pdf, new_order, log, count = result
        st.success(f"Original {count} pages. New order (original page numbers): {new_order}")
        for line in log:
            st.write("•", line)
        st.download_button(
            "⬇️ Download organized PDF", new_pdf,
            file_name="organized.pdf", mime="application/pdf",
            key="org_download",
        )

# ---------------------------------------------------------------
# TAB 3: annotations (highlight, ink, rectangle, stamp, notes...)
# ---------------------------------------------------------------
with tab_annot:
    an_file = st.file_uploader("Upload a PDF to annotate", type="pdf", key="an_pdf")
    an_instruction = st.text_input(
        "What annotations should I add?",
        placeholder='Annotation name "text"(option) in color on page 1',
        key="an_instruction",
    )

    if an_file and an_instruction and st.button("Add annotations", key="an_btn"):
        try:
            pdf_bytes = an_file.read()
            with st.spinner("Asking the LLM..."):
                ops = get_annotations_from_llm(extract_pages(pdf_bytes), an_instruction)
            if not ops:
                st.session_state.an_result = None
                st.warning("I couldn't understand that instruction. Try rephrasing it.")
            else:
                new_pdf, total, log, touched = apply_annotations(pdf_bytes, ops)
                st.session_state.an_result = (new_pdf, total, log, touched)
        except Exception as e:
            st.error(f"Annotation failed: {e}")

    an_result = st.session_state.get("an_result")
    if an_result:
        new_pdf, total, log, touched = an_result
        if total == 0:
            st.warning("No annotations were added.")
        else:
            st.success(f"Added {total} annotation(s) on page(s) {touched}.")
        for line in log:
            st.write("•", line)
        if total:
            preview_page = st.selectbox("Preview page", touched, key="an_preview")
            st.image(render_page(new_pdf, preview_page), use_container_width=True)
            st.download_button(
                "⬇️ Download annotated PDF", new_pdf,
                file_name="annotated.pdf", mime="application/pdf",
                key="an_download",
            )
with tab_review:
    render_contract_tab()

