"""Turn structured tool results into review items.

Pure translation. Every field here comes from something a tool computed; nothing
is inferred, scored, or worded by a model. If a tool stops reporting a flag, the
item stops being raised — there is no fallback that guesses.
"""
from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.messages import ToolMessage

from utilities.review_schema import ReviewItem, ReviewSubject

logger = logging.getLogger(__name__)


def _result_payload(msg: ToolMessage) -> Any:
    """Pull the structured result off a ToolMessage.

    Mirrors the access pattern already used by tools_result_parsing: prefer the
    artifact's structured content, fall back to JSON in the text content.
    """
    artifact = getattr(msg, "artifact", None)
    if isinstance(artifact, dict):
        result = artifact.get("structured_content", {}).get("result")
        if result is not None:
            return result
    content = getattr(msg, "content", "")
    if isinstance(content, str) and content.strip().startswith(("{", "[")):
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            return None
    return content if isinstance(content, (dict, list)) else None


def _subject(payload: dict, tool_name: str) -> ReviewSubject:
    return ReviewSubject(
        series=payload.get("series"),
        run_id=payload.get("run_id"),
        loop_id=payload.get("loop_id_used"),
        tool_name=tool_name,
    )


def _fmt(value: Any) -> str:
    return f"{value:.4g}" if isinstance(value, (int, float)) else str(value)


def _harvest_series(payload: dict, tool_name: str) -> list[ReviewItem]:
    """Walk a series result, harvesting each run as if it had been asked alone.

    The series tools (qc_series, fit_series, features_series) wrap one result
    per run, so the flags a single-run payload carries are one level down. Left
    unwalked, a whole series reports no findings at all — which is how a series
    with eight bound-resting fits came back with an empty review panel.

    The run's own result does not always carry its identity (KkCheckResult has
    no series or run_id), so the wrapper supplies it.
    """
    items: list[ReviewItem] = []
    series = payload.get("series")

    for entry in payload.get("runs") or []:
        if not isinstance(entry, dict):
            continue
        run_id = entry.get("run_id")

        if entry.get("ok") and isinstance(entry.get("result"), dict):
            run_payload = dict(entry["result"])
            run_payload.setdefault("series", series)
            run_payload.setdefault("run_id", run_id)
            items.extend(harvest(run_payload, tool_name))
            continue

        if not entry.get("ok"):
            # A run the batch could not process is a finding about that run.
            # Reported here because the series summary counts it but nothing
            # else would put it in front of a reviewer.
            subject = ReviewSubject(series=series, run_id=run_id, tool_name=tool_name)
            error = str(entry.get("error") or "unknown error")
            items.append(
                ReviewItem(
                    review_id=ReviewItem.make_id("run_failed", subject, error[:60]),
                    category="run_failed",
                    severity="medium",
                    subject=subject,
                    detected=f"This run could not be processed: {error}",
                    evidence={"error": error},
                    suggested_action=(
                        "Check this run's spectrum before drawing conclusions about the "
                        "series: a trend computed from the runs that happened to succeed "
                        "is not a trend over the series."
                    ),
                )
            )

    return items


