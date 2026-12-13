#
#
# import warnings
# import logging
#
# import streamlit as st
#
# import os
# from dotenv import load_dotenv
# from langchain_groq import ChatGroq
# from langchain_huggingface import HuggingFaceEmbeddings
# from langchain_text_splitters import RecursiveCharacterTextSplitter
# from langchain_community.document_loaders import PyPDFLoader
# from langchain_classic.indexes import VectorstoreIndexCreator
# from langchain_classic.chains import RetrievalQA
#
# from pdf_editor import extract_pages, get_edits_from_llm, apply_edits  # NEW
#
# load_dotenv()
#
# warnings.filterwarnings('ignore')
# logging.getLogger("transformers").setLevel(logging.ERROR)
#
# st.title("TextSwap AI")
#
# # NEW: choose between your existing chatbot and the editor
# mode = st.sidebar.radio("Mode", ["Edit PDF"])
#
#
# @st.cache_resource
# def get_vectorstore():
#     pdf_file = "./coverless_streganography.pdf"
#     loaders = [PyPDFLoader(pdf_file)]
#     index = VectorstoreIndexCreator(
#         embedding=HuggingFaceEmbeddings(model_name='all-MiniLM-L12-v2'),
#         text_splitter=RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
#     ).from_loaders(loaders)
#     return index.vectorstore
#
#
# if mode == "Edit PDF":
#     st.subheader("✏️ Edit your PDF")
#     file = st.file_uploader("Upload a PDF to edit", type="pdf")
#     instruction = st.text_input("What should I change?",
#                                 placeholder="Replace 'Acme' with 'Zenith'")
#
#     if file and instruction and st.button("Apply edit"):
#         try:
#             pdf_bytes = file.read()
#             with st.spinner("Asking the LLM..."):
#                 edits = get_edits_from_llm(extract_pages(pdf_bytes), instruction)
#             new_pdf, count = apply_edits(pdf_bytes, edits)
#             # save in session_state so it survives the rerun when Download is clicked
#             st.session_state.edit_result = (new_pdf, count, edits)
#         except Exception as e:
#             st.error(f"Edit failed: {e}")
#
#     if "edit_result" in st.session_state:
#         new_pdf, count, edits = st.session_state.edit_result
#         # st.write("Planned edits:", edits)
#         if count == 0:
#             st.warning("No matching text found.")
#         else:
#             st.success(f"Made {count} change(s).")
#             st.download_button("⬇️ Download edited PDF", new_pdf,
#                                file_name="edited.pdf", mime="application/pdf")

# import warnings
#
# import streamlit as st
# from dotenv import load_dotenv
#
# from pdf_editor import extract_pages, get_edits_from_llm, apply_edits
# from page_organizer import get_page_previews, get_operations_from_llm, apply_operations
#
# load_dotenv()
# warnings.filterwarnings("ignore")
#
# st.set_page_config(page_title="TextSwap AI", page_icon="✏️")
# st.title("TextSwap AI")
# st.caption("Edit text and reorder pages in your PDF using plain English")
#
# tab_edit, tab_pages = st.tabs(["✏️ Edit Text", "📄 Organize Pages"])
#
# # ---------------------------------------------------------------
# # TAB 1: replace text inside the PDF
# # ---------------------------------------------------------------
# with tab_edit:
#     file = st.file_uploader("Upload a PDF to edit", type="pdf", key="edit_pdf")
#     instruction = st.text_input(
#         "What should I replace?",
#         placeholder="Replace 99% with 100%",
#         key="edit_instruction",
#     )
#
#     if file and instruction and st.button("Apply edit", key="edit_btn"):
#         try:
#             pdf_bytes = file.read()
#             with st.spinner("Asking the LLM..."):
#                 edits = get_edits_from_llm(extract_pages(pdf_bytes), instruction)
#             new_pdf, count = apply_edits(pdf_bytes, edits)
#             st.session_state.edit_result = (new_pdf, count, edits)
#         except Exception as e:
#             st.error(f"Edit failed: {e}")
#
#     if "edit_result" in st.session_state:
#         new_pdf, count, edits = st.session_state.edit_result
#         if count == 0:
#             st.warning("No matching text found.")
#         else:
#             st.success(f"Made {count} change(s).")
#             st.download_button(
#                 "⬇️ Download edited PDF", new_pdf,
#                 file_name="edited.pdf", mime="application/pdf",
#                 key="edit_download",
#             )
#
# # ---------------------------------------------------------------
# # TAB 2: reorder / swap / delete / rotate pages
# # ---------------------------------------------------------------
# with tab_pages:
#     org_file = st.file_uploader("Upload a PDF to organize", type="pdf", key="org_pdf")
#     org_instruction = st.text_input(
#         "What should I do with the pages?",
#         placeholder="Swap page 1 and page 10",
#         key="org_instruction",
#     )
#
#     if org_file and org_instruction and st.button("Organize pages", key="org_btn"):
#         try:
#             pdf_bytes = org_file.read()
#             count, previews = get_page_previews(pdf_bytes)
#             with st.spinner("Asking the LLM..."):
#                 ops = get_operations_from_llm(previews, org_instruction)
#             if not ops:
#                 st.session_state.org_result = None
#                 st.warning("I couldn't understand that instruction. Try rephrasing it.")
#             else:
#                 new_pdf, new_order, log = apply_operations(pdf_bytes, ops)
#                 st.session_state.org_result = (new_pdf, new_order, log, count)
#         except Exception as e:
#             st.error(f"Organizing failed: {e}")
#
#     result = st.session_state.get("org_result")
#     if result:
#         new_pdf, new_order, log, count = result
#         st.success(f"Original {count} pages. New order (original page numbers): {new_order}")
#         for line in log:
#             st.write("•", line)
#         st.download_button(
#             "⬇️ Download organized PDF", new_pdf,
#             file_name="organized.pdf", mime="application/pdf",
#             key="org_download",
#         )


