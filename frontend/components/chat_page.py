"""
Chat page — the single view onto the Geophysics SIP Agent.

Renders one conversation thread. Each assistant turn may carry, in addition to
its text: literature citations from the RAG tool, images produced by the
visualization sandbox, and the raw output of any MCP tool the agent called.

Messages are rendered as cards rather than Streamlit's stock chat bubbles so
that sender identity, citations and figures read as one designed surface; the
styles all live in components/theme.py.

The reply body is the exception to the hand-built HTML: it goes through
st.markdown so Streamlit's own KaTeX pass typesets the equations the agent
writes at Technical and Expert depth. The card chrome around it is CSS on a
keyed container instead.
"""
from __future__ import annotations

import base64
import re
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from html import escape
from typing import Any, Dict, List, Optional, Tuple

import markdown as md
import streamlit as st

from errors import get_user_error_message
from services.api_client import (
    AgentError,
    AgentUnreachable,
    progress,
    query_agent,
)

# One worker is enough: a Streamlit session runs one turn at a time, and the
# thread exists only so this script can keep polling for progress while the
# request is in flight.
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="sip-turn")

# What the agent can actually do, grouped by the three pillars and written from
# the deployed tool inventory (rag-tool, Characterization-tool, Modeling-tool)
# rather than from ambition — every line below is a tool the agent can call.
_CAPABILITIES = [
    (
        "Literature",
        "Search the geophysics corpus",
        [
            "Keyword, semantic and hybrid search over the indexed corpus",
            "Answers carry citations — author, year, journal, page and DOI",
            "Figures and tables pulled from the cited papers, tagged to their source",
        ],
    ),
    (
        "Measured data",
        "Process SIP spectra",
        [
            "List ingested series and runs, with acquisition conditions",
            "Kramers-Kronig consistency check before anything is fitted",
            "Cole-Cole fits: fixed order, BIC-selected order, Pelton, Havriliak-Negami",
            "Scalar spectral features, and geochemical monitoring time series",
        ],
    ),
    (
        "Mechanism",
        "Model the geochemistry and pore space",
        [
            "PHREEQC speciation, saturation indices and equilibrium precipitation",
            "OpenPNM pore networks — geometry, and τ and chargeability from pore size and EDL physics",
            "How pore-wall coating by a mineral changes the SIP response",
            "Forward coupling: precipitation (mol/L) → predicted shift in τ and m",
        ],
    ),
]

_MD_EXTENSIONS = ["extra", "sane_lists", "nl2br"]


# --------------------------------------------------------------------------
# Message rendering
# --------------------------------------------------------------------------
def _render_user(text: str) -> None:
    st.markdown(
        f"<div class='msg-user'><div class='bubble'>{escape(str(text))}</div></div>",
        unsafe_allow_html=True,
    )


# LaTeX delimiters the model uses interchangeably. Streamlit's markdown only
# recognises the dollar forms, so \(..\) and \[..\] are rewritten before it
# sees them. Fenced code is left alone — a backslash-paren inside a code block
# is code, not maths.
_INLINE_MATH = re.compile(r"\\\((.+?)\\\)", re.DOTALL)
_DISPLAY_MATH = re.compile(r"\\\[(.+?)\\\]", re.DOTALL)
_FENCE = re.compile(r"(```.*?```|~~~.*?~~~)", re.DOTALL)


def normalise_math(text: str) -> str:
    """Rewrite \\(..\\) and \\[..\\] as $..$ and $$..$$, outside fenced code."""
    parts = _FENCE.split(str(text))
    for i, part in enumerate(parts):
        if _FENCE.fullmatch(part):
            continue
        part = _DISPLAY_MATH.sub(lambda m: f"$$\n{m.group(1).strip()}\n$$", part)
        parts[i] = _INLINE_MATH.sub(lambda m: f"${m.group(1).strip()}$", part)
    return "".join(parts)


def _render_agent_card(text: str, key: str) -> None:
    """The reply body, rendered natively so equations are typeset.

    Everything visual — the card, its blue rule, the ⚡ avatar hanging off the
    left edge — is CSS keyed on the container (see theme.py), because the body
    is Streamlit's markdown output rather than a string we control.
    """
    with st.container(key=f"agentcard_{key}"):
        st.html("<div class='who'>SIP Agent</div>")
        st.markdown(normalise_math(text))


