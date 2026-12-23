import warnings
import requests
import streamlit as st
from dotenv import load_dotenv
import os
from pdf_editor import extract_pages, get_edits_from_llm, apply_edits
from page_organizer import get_page_previews, get_operations_from_llm, apply_operations
from annotator import get_annotations_from_llm, apply_annotations, render_page
import review_db
from annotator import render_page
from review_pipeline import review_contract
from study_annotator import COLOR_RGB
from study_pipeline import study_annotate
from pdf_agent import AgentState, get_agent_llm, run_agent
from sign_status import render_status
import fitz
import openpyxl
import re

load_dotenv()
warnings.filterwarnings("ignore")

st.set_page_config(page_title="PDFCraft AI", page_icon="✏️", layout="wide")
st.title("PDFCraft AI")
st.caption("Edit text, reorder pages and annotate your PDF using plain English")

tab_edit, tab_pages, tab_annot ,tab_review, tab_study,tab_agent,tab_sign= st.tabs(["✏️ Edit Text", "📄 Organize Pages", "🖍️ Annotate","📄 Review Document","📄 Study Summary","🤖 Agent","✍️ Signatures"])
SEVERITY_LABEL = {"high": "🔴 High", "medium": "🟠 Medium", "low": "🟡 Low", "benefit": "🟢 Benefit"}


def _preview(image):
    """Page preview, centred and using about 45% of the wide page."""
    _, middle, _ = st.columns([1, 1.6, 1])
    middle.image(image, width="stretch")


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
        _preview(render_page(result["pdf"], page_no))
        st.download_button("⬇️ Download reviewed PDF", result["pdf"],
                           file_name="reviewed.pdf", mime="application/pdf", key="rv_download")

    with st.expander("📚 Review history for this document"):
        for run in review_db.list_runs(result["document_id"]):
            st.write(f"Run #{run['id']} · {run['created_at']} · {run['task']} · "
                     f"{run['verified']}/{run['total']} verified")

def _chip(color_name, text):
    r, g, b = [int(c * 255) for c in COLOR_RGB[color_name]]
    return (f'<span style="background-color:rgb({r},{g},{b});color:#111;padding:2px 10px;'
            f'border-radius:10px;margin-right:6px">{text}</span>')

from pdf_sign_field import (POSITIONS, add_signature_fields, parse_pages, send_pdf_to_many)

API_URL = os.getenv("PDFCRAFT_API_URL", "http://localhost:8000").rstrip("/")
N8N_SEND_URL = os.getenv("N8N_SEND_WEBHOOK", "")      # e.g. http://localhost:5678/webhook/send-for-signature


def _headers():
    return {"x-api-key": os.getenv("PDFCRAFT_API_KEY", "")}


def _error(resp):
    try:
        return resp.json().get("detail", resp.text)
    except Exception:
        return resp.text


