"""
SIP Agent frontend — a chat interface over the Geophysics Agent backend.

The backend (Agentic-systems) is a conversational LangGraph agent exposing a
single POST /agent/query endpoint. It answers in free text and may attach
literature citations, generated plots, and the raw output of the MCP tools it
called (characterization, modeling, RAG).

Launch:
    # Backend first, from Agentic-systems/:
    bash run_server.sh                       # serves on :8200

    # Then, from frontend/:
    bash run.sh                              # serves on :8501
"""

import streamlit as st

from components import chat_page
from components.sidebar import init_session_state, render_sidebar
from components.theme import GLOBAL_CSS, header_html
from services.api_client import health

st.set_page_config(
    page_title="SIP Agent",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Session state first: the header reports on it.
init_session_state()

st.markdown(
    GLOBAL_CSS
    + header_html(
        backend_up=health(),
        thread_id=st.session_state.thread_id,
        expertise_level=st.session_state.expertise_level,
    ),
    unsafe_allow_html=True,
)

render_sidebar()
chat_page.render()