def _render_error_card(title: str, message: str) -> None:
    st.markdown(
        "<div class='msg-error'>"
        "<div class='avatar'>⚠️</div>"
        "<div class='card'>"
        f"<div class='who'>{escape(title)}</div>"
        f"<div class='body'>{escape(message)}</div>"
        "</div></div>",
        unsafe_allow_html=True,
    )


def _render_agent_error(exc: Exception) -> None:
    """Render a backend failure in the same visual language as a reply."""
    if isinstance(exc, AgentError):
        info = get_user_error_message(
            error_code=exc.error,
            raw_message=exc.message,
            details=str(exc.details) if exc.details else None,
        )
    else:
        info = get_user_error_message(
            error_code="connection_error", raw_message=str(exc)
        )
    _render_error_card(info["title"], info["message"])
    if info.get("raw_message") or info.get("details"):
        with st.expander("Technical details"):
            if info.get("raw_message"):
                st.text(info["raw_message"])
            if info.get("details"):
                st.code(str(info["details"])[:4000], language=None)


# --------------------------------------------------------------------------
# Attachments: figures, citations, links, tool calls
# --------------------------------------------------------------------------
def _figures_html(images: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for img in images:
        title = escape(str(img.get("title") or ""))
        title_html = f"<div class='fig-title'>{title}</div>" if title else ""
        img_id = escape(str(img.get("id") or "figure"))

        data_b64 = img.get("data_base64")
        mime = img.get("mime_type") or "image/png"
        if data_b64:
            try:
                raw = base64.b64decode(data_b64, validate=True)
            except (ValueError, TypeError):
                parts.append(
                    f"<div class='fig'>⚠ Could not decode figure '{img_id}'.</div>"
                )
                continue
            if mime == "image/svg+xml":
                parts.append(
                    f"<div class='fig'>{title_html}{raw.decode('utf-8', 'replace')}</div>"
                )
            else:
                safe_b64 = base64.b64encode(raw).decode()
                parts.append(
                    f"<div class='fig'>{title_html}"
                    f"<img src='data:{escape(mime)};base64,{safe_b64}' alt='{img_id}' />"
                    "</div>"
                )
            continue

        url = img.get("url")
        if url:
            parts.append(
                f"<div class='fig'>{title_html}"
                f"<img src='{escape(str(url))}' alt='{img_id}' /></div>"
            )
            continue

        if img.get("html"):
            parts.append(f"<div class='fig'>{title_html}{img['html']}</div>")

    return "".join(parts)


_EXTENSION = {"image/png": "png", "image/jpeg": "jpg", "image/svg+xml": "svg"}


def _decode_image(img: Dict[str, Any]) -> Tuple[Optional[bytes], str]:
    """Return the figure's bytes and mime type, or (None, mime) if it has none."""
    mime = str(img.get("mime_type") or "image/png")
    data_b64 = img.get("data_base64")
    if not data_b64:
        return None, mime
    try:
        return base64.b64decode(data_b64, validate=True), mime
    except (ValueError, TypeError):
        return None, mime


@st.dialog("Figure", width="large")
def _figure_dialog(title: str, raw: Optional[bytes], mime: str, url: str) -> None:
    """Show one figure at dialog width — the way out of the 960px measure."""
    if title:
        st.markdown(f"**{title}**")
    if raw is not None and mime == "image/svg+xml":
        st.html(raw.decode("utf-8", "replace"))
    elif raw is not None:
        st.image(raw, width="stretch")
    elif url:
        st.image(url, width="stretch")
    else:
        st.caption("This figure carries no image data to enlarge.")


def _render_agent_figures(images: List[Dict[str, Any]], key: str) -> None:
    """Plots the agent produced, treated as results rather than decoration.

    Each gets a numbered caption, a frame, and two ways to leave the page: an
    enlarged view for reading a spectrum, and a download for putting it in a
    report. Figures from the literature keep their compact strip (_evidence_html)
    — they are supporting material, not this turn's finding.
    """
    for i, img in enumerate(images, start=1):
        raw, mime = _decode_image(img)
        url = str(img.get("url") or "")
        title = str(img.get("title") or "")
        img_id = str(img.get("id") or f"figure_{i}")

        with st.container(key=f"figure_{key}_{i}"):
            if raw is not None and mime == "image/svg+xml":
                st.html(raw.decode("utf-8", "replace"))
            elif raw is not None:
                st.image(raw, width="stretch")
            elif url:
                st.image(url, width="stretch")
            elif img.get("html"):
                st.html(str(img["html"]))
            else:
                st.html(
                    f"<div class='fig-caption'>⚠ Could not decode figure "
                    f"'{escape(img_id)}'.</div>"
                )

            caption = f"<b>Figure {i}</b>" + (f" — {escape(title)}" if title else "")
            st.html(f"<div class='fig-caption'>{caption}</div>")

            has_image = raw is not None or bool(url)
            if not has_image:
                continue
            left, right, _ = st.columns([1, 1, 3])
            if left.button("Enlarge", key=f"enlarge_{key}_{i}", use_container_width=True):
                _figure_dialog(title, raw, mime, url)
            if raw is not None:
                right.download_button(
                    "Download",
                    data=raw,
                    file_name=f"{img_id}.{_EXTENSION.get(mime, 'png')}",
                    mime=mime,
                    key=f"download_{key}_{i}",
                    use_container_width=True,
                )
            elif url:
                right.link_button("Open", url, use_container_width=True)


def _page_range(c: Dict[str, Any]) -> str:
    start, end = c.get("page_start"), c.get("page_end")
    if start and end and start != end:
        return f"pp. {start}–{end}"
    if start:
        return f"p. {start}"
    return ""


def _citations_html(citations: List[Dict[str, Any]]) -> str:
    cards: List[str] = []
    for i, c in enumerate(citations, start=1):
        tag = c.get("tag_number") or i
        title = escape(
            str(c.get("title") or c.get("document_id") or c.get("chunk_id") or "Untitled")
        )

        meta: List[str] = []
        authors = c.get("authors")
        year = c.get("publish_year")
        if authors or year:
            meta.append(escape(f"{authors or 'Unknown authors'} · {year or 'n.d.'}"))
        if c.get("journal"):
            meta.append(f"<em>{escape(str(c['journal']))}</em>")
        pages = _page_range(c)
        if pages:
            meta.append(pages)
        score = c.get("score")
        if isinstance(score, (int, float)):
            meta.append(f"score {score:.3f}")

        doi = c.get("doi")
        if doi:
            href = doi if str(doi).startswith("http") else f"https://doi.org/{doi}"
            meta.append(
                f"<a href='{escape(href)}' target='_blank' rel='noopener noreferrer'>"
                f"{escape(str(doi))}</a>"
            )

        excerpt = str(c.get("full_text") or "").strip()
        body = ""
        if excerpt:
            clipped = excerpt[:700] + ("…" if len(excerpt) > 700 else "")
            body = f"<div class='cite-body'>{escape(clipped)}</div>"

        # Flag the chunk kind so References agrees with the evidence strip.
        kind = {"figure": "Figure", "table": "Table"}.get(c.get("chunk_type", ""))
        pill = (
            f"<span class='ev-kind ev-kind-{kind.lower()}'>{kind}</span>" if kind else ""
        )

        cards.append(
            f"<details><summary>[{tag}] {title} {pill}</summary>"
            f"<div class='cite-meta'>{' · '.join(meta)}</div>{body}</details>"
        )

    return (
        f"<details open><summary>References ({len(citations)})</summary>"
        f"<div style='margin-top:8px;'>{''.join(cards)}</div></details>"
    )


def _links_html(links: List[Dict[str, Any]]) -> str:
    chips = [
        f"<a class='chip' href='{escape(str(l['url']))}' target='_blank' "
        f"rel='noopener noreferrer'>{escape(str(l.get('title') or l['url']))}</a>"
        for l in links
        if l.get("url")
    ]
    return f"<div class='chips'>{''.join(chips)}</div>" if chips else ""


def _split_visuals(
    images: List[Dict[str, Any]]
) -> tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Separate the agent's own visuals from figures/tables of cited sources.

    The backend stamps source_chunk_id on anything it pulled from the corpus
    assets bucket; everything else came out of the visualization sandbox.
    """
    agent_visuals, cited = [], []
    for img in images:
        (cited if img.get("source_chunk_id") else agent_visuals).append(img)
    return agent_visuals, cited


def _evidence_html(
    images: List[Dict[str, Any]], citations: List[Dict[str, Any]]
) -> str:
    """Render figures and tables retrieved from the literature, tagged to their source."""
    if not images:
        return ""

    by_chunk = {c.get("chunk_id"): c for c in citations if c.get("chunk_id")}

    cards: List[str] = []
    for img in images:
        source = by_chunk.get(img.get("source_chunk_id"), {})
        is_table = (img.get("mime_type") or "") == "text/html"
        kind = "Table" if is_table else "Figure"

        meta: List[str] = []
        tag = source.get("tag_number")
        if tag:
            meta.append(f"<span class='ev-tag'>[{int(tag)}]</span>")
        meta.append(f"<span class='ev-kind ev-kind-{kind.lower()}'>{kind}</span>")

        attribution = " · ".join(
            str(v)
            for v in (source.get("authors"), source.get("publish_year") or None)
            if v
        )
        if attribution:
            meta.append(f"<span class='ev-src'>{escape(attribution)}</span>")

        url = img.get("url")
        if url:
            meta.append(
                f"<a class='ev-link' href='{escape(str(url))}' target='_blank' "
                "rel='noopener noreferrer'>view source</a>"
            )

        cards.append(
            f"<div class='ev-card'><div class='ev-meta'>{''.join(meta)}</div>"
            f"{_figures_html([img])}</div>"
        )

    return (
        "<div class='evidence'>"
        "<div class='evidence-head'>Figures &amp; tables from the literature</div>"
        f"{''.join(cards)}</div>"
    )


def _render_tool_results(results: List[Dict[str, Any]]) -> None:
    """Tool output stays in a Streamlit expander — st.json beats hand-rolled HTML."""
    if not results:
        return
    with st.expander(f"Tool calls ({len(results)})", expanded=False):
        for r in results:
            label = r.get("tool_title") or r.get("tool_name", "tool")
            st.markdown(f"**{label}** &nbsp;`{r.get('tool_name', '')}`")
            if r.get("tool_description"):
                st.caption(r["tool_description"])
            output = r.get("output")
            if isinstance(output, (dict, list)):
                st.json(output, expanded=False)
            elif output is not None:
                st.code(str(output)[:4000])
            st.divider()


_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_SEVERITY_LABEL = {"high": "High", "medium": "Medium", "low": "Low"}


def latest_review_items(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The most recent reply carries the whole thread's review items (see
    utilities.review_store on the backend — it returns the running list, not
    just this turn's), so the last assistant message already has the current
    state. Older messages are not consulted: they would only ever be a subset.
    """
    for msg in reversed(messages):
        if msg["role"] == "assistant":
            return msg["reply"].get("review_items") or []
    return []


def _subject_text(subject: Dict[str, Any]) -> str:
    parts = [p for p in (subject.get("series"), subject.get("run_id")) if p]
    return " / ".join(parts)


def _review_item_html(item: Dict[str, Any]) -> str:
    severity = item.get("severity", "low")
    decided = item.get("status") != "open"
    css = f"review-item review-item-{severity}" + (" review-item-decided" if decided else "")

    badges = [f"<span class='review-badge review-badge-{severity}'>{_SEVERITY_LABEL.get(severity, severity)}</span>"]
    if decided:
        badges.append(f"<span class='review-badge review-badge-status'>{escape(item['status'])}</span>")

    subject = _subject_text(item.get("subject") or {})
    decision = ""
    if decided and (item.get("reviewer") or item.get("justification")):
        who = escape(item.get("reviewer") or "reviewer")
        why = f" — {escape(item['justification'])}" if item.get("justification") else ""
        decision = f"<div class='review-decision'>{item['status'].capitalize()} by {who}{why}</div>"

    suggested = item.get("suggested_action")
    suggested_html = f"<div class='review-suggested'>Suggested: {escape(suggested)}</div>" if suggested else ""

    return (
        f"<div class='{css}'>"
        f"<div class='review-item-head'>{''.join(badges)}"
        f"<span class='review-category'>{escape(item.get('category', ''))}</span></div>"
        f"<div class='review-detected'>{escape(item.get('detected', ''))}</div>"
        + (f"<div class='review-subject'>{escape(subject)}</div>" if subject else "")
        + decision + suggested_html +
        "</div>"
    )


def _render_review_panel(items: List[Dict[str, Any]]) -> None:
    """Read-only display of every review item raised on this thread so far.

    Rendered once, after the transcript, rather than repeated on every message
    that carried the (cumulative) list — see latest_review_items.
    """
    if not items:
        return

    ordered = sorted(items, key=lambda i: (i.get("status") != "open", _SEVERITY_ORDER.get(i.get("severity"), 3)))
    open_high = [i for i in items if i.get("status") == "open" and i.get("severity") == "high"]
    open_count = sum(1 for i in items if i.get("status") == "open")

    head = f"🔎 Review items ({open_count} open)" if open_count else f"🔎 Review items — all {len(items)} addressed"
    st.markdown(
        f"<div class='review-panel'><div class='review-panel-head'>{head}</div>"
        f"{''.join(_review_item_html(i) for i in ordered)}</div>",
        unsafe_allow_html=True,
    )

    open_items = [i for i in items if i.get("status") == "open"]
    if not open_items:
        return

    with st.form("review_decisions_form", clear_on_submit=False):
        st.caption(
            "Record a decision on each open item before treating the affected "
            "results as settled. A dismissal needs a reason."
        )
        reviewer = st.text_input("Reviewer", key="review_reviewer")
        choices: Dict[str, str] = {}
        justifications: Dict[str, str] = {}
        for item in open_items:
            rid = item["review_id"]
            label = f"[{item.get('severity','').upper()}] {item.get('category','')} — {_subject_text(item.get('subject') or {})}"
            choices[rid] = st.radio(
                label, ["Leave open", "Acknowledge", "Dismiss"], index=0,
                key=f"review_choice_{rid}", horizontal=True,
            )
            if choices[rid] == "Dismiss":
                justifications[rid] = st.text_input(
                    "Reason for dismissal", key=f"review_justify_{rid}"
                )

        if st.form_submit_button("Record decisions and continue", use_container_width=True):
            decisions = []
            for rid, choice in choices.items():
                if choice == "Leave open":
                    continue
                status = "acknowledged" if choice == "Acknowledge" else "dismissed"
                decisions.append(
                    {
                        "review_id": rid,
                        "status": status,
                        "reviewer": reviewer or None,
                        "justification": justifications.get(rid) or None,
                    }
                )
            if not decisions:
                st.warning("Choose Acknowledge or Dismiss for at least one item.")
            else:
                lines = [f"Reviewer {reviewer or '(unspecified)'} has recorded decisions on the flagged items:"]
                for d in decisions:
                    lines.append(
                        f"- {d['review_id']}: {d['status'].upper()}"
                        + (f" — {d['justification']}" if d.get("justification") else "")
                    )
                lines.append(
                    "Treat acknowledged findings as unreliable and exclude them from any "
                    "interpretation; treat dismissed findings as reviewed and not a concern. "
                    "Continue the analysis under these constraints."
                )
                prompt = "\n".join(lines)
                st.session_state.messages.append({"role": "user", "content": prompt})
                st.session_state.pending = prompt
                st.session_state.pending_review_decisions = decisions
                st.rerun()

    if open_high:
        st.caption(
            f"{len(open_high)} high-severity item(s) remain open. Their parameters "
            "should not be treated as settled results until reviewed."
        )


def _render_reply(reply: Dict[str, Any], key: str) -> None:
    text = reply.get("text")
    _render_agent_card(
        text if text else "_The agent returned no text for this turn._", key
    )

    citations = reply.get("citations") or []
    agent_visuals, cited_visuals = _split_visuals(reply.get("images") or [])

    if agent_visuals:
        _render_agent_figures(agent_visuals, key)

    attachments = "".join(
        (
            _links_html(reply.get("links") or []),
            _evidence_html(cited_visuals, citations),
            _citations_html(citations) if citations else "",
        )
    )
    if attachments:
        st.markdown(f"<div class='msg-attach'>{attachments}</div>", unsafe_allow_html=True)

    tool_results = reply.get("tool_results") or []
    if tool_results:
        left, right = st.columns([0.055, 0.945])
        with right:
            _render_tool_results(tool_results)


# --------------------------------------------------------------------------
# Page
# --------------------------------------------------------------------------
def _submit(prompt: str) -> None:
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.session_state.pending = prompt


def _capability_cards_html() -> str:
    cards = []
    for eyebrow, title, items in _CAPABILITIES:
        bullets = "".join(f"<li>{escape(item)}</li>" for item in items)
        cards.append(
            "<div class='cap-card'>"
            f"<div class='cap-eyebrow'>{escape(eyebrow)}</div>"
            f"<div class='cap-title'>{escape(title)}</div>"
            f"<ul class='cap-list'>{bullets}</ul>"
            "</div>"
        )
    return f"<div class='cap-grid'>{''.join(cards)}</div>"


def _render_empty_state() -> None:
    st.markdown(
        "<div class='hero'>"
        "<span class='eyebrow'>Welcome</span>"
        "<h2>SIP Agent</h2>"
        "<p>A working assistant for spectral induced polarization: it reads the "
        "literature, processes your measured spectra, and models the "
        "geochemistry and pore space behind them — reporting what was computed, "
        "what was assumed, and what still needs checking.</p>"
        "</div>"
        f"{_capability_cards_html()}"
        "<div class='hero-foot'>Ask a question below, or use "
        "<b>Upload data</b> in the sidebar to bring in a new measurement.</div>",
        unsafe_allow_html=True,
    )


def _elapsed(seconds: float) -> str:
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes}m {secs:02d}s" if minutes else f"{secs}s"