def _render_web_signing():
    st.info("Send a PDF for signature. Each recipient gets a private link, signs on a signature panel, "
            "and you download the signed copy here. Simple electronic signature, not a certified one.")

    # ---- recipients stored in the database
    with st.expander("Saved recipients"):
        c1, c2, c3 = st.columns([3, 2, 1])
        new_email = c1.text_input("Email(s), comma separated", key="sg_new_email")
        new_name = c2.text_input("Name (optional)", key="sg_new_name")
        if c3.button("Add", key="sg_add") and new_email.strip():
            try:
                r = requests.post(f"{API_URL}/sign/recipients", data={"email": new_email, "name": new_name},
                                  headers=_headers(), timeout=15)
                if r.ok:
                    st.success(f"Added {r.json()['added']}")
                else:
                    st.error(_error(r))
            except requests.RequestException as e:
                st.error(f"API not reachable: {e}")
        try:
            saved = requests.get(f"{API_URL}/sign/recipients", headers=_headers(), timeout=15)
            if saved.ok:
                st.dataframe(saved.json(), width="stretch")
        except requests.RequestException:
            st.caption("Start the API (uvicorn api:app --port 8000) to manage recipients.")

    # ---- send a document
    file = st.file_uploader("PDF to sign", type="pdf", key="sg_pdf")
    emails = st.text_input("Extra recipient emails (comma separated, optional)", key="sg_emails")
    use_db = st.checkbox("Include saved recipients", value=True, key="sg_use_db")
    extract = st.checkbox("Also use emails written inside the PDF", value=False, key="sg_extract")
    mode = st.radio("How to send", ["Create links here", "Send via n8n (emails the links)"],
                    key="sg_mode", horizontal=True)

    if file and st.button("Send for signature", key="sg_send"):
        data = file.read()
        try:
            if mode.startswith("Create"):
                r = requests.post(f"{API_URL}/sign/create", headers=_headers(), timeout=60,
                                  files={"file": (file.name, data, "application/pdf")},
                                  data={"emails": emails, "use_database": str(use_db).lower(),
                                        "extract_from_pdf": str(extract).lower()})
                if r.ok:
                    st.session_state.sg_links = r.json()["requests"]
                else:
                    st.session_state.sg_links = None
                    st.error(_error(r))
            else:
                if not N8N_SEND_URL:
                    st.error("Set N8N_SEND_WEBHOOK in .env to your n8n production webhook URL.")
                else:
                    r = requests.post(N8N_SEND_URL, files={"file": (file.name, data, "application/pdf")}, timeout=60,
                                      data={"emails": emails, "use_database": str(use_db).lower()})
                    if r.ok:
                        st.success("Sent to n8n. Check the n8n execution to confirm the emails went out.")
                    elif r.status_code == 404:
                        st.error("n8n returned 404. Open the workflow in n8n and switch it to Active, "
                                 "and check that the webhook path matches N8N_SEND_WEBHOOK.")
                    else:
                        st.error(f"n8n returned {r.status_code}")
        except requests.RequestException as e:
            st.error(f"Could not reach the service: {e}")

    links = st.session_state.get("sg_links")
    if links:
        st.success(f"Created {len(links)} signing link(s). Share each link only with its recipient.")
        st.dataframe([{"Email": x["email"], "Link": x["link"], "Expires": x["expires_at"]} for x in links],
                     width="stretch")


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


def _emails_from_excel(file):
    """Every email address found in any cell of any sheet."""
    wb = openpyxl.load_workbook(file, read_only=True, data_only=True)
    found = [e.lower() for ws in wb for row in ws.iter_rows(values_only=True)
             for cell in row if cell for e in EMAIL_RE.findall(str(cell))]
    return list(dict.fromkeys(found))


