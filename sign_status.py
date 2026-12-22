"""
sign_status.py  -  the "Status" section of the Signatures tab (Streamlit)

  Uses LLM?  NO     Uses RAG?  NO

What you see:
  * by default ONLY signed documents that you have not downloaded yet
  * after you download one, it DISAPPEARS from the list (the API remembers it in the database,
    so it stays gone after a refresh or restart)
  * "Show all requests" brings back everything: pending, signed and already-downloaded
  * "Clear list" hides all the currently listed signed documents without downloading them
"""
import requests
import streamlit as st


def _error(resp):
    try:
        return resp.json().get("detail", resp.text)
    except Exception:
        return resp.text


def _mark_downloaded(api_url, headers, tokens):
    for token in tokens:
        try:
            r = requests.post(f"{api_url}/sign/{token}/downloaded", headers=headers, timeout=15)
            if not r.ok:
                st.session_state.sg_mark_error = f"{r.status_code}: {r.text}"
        except requests.RequestException as e:
            st.session_state.sg_mark_error = str(e)


# Draws the Streamlit rows as one bordered table with a scrolling body
TABLE_CSS = """<style>
.st-key-sg_table {border:1px solid rgba(128,128,128,.4); border-radius:8px; gap:0;
                  max-height:520px; overflow:auto;}
.st-key-sg_table [data-testid="stHorizontalBlock"] {gap:0; flex-wrap:nowrap; min-width:900px;
                  border-bottom:1px solid rgba(128,128,128,.4);}
.st-key-sg_table [data-testid="stColumn"] {padding:6px 10px; min-width:0; overflow-wrap:anywhere;
                  border-right:1px solid rgba(128,128,128,.25);}
.st-key-sg_table [data-testid="stText"] div {white-space:normal;}
.st-key-sg_head {position:sticky; top:0; z-index:2; background:rgba(128,128,128,.25); backdrop-filter:blur(12px);}
</style>"""


def _delete_one(api_url, headers, token):
    try:
        resp = requests.delete(f"{api_url}/sign/{token}", headers=headers, timeout=15)
        if not resp.ok:
            st.session_state.sg_delete_error = _error(resp)
    except requests.RequestException as e:
        st.session_state.sg_delete_error = str(e)


def _delete_all(api_url, headers, tokens):
    for token in tokens:
        _delete_one(api_url, headers, token)


def _delete_table(api_url, headers, rows):
    """All requests, one row each, with a delete icon after the Downloaded column."""
    if "sg_delete_error" in st.session_state:
        st.error(f"Could not delete: {st.session_state.pop('sg_delete_error')}")
    removable = [r["token"] for r in rows]
    if removable:
        with st.popover(f"Delete all ({len(removable)})", icon=":material/delete_sweep:"):
            st.write("This permanently deletes these rows and cancels their pending links. "
                     "This includes signed documents you haven't downloaded.")
            st.button("Yes, delete them", key="sg_del_all", type="primary",
                      on_click=_delete_all, args=(api_url, headers, removable))
    widths = [3, 3, 1.1, 1.7, 1.6, 1.7, 0.8]
    st.markdown(TABLE_CSS, unsafe_allow_html=True)
    with st.container(key="sg_table"):
        with st.container(key="sg_head"):
            titles = ["File", "Email", "Status", "Signed at", "Signed by", "Downloaded", "Delete"]
            for col, title in zip(st.columns(widths), titles):
                col.markdown(f"**{title}**")
        for r in rows:
            cols = st.columns(widths, vertical_alignment="center")
            values = [r["filename"], r["email"], r["status"], (r["signed_at"] or "")[:16].replace("T", " "),
                      r["signer_name"] or "", (r.get("downloaded_at") or "")[:16].replace("T", " ")]
            for col, value in zip(cols, values):
                col.text(value)
            if r["status"] == "signed" and not r.get("downloaded_at"):
                with cols[6].popover("", icon=":material/delete:"):
                    st.write("Not downloaded yet. The signed copy will be lost.")
                    st.button("Delete anyway", key=f"sg_del_{r['token']}", type="primary",
                              on_click=_delete_one, args=(api_url, headers, r["token"]))
            else:
                cols[6].button("", icon=":material/delete:", key=f"sg_del_{r['token']}",
                               help="Delete permanently",
                               on_click=_delete_one, args=(api_url, headers, r["token"]))


def render_status(api_url, headers):
    st.subheader("Status")
    c1, c2 = st.columns([1, 3])
    c1.button("Refresh", key="sg_refresh")                 # any click reruns the page and reloads
    show_all = c2.checkbox("Show all requests (pending and already downloaded)", key="sg_show_all")
    if "sg_mark_error" in st.session_state:
        st.error(f"Could not mark as downloaded: {st.session_state.pop('sg_mark_error')}")
    try:
        reqs = requests.get(f"{api_url}/sign/requests", headers=headers, timeout=15)
    except requests.RequestException:
        st.caption("API not reachable.")
        return
    if not reqs.ok:
        st.warning(_error(reqs))
        return
    rows = reqs.json()
    if not rows:
        st.caption("Nothing sent yet.")
        return

    signed = [r for r in rows if r["status"] == "signed"]
    waiting = [r for r in signed if not r.get("downloaded_at")]

    if show_all:
        _delete_table(api_url, headers, rows)
        candidates = signed
    else:
        if not waiting:
            st.caption("No signed documents waiting to be downloaded.")
            return
        # st.dataframe([{"File": r["filename"], "Email": r["email"], "Signed at": r["signed_at"] or "",
        #                "Signed by": r["signer_name"] or ""} for r in waiting], width="stretch")
        candidates = waiting

    if not candidates:
        return
    pick = st.selectbox("Download signed copy", candidates, key="sg_pick",
                        format_func=lambda r: f"{r['email']} - {r['filename']} - {r['signed_at']}")
    got = requests.get(f"{api_url}/sign/{pick['token']}/signed", headers=headers, timeout=30)
    d1, d2 = st.columns([1, 1])
    if got.ok:
        d1.download_button("⬇️ Download signed PDF", got.content,
                           file_name=f"signed_{pick['filename']}", mime="application/pdf", key="sg_dl",
                           on_click=_mark_downloaded, args=(api_url, headers, [pick["token"]]))
    if not show_all and d2.button("Clear list (hide without downloading)", key="sg_clear"):
        _mark_downloaded(api_url, headers, [r["token"] for r in waiting])
        st.rerun()