def _run_turn(prompt: str, decisions: Any) -> Dict[str, Any]:
    """Send one turn, reporting what the agent is doing while it runs.

    A tool-heavy turn takes minutes, and a single static spinner gives the user
    no way to tell a long PHREEQC run from a hung backend. The request goes to a
    worker thread so this one can poll /agent/progress and name the running tool;
    if that endpoint is not there (older backend), the elapsed time still is.
    """
    thread_id = st.session_state.thread_id
    future = _EXECUTOR.submit(
        query_agent,
        query=prompt,
        thread_id=thread_id,
        expertise_level=st.session_state.expertise_level,
        review_decisions=decisions,
    )

    started = time.monotonic()
    # Open while it runs. Every status.update() re-sends the expander's props,
    # so a status created collapsed slams shut again a second after anyone opens
    # it — which reads as "the panel has a chevron but no contents". It is
    # collapsed once, at the end, when no further update will reopen the fight.
    status = st.status("Thinking…", expanded=True)
    # The body is one placeholder rewritten on every poll rather than appended
    # to on completion: a tool that is still running would otherwise leave the
    # panel empty for as long as it takes, which is exactly when someone looks.
    timeline = status.empty()
    timeline.markdown("Sent to the agent — waiting for the first tool call.")

    completed: List[Dict[str, Any]] = []
    while True:
        try:
            reply = future.result(timeout=1.5)
            break
        except FuturesTimeout:
            snapshot = progress(thread_id) or {}
            completed = snapshot.get("completed") or []
            running = snapshot.get("running")

            lines = [
                f"{'✓' if step.get('ok', True) else '✗'} {step.get('tool', 'tool')}"
                for step in completed
            ]
            if running:
                lines.append(f"⏳ {running} — running")
            timeline.markdown(
                "\n".join(f"- {line}" for line in lines)
                if lines
                else "Thinking — no tool call yet."
            )

            parts = [str(running or "Thinking")]
            if completed:
                parts.append(f"{len(completed)} tool call(s) done")
            parts.append(_elapsed(time.monotonic() - started))
            # expanded must be repeated: update() re-sends the panel's props and
            # anything left out reverts to the default, which collapses it.
            status.update(label=" · ".join(parts), expanded=True)

    total = _elapsed(time.monotonic() - started)
    if completed:
        timeline.markdown(
            "\n".join(
                f"- {'✓' if step.get('ok', True) else '✗'} {step.get('tool', 'tool')}"
                for step in completed
            )
        )
        status.update(
            label=f"Finished in {total} · {len(completed)} tool call(s)",
            state="complete",
            expanded=False,
        )
    else:
        # Either the turn used no tools, or the backend predates the progress
        # endpoint. Say which rather than leaving an expander onto nothing.
        timeline.markdown(
            "No tool calls were reported for this turn — the agent answered directly, "
            "or the backend does not report progress."
        )
        status.update(label=f"Finished in {total}", state="complete", expanded=False)
    return reply


