"""Upload panel — put instrument files and monitoring sheets into the pipeline.

The filename convention (20240911_col32_1mMNaCl) already encodes the date, the
column and the solution, so a whole time series can be dropped in at once and
confirmed with a single form: per-file values are read from each name, and the
form carries only what is shared across the batch plus the fallbacks for files
whose name does not follow the convention. Whatever is submitted travels with
each file as a sidecar, and the run record later says which values were guessed
here rather than read out of the instrument's own header.

Ingest is asynchronous — the file lands in S3, an event runs the ETL — so an
upload shows as queued and resolves once its row appears in the runs table.
Uploads of the same column and condition join one series; the card says which.

The panel is in two halves: ``open_dialog`` puts the batch form in a dialog,
where a dozen filenames and a metadata form have room, and ``render_status``
keeps the queue in the sidebar so uploads in flight stay visible.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date, datetime
from html import escape
from typing import Any, Dict, List, Optional

import streamlit as st

from services.s3_uploader import UploadError, find_run, upload, uploads_configured

# Mirrors etl/naming.py; the two must agree on what a filename means.
_NAME_RE = re.compile(r"^(?P<date>\d{8})_(?P<column>[A-Za-z]+\d+)_(?P<condition>.+)$")

# The PNNL columns' cell constant. It is a default, not a fact about the file:
# it travels in the sidecar as a value the uploader confirmed, and a cell of
# different geometry must have it changed here.
DEFAULT_GEOMETRIC_FACTOR_CM = 2.85

_SWEEP_SUFFIX = ".csv"
_SHEET_SUFFIXES = (".csv", ".xlsx", ".xls")


def _parse_filename(filename: str) -> Dict[str, Any]:
    """Pre-fill values from the filename, reporting which ones were found."""
    stem = filename
    for suffix in _SHEET_SUFFIXES:
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break

    match = _NAME_RE.match(stem)
    if not match:
        return {"measured_on": None, "column_id": "", "condition": "", "inferred": []}

    raw = match.group("date")
    try:
        measured_on = date(int(raw[:4]), int(raw[4:6]), int(raw[6:8]))
    except ValueError:
        measured_on = None

    return {
        "measured_on": measured_on,
        "column_id": match.group("column"),
        "condition": match.group("condition"),
        "inferred": [k for k, v in
                     (("date", measured_on), ("column", match.group("column")),
                      ("condition", match.group("condition"))) if v],
    }


def _summary_row(name: str, guess: Dict[str, Any], size_kb: float) -> str:
    """One line per file: what the name gave us, and what is still missing."""
    if guess["inferred"]:
        detail = " · ".join(
            [str(guess["measured_on"]), guess["column_id"], guess["condition"]]
        )
        badge = "<span class='ev-kind ev-kind-figure'>read</span>"
    else:
        detail = "name does not follow YYYYMMDD_column_condition — using the values below"
        badge = "<span class='ev-kind ev-kind-table'>needs values</span>"
    return (
        "<div class='ev-card'><div class='ev-meta'>"
        f"{badge}<span class='ev-src'>{escape(name)} · {size_kb:.0f} KB</span></div>"
        f"<div class='up-note'>{escape(detail)}</div></div>"
    )


def _sidecar_from_form(values: Dict[str, Any]) -> Dict[str, Any]:
    measured_at: Optional[datetime] = None
    if values.get("measured_on"):
        measured_at = datetime.combine(values["measured_on"], datetime.min.time())
    return {
        "measured_at": measured_at,
        "instrument": values.get("instrument") or None,
        "operator": values.get("operator") or None,
        "column_id": values.get("column_id") or None,
        "condition": values.get("condition") or None,
        "series": values.get("series") or None,
        "user_comment": values.get("notes") or None,
        "time_column": values.get("time_column") or None,
        "geometric_factor_cm": values.get("geometric_factor_cm") or None,
        "uploaded_by": st.session_state.get("thread_id"),
    }


def uploads_available() -> bool:
    """Whether there is anything to open the upload dialog for."""
    return uploads_configured()


@st.dialog("Upload data", width="large")
def open_dialog() -> None:
    """The batch form, at dialog width rather than squeezed into the sidebar."""
    _render_form()


# Shown before the file picker, not hidden in a tooltip: a name that follows
# the convention is read automatically, and a name that does not costs the
# uploader a form. The rule has to be visible at the moment files are chosen.
_NAMING_HTML = """
<div class='up-naming'>
  <div class='up-naming-head'>Name files <code>YYYYMMDD_column_condition</code></div>
  <div class='up-naming-example'><span class='seg seg-date'>20240911</span><span class='sep'>_</span><span class='seg seg-col'>col32</span><span class='sep'>_</span><span class='seg seg-cond'>1mMNaCl</span><span class='ext'>.csv</span></div>
  <ul class='up-naming-list'>
    <li><b>20240911</b> — measurement date, <code>YYYYMMDD</code></li>
    <li><b>col32</b> — column id: letters then digits, no underscore</li>
    <li><b>1mMNaCl</b> — condition; may contain further underscores
        (<code>1mMNaCl_pH8</code>)</li>
  </ul>
  <div class='up-naming-note'>Files sharing a column and condition are grouped
    into one time series. Anything else uploads fine — you just fill the date,
    column and condition in by hand below.</div>
