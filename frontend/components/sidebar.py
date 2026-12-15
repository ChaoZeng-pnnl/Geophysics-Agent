import base64
import uuid
from pathlib import Path

import streamlit as st

from components import chat_page, upload_panel
from components.theme import SIDEBAR_CSS

_EXPERTISE_LEVELS = ["Beginner", "Technical", "Expert"]
# These mirror the levels in the backend's system prompt
# (Agentic-systems/agents/geophysics_agent.py): the wording of the answer
# changes, the analysis behind it does not.
_EXPERTISE_CAPTIONS = [
    "Plain-language explanation, minimal jargon or maths.",
    "Methods, parameters and equations spelled out.",
    "Terse — assumes the background, skips the exposition.",
]
_ASSETS = Path(__file__).resolve().parents[1] / "assets"


def init_session_state() -> None:
    """Seed the conversation state the chat page and sidebar share."""
    if "thread_id" not in st.session_state:
        st.session_state.thread_id = uuid.uuid4().hex[:12]
    if "expertise_level" not in st.session_state:
        st.session_state.expertise_level = "Technical"
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "pending" not in st.session_state:
        st.session_state.pending = None
    if "pending_review_decisions" not in st.session_state:
        st.session_state.pending_review_decisions = None
    if "uploaded_digests" not in st.session_state:
        st.session_state.uploaded_digests = {}


def render_sidebar() -> None:
    st.markdown(SIDEBAR_CSS, unsafe_allow_html=True)

    with st.sidebar:
        st.markdown(
            "<div class='sb-brand'><div class='mark'>⚡</div>"
            "<div class='name'>SIP Agent</div></div>"
            "<div class='sb-tag'>Spectral Induced Polarization<br/>Scientific AI Assistant</div>",
            unsafe_allow_html=True,
        )
        st.markdown("---")

        if st.button("＋  New conversation", use_container_width=True):
            st.session_state.thread_id = uuid.uuid4().hex[:12]
            st.session_state.messages = []
            st.session_state.pending = None
            st.session_state.pending_review_decisions = None
            st.rerun()

        st.session_state.expertise_level = st.radio(
            "Response depth",
            _EXPERTISE_LEVELS,
            index=_EXPERTISE_LEVELS.index(st.session_state.expertise_level),
            captions=_EXPERTISE_CAPTIONS,
            help=(
                "Passed to the agent as expertise_level. It changes how the "
                "answer is written, not what the agent does: the same tools "
                "run and the same numbers come back at every level."
            ),
        )

        st.markdown("---")

        # The form itself opens in a dialog: a time series is dozens of files,
        # and a 21rem column is no place to confirm a batch. What stays here is
        # the queue, so uploads in flight remain visible with the dialog closed.
        if upload_panel.uploads_available():
            if st.button("⬆  Upload data", use_container_width=True):
                upload_panel.open_dialog()
        upload_panel.render_status()
        st.markdown("---")

        turns = sum(1 for m in st.session_state.messages if m["role"] == "user")
        review_items = chat_page.latest_review_items(st.session_state.messages)
        open_high = sum(
            1 for i in review_items if i.get("status") == "open" and i.get("severity") == "high"
        )
        open_total = sum(1 for i in review_items if i.get("status") == "open")
        review_line = ""
        if open_total:
            dot = "down" if open_high else "up"
            review_line = (
                f"<div class='sb-status'><span class='dot {dot}'></span>"
                f"{open_total} review item(s) open"
                f"{f' ({open_high} high)' if open_high else ''}</div>"
            )
        # Backend health, thread and depth live in the header context bar now;
        # what remains here is the shape of the conversation, not its status.
        st.markdown(
            f"<div class='sb-status'>Turns <code>{turns}</code></div>"
            f"{review_line}"
            f"<div class='sb-status'>API <code>{_short_url()}</code></div>",
            unsafe_allow_html=True,
        )

        _render_footer_logos()


_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".svg": "image/svg+xml"}


def _data_uri(name: str) -> str | None:
    """Inline an asset as a data URI, or None when it is missing."""
    path = _ASSETS / name
    if not path.exists():
        return None
    mime = _MIME.get(path.suffix.lower())
    if mime is None:
        raise ValueError(f"Unsupported logo format for asset {name!r}")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _render_footer_logos() -> None:
    """Sponsor lockup: PNNL over the DOE Office of Environmental Management."""
    pnnl = _data_uri("PNNL_logo.png")
    doe = _data_uri("DOE-EM-logo.jpg")
    if not pnnl and not doe:
        return

    blocks = []
    if pnnl:
        blocks.append(
            "<div class='label'>Developed by</div>"
            f"<img class='pnnl' src='{pnnl}' alt='Pacific Northwest National Laboratory' />"
        )
    if pnnl and doe:
        blocks.append("<hr class='rule' />")
    if doe:
        blocks.append(
            "<div class='label'>Supported by</div>"
            f"<img class='doe' src='{doe}' "
            "alt='U.S. Department of Energy, Office of Environmental Management' />"
        )

    st.markdown(
        f"<div class='sidebar-footer'><div class='plaque'>{''.join(blocks)}</div></div>",
        unsafe_allow_html=True,
    )


def _short_url() -> str:
    from config import API_BASE_URL

    url = API_BASE_URL
    return url if len(url) <= 30 else url[:27] + "..."