def render() -> None:
    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "pending" not in st.session_state:
        st.session_state.pending = None
    if "pending_review_decisions" not in st.session_state:
        st.session_state.pending_review_decisions = None

    # The transcript measure is set in theme.py (.block-container), not by
    # columns here: percentage columns of a wide layout are a fraction of the
    # window, which on a large monitor is a 200-character line.
    if not st.session_state.messages:
        _render_empty_state()

    for index, msg in enumerate(st.session_state.messages):
        if msg["role"] == "user":
            _render_user(msg["content"])
        else:
            _render_reply(msg["reply"], key=str(index))

    _render_review_panel(latest_review_items(st.session_state.messages))

    # Resolve a queued turn (from an example button, the chat input, or a
    # submitted review-decision form).
    if st.session_state.pending:
        prompt = st.session_state.pending
        st.session_state.pending = None
        decisions = st.session_state.pending_review_decisions
        st.session_state.pending_review_decisions = None
        try:
            reply = _run_turn(prompt, decisions)
        except (AgentUnreachable, AgentError) as exc:
            _render_agent_error(exc)
            return
        st.session_state.messages.append({"role": "assistant", "reply": reply})
        st.rerun()

    if prompt := st.chat_input("Ask about SIP spectra, geochemistry, or the literature…"):
        _submit(prompt)
        st.rerun()