</div>
"""


def _geometric_factor_input() -> Optional[float]:
    """The cell constant, asked before the files rather than after.

    It applies to every file in the batch and it is the one value the
    instrument export does not carry, so it sits next to the picker where it
    can be checked at a glance, not buried in the confirmation form.
    """
    left, right = st.columns([1, 2])
    value = left.number_input(
        "Geometric factor k (cm)",
        min_value=0.0,
        value=DEFAULT_GEOMETRIC_FACTOR_CM,
        step=0.05,
        format="%.4f",
        key="upload_geometric_factor_cm",
    )
    right.markdown(
        "<div class='up-inline-note'>Cell constant in "
        "<code>ρ = k·R</code>, as entered on the instrument — "
        f"<b>{DEFAULT_GEOMETRIC_FACTOR_CM} cm</b> for the PNNL columns "
        "(the PSIP UI shows it as 0.0285 m). Change it for a cell of different "
        "geometry. Set it to 0 if unknown: σ′ and σ″ cannot then be computed "
        "for these runs.</div>",
        unsafe_allow_html=True,
    )
    return float(value) or None


def _already_ingested(digest: str) -> Optional[Dict[str, Any]]:
    """The run already made from these bytes, or None. Asked once per file.

    Streamlit reruns the dialog on every keystroke, so the answer is kept for
    the session rather than scanning the runs table again each time.
    """
    known = st.session_state.setdefault("known_runs", {})
    if digest not in known:
        known[digest] = find_run(digest)
    return known[digest]


def _known_note(name: str, run: Dict[str, Any]) -> str:
    """Say where an already-ingested file is, so it is used rather than re-sent."""
    ingested = str(run.get("ingested_at") or "")[:10]
    when = f", ingested {escape(ingested)}" if ingested else ""
    # Own classes: the ev-card/up-note styles are scoped to chat attachments and
    # the dark sidebar, and in the dialog they rendered as run-together text in
    # pale grey (demo test 2026-11-10).
    return (
        "<div class='up-known'><div class='up-known-head'>"
        "<span class='up-known-badge'>already ingested</span>"
        f"<span class='up-known-file'>{escape(name)}</span></div>"
        "<div class='up-known-note'>This exact file is already in the system as series "
        f"<b>{escape(str(run.get('series', '')))}</b> "
        f"(run <code>{escape(str(run.get('run_id', '')))}</code>{when}). "
        "Nothing will be uploaded; ask about the series directly.</div></div>"
    )


def _render_form() -> None:
    """Confirm and upload a batch of files. Called from the dialog."""
    st.markdown(_NAMING_HTML, unsafe_allow_html=True)

    geometric_factor_cm = _geometric_factor_input()

    files = st.file_uploader(
        "Instrument exports or monitoring sheets",
        type=["csv", "xlsx", "xls"],
        accept_multiple_files=True,
        help=(
            "O&E PSIP exports are recognised automatically. Files named "
            "YYYYMMDD_column_condition are grouped into one time series."
        ),
    )
    if not files:
        return

    # A time series arrives as many files at once, so the form is asked once for
    # the whole batch: per-file values come from the filename, and the fields
    # below fill the gaps for whichever files the convention did not cover.
    pending = []
    known = []
    for uploaded in files:
        data = uploaded.getvalue()
        digest = hashlib.sha256(data).hexdigest()
        if digest in st.session_state.setdefault("uploaded_digests", {}):
            continue
        # The same bytes are ingested once (the ETL skips a repeat whatever its
        # date or notes), so say so here instead of queueing an upload that
        # would never resolve into anything new.
        run = _already_ingested(digest)
        if run is not None:
            known.append((uploaded.name, digest, run))
            continue
        pending.append((uploaded.name, data, digest, _parse_filename(uploaded.name)))

    if known:
        for name, _digest, run in known:
            st.markdown(_known_note(name, run), unsafe_allow_html=True)
        if st.button(
            "Use the existing dataset" + ("s" if len(known) > 1 else ""),
            key="use_known_" + "".join(d[:6] for _n, d, _r in known),
            use_container_width=True,
        ):
            for name, digest, run in known:
                st.session_state["uploaded_digests"][digest] = {
                    "filename": name, "uri": "", "run": run,
                }
            st.rerun()

    if not pending:
        if not known:
            st.caption("Every selected file has already been uploaded in this session.")
        return

    unparsed = [item for item in pending if not item[3]["inferred"]]

    with st.expander(f"{len(pending)} file(s) ready — check what was read", expanded=False):
        for name, data, _digest, guess in pending:
            st.markdown(_summary_row(name, guess, len(data) / 1024), unsafe_allow_html=True)

    batch_key = hashlib.sha256(
        "".join(sorted(item[2] for item in pending)).encode("utf-8")
    ).hexdigest()[:12]

    with st.form(f"confirm_batch_{batch_key}"):
        st.caption("These apply to every file in the batch.")
        left, right = st.columns(2)
        instrument = left.text_input(
            "Instrument", value="", placeholder="Read from the file header when present"
        )
        operator = right.text_input("Operator", value="")
        time_column = left.text_input(
            "Time column (monitoring sheets only)",
            value="",
            placeholder="Leave blank to detect it automatically",
        )
        notes = right.text_area("Notes", value="", height=68)

        override = st.checkbox(
            "Override the date, column and condition read from the filenames",
            value=False,
            help=(
                "Off, the values below are used only for files whose name does "
                "not follow the convention."
            ),
        )
        if unparsed or override:
            if unparsed and not override:
                st.caption(
                    f"{len(unparsed)} file(s) could not be read from their name; "
                    "these values are used for those files only."
                )
            fb_left, fb_mid, fb_right = st.columns(3)
            fallback_date = fb_left.date_input("Measurement date", value=date.today())
            fallback_column = fb_mid.text_input("Column id", value="")
            fallback_condition = fb_right.text_input("Condition", value="")
        else:
            fallback_date, fallback_column, fallback_condition = None, "", ""

        submitted = st.form_submit_button(
            f"Upload {len(pending)} file(s)", use_container_width=True
        )

    if not submitted:
        return

    uploaded_count = 0
    progress = st.progress(0.0)
    for index, (name, data, digest, guess) in enumerate(pending, start=1):
        use_fallback = override or not guess["inferred"]
        sidecar = _sidecar_from_form(
            {
                "measured_on": fallback_date if use_fallback else guess["measured_on"],
                "column_id": fallback_column if use_fallback else guess["column_id"],
                "condition": fallback_condition if use_fallback else guess["condition"],
                "instrument": instrument,
                "operator": operator,
                "time_column": time_column,
                "geometric_factor_cm": geometric_factor_cm,
                "notes": notes,
            }
        )
        try:
            result = upload(
                filename=name,
                data=data,
                sidecar=sidecar,
                session_id=st.session_state.get("thread_id", "anon"),
            )
        except UploadError as exc:
            # One bad file must not strand the rest of the series.
            st.error(f"{name}: {exc}")
            continue

        st.session_state["uploaded_digests"][digest] = {
            "filename": name,
            "uri": result.uri,
            "run": None,
        }
        uploaded_count += 1
        progress.progress(index / len(pending))

    progress.empty()
    if uploaded_count:
        # Closes the dialog; the queue in the sidebar picks the batch up.
        st.rerun()


def render_status() -> None:
    """The sidebar half: what is queued, and why the button may be missing."""
    if not uploads_configured():
        st.caption(
            "Uploads are disabled: SIP_LANDING_BUCKET is not set for this "
            "frontend. Data already in the processed store is still available."
        )
        return
    _render_queued()


def _series_summary(runs: List[Dict[str, Any]]) -> str:
    """One line per series: what it is, how many runs, and when they span.

    A card per file turned a time-series upload into a scroll: the series is the
    unit a geoscientist works with, not the individual file.
    """
    first = runs[0]
    dates = sorted(
        str(r.get("measured_at") or "")[:10] for r in runs if r.get("measured_at")
    )
    span = ""
    if dates:
        span = dates[0] if dates[0] == dates[-1] else f"{dates[0]} → {dates[-1]}"

    rows = {int(r.get("n_rows") or 0) for r in runs}
    row_note = f"{rows.pop()} rows each" if len(rows) == 1 else f"{sum(rows)} rows"

    bits = [f"{len(runs)} run{'s' if len(runs) != 1 else ''}"]
    if span:
        bits.append(span)
    bits.append(row_note)
    if first.get("instrument_name"):
        bits.append(str(first["instrument_name"]))

    return (
        "<div class='ev-card'>"
        f"<div class='up-series'>{escape(str(first.get('series', 'unknown series')))}</div>"
        f"<div class='up-note' style='margin:2px 0 0 0'>{escape(' · '.join(bits))}</div>"
        "</div>"
    )


def _render_queued() -> None:
    """Show this session's uploads, grouped by the series they landed in."""
    queued = st.session_state.get("uploaded_digests") or {}
    if not queued:
        return

    for digest, entry in queued.items():
        if entry["run"] is None:
            # The ETL writes the run row after the measurements, so finding it
            # means the data behind it is already there.
            entry["run"] = find_run(digest)

    waiting = [e for e in queued.values() if e["run"] is None]
    landed = [e for e in queued.values() if e["run"] is not None]

    st.markdown("##### This session's uploads")

    by_series: Dict[str, List[Dict[str, Any]]] = {}
    for entry in landed:
        by_series.setdefault(str(entry["run"].get("series", "")), []).append(entry["run"])

    for series, runs in by_series.items():
        st.markdown(_series_summary(runs), unsafe_allow_html=True)
        # The run-by-run detail is still there for anyone who wants it, one
        # click away instead of filling the sidebar.
        with st.expander(f"{len(runs)} run(s)", expanded=False):
            for run in sorted(runs, key=lambda r: str(r.get("measured_at") or "")):
                st.markdown(
                    f"<div class='up-run'>{escape(str(run.get('measured_at') or '')[:16])}"
                    f" · <code>{escape(str(run.get('run_id', '')))}</code></div>",
                    unsafe_allow_html=True,
                )
        if st.button(
            f"Ask about {series}", key=f"ask_{series}", use_container_width=True
        ):
            prompt = (
                f"Analyse series {series}: list its runs, then summarise the "
                "acquisition conditions and how the spectra change across them."
            )
            st.session_state.pending = prompt
            st.session_state.messages.append({"role": "user", "content": prompt})
            st.rerun()

    if waiting:
        st.markdown(
            f"<div class='ev-card'><div class='ev-meta'>"
            f"<span class='ev-kind ev-kind-table'>queued</span>"
            f"<span class='ev-src'>{len(waiting)} file(s)</span></div>"
            "<div class='up-note'>Uploaded — waiting for the pipeline to finish.</div>"
            "</div>",
            unsafe_allow_html=True,
        )
        if st.button("Check for finished datasets", use_container_width=True):
            st.rerun()