#
#
# import warnings
# import logging
#
# import streamlit as st
#
# import os
# from dotenv import load_dotenv
# from langchain_groq import ChatGroq
# from langchain_huggingface import HuggingFaceEmbeddings
# from langchain_text_splitters import RecursiveCharacterTextSplitter
# from langchain_community.document_loaders import PyPDFLoader
# from langchain_classic.indexes import VectorstoreIndexCreator
# from langchain_classic.chains import RetrievalQA
#
# from pdf_editor import extract_pages, get_edits_from_llm, apply_edits  # NEW
#
# load_dotenv()
#
# warnings.filterwarnings('ignore')
# logging.getLogger("transformers").setLevel(logging.ERROR)
#
# st.title("TextSwap AI")
#
# # NEW: choose between your existing chatbot and the editor
# mode = st.sidebar.radio("Mode", ["Edit PDF"])
#
#
# @st.cache_resource
# def get_vectorstore():
#     pdf_file = "./coverless_streganography.pdf"
#     loaders = [PyPDFLoader(pdf_file)]
#     index = VectorstoreIndexCreator(
#         embedding=HuggingFaceEmbeddings(model_name='all-MiniLM-L12-v2'),
#         text_splitter=RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=200)
#     ).from_loaders(loaders)
#     return index.vectorstore
#
#
# if mode == "Edit PDF":
#     st.subheader("✏️ Edit your PDF")
#     file = st.file_uploader("Upload a PDF to edit", type="pdf")
#     instruction = st.text_input("What should I change?",
#                                 placeholder="Replace 'Acme' with 'Zenith'")
#
#     if file and instruction and st.button("Apply edit"):
#         try:
#             pdf_bytes = file.read()
#             with st.spinner("Asking the LLM..."):
#                 edits = get_edits_from_llm(extract_pages(pdf_bytes), instruction)
#             new_pdf, count = apply_edits(pdf_bytes, edits)
#             # save in session_state so it survives the rerun when Download is clicked
#             st.session_state.edit_result = (new_pdf, count, edits)
#         except Exception as e:
#             st.error(f"Edit failed: {e}")
#
#     if "edit_result" in st.session_state:
#         new_pdf, count, edits = st.session_state.edit_result
#         # st.write("Planned edits:", edits)
#         if count == 0:
#             st.warning("No matching text found.")
#         else:
#             st.success(f"Made {count} change(s).")
#             st.download_button("⬇️ Download edited PDF", new_pdf,
#                                file_name="edited.pdf", mime="application/pdf")

import warnings

import streamlit as st
from dotenv import load_dotenv

from pdf_editor import extract_pages, get_edits_from_llm, apply_edits
from page_organizer import get_page_previews, get_operations_from_llm, apply_operations
from annotator import get_annotations_from_llm, apply_annotations, render_page

load_dotenv()
warnings.filterwarnings("ignore")

st.set_page_config(page_title="PDFCraft AI", page_icon="✏️")
st.title("PDFCraft AI")
st.caption("Edit text, reorder pages and annotate your PDF using plain English")

tab_edit, tab_pages, tab_annot = st.tabs(["✏️ Edit Text", "📄 Organize Pages", "🖍️ Annotate"])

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