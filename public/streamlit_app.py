"""The public page. Streamlit Community Cloud runs this file; see docs/PUBLISH.md."""
import os
import sys
from pathlib import Path

import streamlit as st
from streamlit.components.v1 import declare_component

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
st.set_page_config(page_title="إعلانات المنافسين", page_icon="🔎", layout="wide", initial_sidebar_state="collapsed")
from adintel import host   # noqa: E402  (the path above comes first)


@st.cache_resource(show_spinner=False)
def tool():
    return host.Hub(), declare_component("dayra", path=str(host.site(ROOT / "data/hosted-site")))


st.html("""<style>header[data-testid=stHeader],[data-testid=stToolbar],footer{display:none}
.stMainBlockContainer,[data-testid=stMainBlockContainer]{padding:0!important;max-width:none!important}
[data-testid=stVerticalBlock]{gap:0!important}iframe{height:100dvh!important;width:100%!important;display:block}
[data-testid=stMain]{overflow:hidden}</style>""")
if not os.environ.get("GEMINI_API_KEY"):
    st.warning("ناقص مفتاح Gemini في إعدادات الاستضافة (Secrets). من غيره التحليل مش هيشتغل.")
hub, page = tool()
ask = page(reply=st.session_state.get("reply"), share=st.query_params.get("r"), key="app", default=None)
if ask and ask.get("id") != st.session_state.get("last"):
    st.session_state.last, st.session_state.reply = ask["id"], hub.answer(ask)
    st.rerun()