def _render_pdf_field():
    st.info("Adds a signature box inside the PDF on the page(s) you choose and emails the PDF. "
            "Recipients sign it in Adobe Acrobat / Reader and reply with the signed file.")
    file = st.file_uploader("PDF", type="pdf", key="pf_pdf")
    total = None
    if file:
        try:
            total = len(fitz.open(stream=file.getvalue(), filetype="pdf"))
            st.caption(f"This document has {total} page(s).")
        except Exception:
            st.error("Could not read this PDF.")
    c1, c2 = st.columns(2)
    pages_text = c1.text_input("Page(s) for the signature box", key="pf_pages",
                               placeholder="e.g. 3   or   1,3   or   2-4   or   all   (empty = last page)")
    position = c2.selectbox("Position on the page", list(POSITIONS), key="pf_position")
    label = st.text_input("Label above the box", value="Signature", key="pf_label")

    if file and total and st.button("Create signature box", key="pf_create"):
        try:
            pages = parse_pages(pages_text, total)
            out = add_signature_fields(file.getvalue(), pages, label, POSITIONS[position])
            st.session_state.sg_links = None          # drop links of the previous document
            st.session_state.pf_out = {"pdf": out, "pages": pages, "name": file.name}
        except ValueError as e:
            st.session_state.pf_out = None
            st.error(str(e))
        except Exception as e:
            st.session_state.pf_out = None
            st.error(f"Could not create the box: {e}")

    res = st.session_state.get("pf_out")
    if not res:
        return
    st.success(f"Signature box added on page(s) {res['pages']}.")
    pick = st.selectbox("Preview page", res["pages"], key="pf_preview")
    pix = fitz.open(stream=res["pdf"], filetype="pdf")[pick - 1].get_pixmap(dpi=110)
    _preview(pix.tobytes("png"))
    st.download_button("⬇️ Download PDF with signature box", res["pdf"], file_name=f"to_sign_{res['name']}",
                       mime="application/pdf", key="pf_download")

    st.subheader("Collect the signature on the web")
    st.caption("Recipients open a link, draw their signature, and it is placed inside your signature box "
               "automatically. You download the signed PDF from the Status table.")
    web_emails = st.text_input("Recipient email(s), comma separated", key="pf_web_emails")
    excel = st.file_uploader("Or upload an Excel file of emails", type="xlsx", key="pf_excel")
    if excel:
        try:
            listed = _emails_from_excel(excel)
            st.caption(f"{len(listed)} address(es) in the file: {', '.join(listed)}")
            web_emails = ", ".join([web_emails] + listed)
        except Exception as e:
            st.error(f"Could not read the Excel file: {e}")
    use_saved = st.checkbox("Also include saved recipients", value=False, key="pf_web_saved")
    w1, w2 = st.columns(2)
    if w1.button("Create signing links", key="pf_web_links"):
        try:
            r = requests.post(f"{API_URL}/sign/create", headers=_headers(), timeout=60,
                              files={"file": (res["name"], res["pdf"], "application/pdf")},
                              data={"emails": web_emails, "use_database": str(use_saved).lower(),
                                    "extract_from_pdf": "false"})
            if r.ok:
                st.session_state.sg_links = r.json()["requests"]
            else:
                st.session_state.sg_links = None
                st.error(_error(r))
        except requests.RequestException as e:
            st.error(f"Could not reach the API: {e}")
    if w2.button("Send", key="pf_web_n8n"):
        if not N8N_SEND_URL:
            st.error("Set N8N_SEND_WEBHOOK in .env to your n8n production webhook URL.")
        else:
            try:
                r = requests.post(N8N_SEND_URL, files={"file": (res["name"], res["pdf"], "application/pdf")}, timeout=180,
                                  data={"emails": web_emails, "use_database": str(use_saved).lower()})
                if r.ok:
                    st.success("Sent to n8n. Check the n8n execution to confirm the emails went out.")
                elif r.status_code == 404:
                    st.error("n8n returned 404. Switch the workflow to Active and check the webhook path.")
                else:
                    st.error(f"n8n returned {r.status_code}")
            except requests.RequestException as e:
                st.error(f"Could not reach n8n: {e}")
    links = st.session_state.get("sg_links")
    if links:
        st.success(f"Created {len(links)} signing link(s). Share each link only with its recipient.")
        st.dataframe([{"Email": x["email"], "Link": x["link"], "Expires": x["expires_at"]} for x in links],
                     width="stretch")
    st.divider()
    st.subheader("Or email the PDF itself to be signed in Acrobat")
    emails = st.text_input("Recipient email(s), comma separated", key="pf_emails")
    subject = st.text_input("Subject", value="Please sign this document", key="pf_subject")
    body = st.text_area("Message", value="Hello,\n\nPlease sign the attached PDF in the marked box "
                        "and reply with the signed file.", key="pf_body", height=100)
    if st.button("Send to recipients", key="pf_send"):
        addrs = list(dict.fromkeys(e.lower() for e in EMAIL_RE.findall(emails)))
        if not addrs:
            st.error("Enter at least one valid email address.")
            return
        try:
            results = send_pdf_to_many(res["pdf"], f"to_sign_{res['name']}", addrs, subject, body)
        except Exception as e:
            st.error(f"Email failed: {e}")
            return
        for to, err in results:
            if err:
                st.error(f"{to}: {err}")
            else:
                st.success(f"Sent to {to}")




def render_sign_tab():
    mode = st.radio("Signing method", ["Web signature panel (tracked)", "Signature box inside the PDF"],
                    key="sg_method", horizontal=True)
    if mode.startswith("Web"):
        _render_web_signing()
    else:
        _render_pdf_field()

    st.divider()
    render_status(API_URL, _headers())

