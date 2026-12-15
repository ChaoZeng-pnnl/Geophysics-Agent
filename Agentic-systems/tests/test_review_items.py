"""Tests for review-item harvesting and the per-thread review store.

The behaviour under test is the one that failed in production: a tool detects that
a fit is unconstrained, and that detection has to survive all the way to the user
instead of evaporating with the turn. Two failure modes matter most and both are
covered here — an item being lost because the tool payload gets compressed before
the model sees it, and an item being duplicated because the same analysis was run
twice.
"""
import sys
from pathlib import Path

import pytest
from langchain_core.messages import ToolMessage

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utilities.review_harvest import digest, harvest, harvest_message  # noqa: E402
from utilities.review_schema import ReviewDecision, ReviewItem, ReviewSubject  # noqa: E402
from utilities.review_store import ReviewStore  # noqa: E402

TOOL = "characterization__auto_select_cole_cole_model"


def _fit_payload(**overrides):
    payload = {
        "series": "col11_10mMNaCl",
        "run_id": "20240116T141345_1a563ee9",
        "loop_id_used": 1,
        "is_physical": True,
        "physical_issues": [],
        "parameters_at_bound": True,
        "fit_unconstrained": True,
        "bound_flags": [
            {"parameter": "RQ1.c", "kind": "shape", "value": 1.0, "edge": "upper", "bound": 1.0},
            {"parameter": "R_inf", "kind": "scale", "value": 1.7e-09, "edge": "lower", "bound": 0.0},
        ],
        "frequency_exclusion": None,
    }
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# Harvesting
# ---------------------------------------------------------------------------

def test_shape_and_scale_flags_become_separate_items():
    items = harvest(_fit_payload(), TOOL)
    by_category = {i.category: i for i in items}

    assert set(by_category) == {"fit_unconstrained", "degenerate_element"}
    assert by_category["fit_unconstrained"].severity == "high"
    assert by_category["degenerate_element"].severity == "medium"


def test_item_is_attributed_to_a_specific_measurement():
    item = harvest(_fit_payload(), TOOL)[0]
    assert item.subject.series == "col11_10mMNaCl"
    assert item.subject.run_id == "20240116T141345_1a563ee9"
    assert item.subject.tool_name == TOOL


def test_evidence_carries_the_numbers_the_tool_computed():
    """The model may narrate an item; the numbers must come from the tool."""
    item = next(i for i in harvest(_fit_payload(), TOOL) if i.category == "fit_unconstrained")
    flags = item.evidence["bound_flags"]
    assert flags[0]["parameter"] == "RQ1.c"
    assert flags[0]["value"] == 1.0
    assert flags[0]["bound"] == 1.0


def test_clean_fit_yields_no_items():
    clean = _fit_payload(parameters_at_bound=False, fit_unconstrained=False, bound_flags=[])
    assert harvest(clean, TOOL) == []


def test_frequency_exclusion_is_recorded():
    payload = _fit_payload(
        bound_flags=[],
        frequency_exclusion={
            "reason": "kramers_kronig_window",
            "n_total": 31,
            "n_excluded": 4,
            "excluded_hz": [0.1, 0.16, 6813.0, 10000.0],
            "kept_min_hz": 0.25,
            "kept_max_hz": 4641.0,
        },
    )
    item = next(i for i in harvest(payload, TOOL) if i.category == "frequency_exclusion")
    assert "4 of 31" in item.detected
    assert item.evidence["frequency_exclusion"]["n_excluded"] == 4


def test_exclusion_of_zero_frequencies_is_not_an_item():
    """A populated field must always mean data was actually dropped."""
    payload = _fit_payload(
        bound_flags=[],
        frequency_exclusion={
            "reason": "kramers_kronig_window", "n_total": 31, "n_excluded": 0,
            "excluded_hz": [], "kept_min_hz": 0.1, "kept_max_hz": 10000.0,
        },
    )
    assert harvest(payload, TOOL) == []


def test_malformed_payload_does_not_break_the_turn():
    """A bad tool payload costs a review item, never the user's answer."""
    assert harvest("not a dict", TOOL) == []
    assert harvest(None, TOOL) == []
    assert harvest_message(ToolMessage(content="<<not json>>", tool_call_id="1", name=TOOL), TOOL) == []


def test_harvest_reads_the_artifact_structured_content():
    msg = ToolMessage(
        content="preview text",
        tool_call_id="1",
        name=TOOL,
        artifact={"structured_content": {"result": _fit_payload()}},
    )
    assert len(harvest_message(msg, TOOL)) == 2


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------

def test_rerunning_the_same_analysis_does_not_duplicate_items():
    store = ReviewStore()
    first = store.add("t", harvest(_fit_payload(), TOOL))
    second = store.add("t", harvest(_fit_payload(), TOOL))

    assert len(first) == 2
    assert second == []
    assert len(store.list("t")) == 2


def test_redetection_does_not_reopen_a_decided_item():
    """A human ruling outlives the next run of the same fit."""
    store = ReviewStore()
    item = store.add("t", harvest(_fit_payload(), TOOL))[0]
    store.apply_decisions(
        "t", [ReviewDecision(review_id=item.review_id, status="acknowledged", reviewer="C. Zeng")]
    )
    store.add("t", harvest(_fit_payload(), TOOL))

    still = next(i for i in store.list("t") if i.review_id == item.review_id)
    assert still.status == "acknowledged"
    assert still.reviewer == "C. Zeng"


def test_decisions_narrow_the_open_set():
    store = ReviewStore()
    items = store.add("t", harvest(_fit_payload(), TOOL))
    assert len(store.open_items("t", "high")) == 1

    high = next(i for i in items if i.severity == "high")
    store.apply_decisions("t", [ReviewDecision(review_id=high.review_id, status="dismissed",
                                               reviewer="C. Zeng", justification="known artifact")])
    assert store.open_items("t", "high") == []


def test_decision_for_unknown_id_is_ignored_not_fatal():
    store = ReviewStore()
    store.add("t", harvest(_fit_payload(), TOOL))
    assert store.apply_decisions("t", [ReviewDecision(review_id="nope", status="acknowledged")]) == 0


def test_threads_are_isolated():
    store = ReviewStore()
    store.add("a", harvest(_fit_payload(), TOOL))
    assert store.list("b") == []


def test_ids_are_stable_across_processes():
    """Dedupe relies on the id being derived, not randomly generated."""
    subject = ReviewSubject(series="s", run_id="r")
    assert ReviewItem.make_id("fit_unconstrained", subject, "RQ1.c") == ReviewItem.make_id(
        "fit_unconstrained", subject, "RQ1.c"
    )
    assert ReviewItem.make_id("fit_unconstrained", subject, "RQ1.c") != ReviewItem.make_id(
        "fit_unconstrained", subject, "RQ2.c"
    )


# ---------------------------------------------------------------------------
# Model visibility
# ---------------------------------------------------------------------------

def test_digest_surfaces_severity_and_finding():
    """Tool output is compressed before the model sees it; the digest is the carrier."""
    text = digest(harvest(_fit_payload(), TOOL))
    assert "REVIEW ITEMS (2)" in text
    assert "HIGH fit_unconstrained" in text
    assert "RQ1.c" in text


def test_digest_of_nothing_is_empty():
    assert digest([]) == ""