def harvest(payload: Any, tool_name: str) -> list[ReviewItem]:
    """Build review items from one tool result. Unknown shapes yield nothing."""
    if not isinstance(payload, dict):
        return []

    # A series result holds one result per run; harvest each of them.
    if isinstance(payload.get("runs"), list) and "n_runs" in payload:
        return _harvest_series(payload, tool_name)

    subject = _subject(payload, tool_name)
    items: list[ReviewItem] = []

    flags = payload.get("bound_flags") or []
    shape = [f for f in flags if isinstance(f, dict) and f.get("kind") == "shape"]
    scale = [f for f in flags if isinstance(f, dict) and f.get("kind") == "scale"]

    # An unconstrained fit. The strong signal: the optimizer wanted behaviour the
    # parameterization forbids, so the parameters are not measurements.
    if shape:
        detail = ",".join(sorted(str(f.get("parameter")) for f in shape))
        described = "; ".join(
            f"{f.get('parameter')} = {_fmt(f.get('value'))} at its {f.get('edge')} bound "
            f"of {_fmt(f.get('bound'))}"
            for f in shape
        )
        items.append(
            ReviewItem(
                review_id=ReviewItem.make_id("fit_unconstrained", subject, detail),
                category="fit_unconstrained",
                severity="high",
                subject=subject,
                detected=f"Fit shape parameter(s) rest on an optimizer bound: {described}.",
                evidence={"bound_flags": shape},
                suggested_action=(
                    "Treat these parameters as artifacts of the fit rather than measurements. "
                    "Consider a different model order or parameterization, or exclude this run "
                    "from any temporal comparison."
                ),
            )
        )

    # A degenerate element: real, but a different problem with a different remedy.
    if scale:
        detail = ",".join(sorted(str(f.get("parameter")) for f in scale))
        described = "; ".join(
            f"{f.get('parameter')} = {_fmt(f.get('value'))} at its {f.get('edge')} bound"
            for f in scale
        )
        items.append(
            ReviewItem(
                review_id=ReviewItem.make_id("degenerate_element", subject, detail),
                category="degenerate_element",
                severity="medium",
                subject=subject,
                detected=f"Scale parameter(s) rest on an optimizer bound: {described}.",
                evidence={"bound_flags": scale},
                suggested_action=(
                    "Usually an over-specified model order — an element contributing nothing. "
                    "Refit with fewer elements and compare BIC."
                ),
            )
        )

    # Data exclusion. CLAUDE.md requires this be recorded, not applied silently.
    exclusion = payload.get("frequency_exclusion")
    if isinstance(exclusion, dict) and exclusion.get("n_excluded"):
        items.append(
            ReviewItem(
                review_id=ReviewItem.make_id(
                    "frequency_exclusion", subject, str(exclusion.get("reason"))
                ),
                category="frequency_exclusion",
                severity="medium",
                subject=subject,
                detected=(
                    f"{exclusion.get('n_excluded')} of {exclusion.get('n_total')} frequencies "
                    f"were excluded before fitting ({exclusion.get('reason')}); the fit used "
                    f"{_fmt(exclusion.get('kept_min_hz'))}–{_fmt(exclusion.get('kept_max_hz'))} Hz."
                ),
                evidence={"frequency_exclusion": exclusion},
                suggested_action=(
                    "Confirm the excluded band should not contribute. Compare against a fit "
                    "with apply_kk_first=False before drawing conclusions from the parameters."
                ),
            )
        )

    # A failed KK check is a data-quality finding in its own right.
    if payload.get("passed") is False and "rms_residual_real_pct" in payload:
        items.append(
            ReviewItem(
                review_id=ReviewItem.make_id("kk_failure", subject, "kk"),
                category="kk_failure",
                severity="high",
                subject=subject,
                detected=(
                    f"Kramers-Kronig check did not pass: {payload.get('n_outliers')} outliers, "
                    f"{payload.get('n_valid_points')} of {payload.get('n_total_points')} points valid."
                ),
                evidence={
                    "n_outliers": payload.get("n_outliers"),
                    "outlier_frequencies_hz": payload.get("outlier_frequencies_hz"),
                    "rms_residual_real_pct": payload.get("rms_residual_real_pct"),
                    "rms_residual_imag_pct": payload.get("rms_residual_imag_pct"),
                },
                suggested_action="Inspect the flagged frequencies before fitting this spectrum.",
            )
        )

    return items


def harvest_message(msg: ToolMessage, tool_name: str) -> list[ReviewItem]:
    try:
        return harvest(_result_payload(msg), tool_name)
    except (TypeError, ValueError, KeyError, AttributeError) as exc:
        # Harvesting must never break a turn: a malformed tool payload costs a
        # review item, not the user's answer. Narrow, and logged loudly.
        logger.warning("Review harvest failed for %s: %s", tool_name, exc, exc_info=True)
        return []


def digest(items: list[ReviewItem]) -> str:
    """One-line summary appended to a compressed ToolMessage.

    Without this the model never sees the flags: tool output is replaced by a
    short preview before it reaches the next model call, so a finding buried in
    the full payload would be invisible exactly when it matters most.
    """
    if not items:
        return ""
    parts = [f"{i.severity.upper()} {i.category}: {i.detected}" for i in items]
    return " REVIEW ITEMS (" + str(len(items)) + "): " + " | ".join(parts)