def render_agent_tab():
    st.info("The agent decides which tools to use, step by step. Try a goal with two actions, e.g. "
            "'Highlight \"revenue\" in yellow and move the last page to the front'.")
    file = st.file_uploader("Upload a PDF", type="pdf", key="ag_pdf")
    goal = st.text_area("What should the agent do?", height=80, key="ag_goal",
                        placeholder="e.g. Rotate page 2 by 90 degrees and highlight 'atom' in yellow")
    allow_delete = st.checkbox("Allow the agent to delete pages", value=False, key="ag_delete")

    if file and goal.strip() and st.button("Run agent", key="ag_btn"):
        try:
            state = AgentState(file.read(), allow_delete=allow_delete)
            with st.spinner("The agent is working..."):
                result = run_agent(get_agent_llm(), state, goal)
            st.session_state.ag_result = {**result, "pdf": state.pdf}
        except Exception as e:
            st.session_state.ag_result = None
            st.error(f"Agent failed: {e}")

    res = st.session_state.get("ag_result")
    if not res:
        return

    (st.success if res["finished"] else st.warning)(res["answer"])
    st.caption(f"{res['steps']} step(s), {len(res['trace'])} tool call(s)")
    for t in res["trace"]:
        with st.expander(f"Step {t['step']}: {t['tool']}"):
            st.write("**Arguments**"); st.json(t["args"])
            st.write("**Result**"); st.write(t["result"])
    _preview(render_page(res["pdf"], 1))
    st.download_button("⬇️ Download result", res["pdf"], file_name="agent_result.pdf",
                       mime="application/pdf", key="ag_download")
def render_study_tab():
    file = st.file_uploader("Upload your study material (text-based PDF)", type="pdf", key="st_pdf")
    request = st.text_area(
        "What do you want to find?",
        placeholder="Topics need to be highlighted",
        key="st_request", height=80,
    )
    c1, c2 = st.columns(2)
    style_choice = c1.selectbox(
        "Annotation style",
        ["Auto (from my request)", "Highlight", "Underline", "Squiggly", "Strikeout",
         "Rectangle", "Circle", "Line", "Arrow", "Ink", "Note"],
        key="st_style",
        help="Auto lets you name a different style for each topic in your request.")
    shape_choice = c2.selectbox(
        "Ink shape (only used for Ink)",
        ["Auto", "Underline", "Circle", "Arrow", "Check", "Cross", "Scribble"], key="st_shape")
    strict = st.checkbox("Strict: only sentences that mention the topic", value=True, key="st_strict")
    add_comments = st.checkbox("Add the key point as a comment on each annotation", value=True, key="st_comments")
    style_override = None if style_choice.startswith("Auto") else style_choice.lower()
    shape_override = None if shape_choice == "Auto" else shape_choice.lower()

    if file and request.strip() and st.button("Annotate study material", key="st_btn"):
        try:
            with st.spinner("Searching your material and annotating (first run is slower)..."):
                st.session_state.st_result = study_annotate(file.read(), file.name, request, add_comments, style_override,
                                                      strict, shape_override)
        except Exception as e:
            st.session_state.st_result = None
            st.error(f"Annotation failed: {e}")

    result = st.session_state.get("st_result")
    if not result:
        return
    if "error" in result:
        st.warning(result["error"])
        return

    summary = result["summary"]
    st.markdown("**Topics found in your request**")
    st.markdown(" ".join(_chip(v["color"], f"{t} · {v['style']} ({v['count']})") for t, v in summary.items()),
                unsafe_allow_html=True)

    if result["stats"]["off_topic_removed"]:
        st.caption(f"{result['stats']['off_topic_removed']} sentence(s) were removed because they did not "
                   "mention the requested topic (strict mode).")
    missing = [t for t, v in summary.items() if v["count"] == 0]
    if missing:
        st.warning("Nothing about these topics was found in the PDF: " + ", ".join(missing))

    rows = [{"Topic": f["category"], "Page": f["page"], "Text": f["quote"], "Key point": f["comment"],
             "Verified": "✅" if f["verified"] else "❌"} for f in result["findings"]]
    st.dataframe(rows, width="stretch")

    marked_pages = sorted({f["page"] for f in result["findings"] if f["verified"]})
    if marked_pages:
        page_no = st.selectbox("Preview page", marked_pages, key="st_preview")
        _preview(render_page(result["pdf"], page_no))
        st.download_button("⬇️ Download annotated study material", result["pdf"],
                           file_name="study_annotated.pdf", mime="application/pdf", key="st_download")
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
            _preview(render_page(new_pdf, preview_page))
            st.download_button(
                "⬇️ Download annotated PDF", new_pdf,
                file_name="annotated.pdf", mime="application/pdf",
                key="an_download",
            )
with tab_review:
    render_contract_tab()

with tab_study:
    render_study_tab()

with tab_agent:
    render_agent_tab()

with tab_sign:
    render_sign_tab()