"""Tests for the series-level tools.

These exist because asking about an 11-run column run-by-run costs a model
round trip per run: one observed turn spent 299 s on 18 calls and hit the
client timeout. The contract that matters here is not speed but shape — every
run appears in the result, in order, and one bad run does not cost the others.
"""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import sip_series  # noqa: E402

SERIES = "col11_10mMNaCl"
RUNS = [
    {"run_id": "20240104T174751_1988d5e7"},
    {"run_id": "20240110T094320_c6ddb5b0"},
    {"run_id": "20240122T120613_8590c547"},
]


class _Result:
    """Stand-in for a Pydantic tool result."""

    def __init__(self, run_id):
        self.run_id = run_id

    def model_dump(self):
        return {"run_id": self.run_id, "tau_s": 0.05}


@pytest.fixture
def runs_listed():
    with patch.object(sip_series, "list_runs", return_value=RUNS):
        yield


def test_every_run_is_processed_in_chronological_order(runs_listed):
    with patch.object(sip_series, "fit_pelton_cole_cole_model",
                      side_effect=lambda **kw: _Result(kw["run_id"])):
        out = sip_series.fit_series(series=SERIES)
    assert out["n_runs"] == 3 and out["n_failed"] == 0
    assert [r["run_id"] for r in out["runs"]] == [r["run_id"] for r in RUNS]
    assert out["runs"][0]["result"]["tau_s"] == 0.05


def test_a_failing_run_is_reported_without_losing_the_others(runs_listed):
    def flaky(**kw):
        if kw["run_id"] == RUNS[1]["run_id"]:
            raise RuntimeError("all Pelton initial-guess sets failed")
        return _Result(kw["run_id"])

    with patch.object(sip_series, "fit_pelton_cole_cole_model", side_effect=flaky):
        out = sip_series.fit_series(series=SERIES)

    assert out["n_runs"] == 3 and out["n_failed"] == 1
    assert out["failed_run_ids"] == [RUNS[1]["run_id"]]
    bad = next(r for r in out["runs"] if r["run_id"] == RUNS[1]["run_id"])
    assert bad["ok"] is False and "initial-guess" in bad["error"]
    assert sum(1 for r in out["runs"] if r["ok"]) == 2


def test_run_ids_selects_a_subset_and_keeps_series_order(runs_listed):
    with patch.object(sip_series, "fit_pelton_cole_cole_model",
                      side_effect=lambda **kw: _Result(kw["run_id"])):
        out = sip_series.fit_series(
            series=SERIES, run_ids=[RUNS[2]["run_id"], RUNS[0]["run_id"]]
        )
    assert [r["run_id"] for r in out["runs"]] == [RUNS[0]["run_id"], RUNS[2]["run_id"]]


def test_an_unknown_run_id_is_rejected_with_the_known_ones(runs_listed):
    with pytest.raises(ValueError, match="no run"):
        sip_series.fit_series(series=SERIES, run_ids=["not_a_run"])


def test_an_empty_series_fails_loudly():
    with patch.object(sip_series, "list_runs", return_value=[]):
        with pytest.raises(ValueError, match="no runs"):
            sip_series.qc_series(series="nothing_here")


def test_qc_and_features_pass_their_arguments_through(runs_listed):
    seen = {}

    def record(**kw):
        seen.update(kw)
        return _Result(kw["run_id"])

    with patch.object(sip_series, "run_kk_check", side_effect=record):
        sip_series.qc_series(series=SERIES, run_ids=[RUNS[0]["run_id"]], loop_id=2)
    assert seen["loop_id"] == 2 and seen["series"] == SERIES

    with patch.object(sip_series, "extract_sip_features", side_effect=record):
        sip_series.features_series(series=SERIES, run_ids=[RUNS[0]["run_id"]],
                                   geometric_factor_cm=2.85)
    assert seen["geometric_factor_cm"] == 2.85


def test_runs_are_processed_concurrently(runs_listed):
    """Independent fits should overlap: three 0.3 s runs must not take 0.9 s."""
    import time

    def slow(**kw):
        time.sleep(0.3)
        return _Result(kw["run_id"])

    with patch.object(sip_series, "fit_pelton_cole_cole_model", side_effect=slow):
        started = time.monotonic()
        sip_series.fit_series(series=SERIES)
        elapsed = time.monotonic() - started
    assert elapsed < 0.7
