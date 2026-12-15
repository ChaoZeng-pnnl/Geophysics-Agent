"""A model order the data cannot support must not be offered a candidate slot.

fit_cole_cole_model, fit_pelton_cole_cole_model and fit_havriliak_negami_model
all refuse to fit an order the surviving KK-valid points cannot support -- four
points per element for the direct model. auto_select_cole_cole_model, which
exists precisely to compare orders, had no such guard: it asked for orders
1..max_elements whatever the KK window had left.

Two consequences, and the second is the one that reaches the reader. A narrow
window left the high orders fitting noise with more parameters than data; those
candidates then competed on BIC against the honestly-fitted ones, so the
selection could be made over a candidate set the data never supported. And
because the result reported only which order won, a selection drawn from a
quietly reduced set was indistinguishable from one where the higher orders had
been fitted and rejected on the evidence.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import tools.sip_fitting as sip_fitting  # noqa: E402

_RUN = {"run_id": "20240828T104907_574a0ecb"}
_GEOMETRY = {
    "geometric_factor_cm": 2.85,
    "geometric_factor_cm_inv": 1 / 2.85,
    "source": "supplied as k in cm",
    "warnings": [],
}


def _spectrum(n_points: int):
    """A single-relaxation spectrum sampled at n_points frequencies."""
    freq = np.logspace(-2, 4, n_points)
    omega = 2 * np.pi * freq
    z = 4.0e4 + 1.2e4 / (1 + (1j * omega * 2.5e-3) ** 0.6)
    return freq, z


def _loader(n_points: int):
    freq, z = _spectrum(n_points)

    def loader(*args, **kwargs):
        return freq, z, -1, _RUN, _GEOMETRY

    return loader


class _Kk:
    """A KK result whose valid window is the first n_valid points."""

    def __init__(self, freq, z, n_valid):
        self.freq_valid = freq[:n_valid]
        self.z_valid = z[:n_valid]


def _narrow_kk(n_valid: int):
    def run_kk_test(freq, z, *args, **kwargs):
        return _Kk(freq, z, n_valid)

    return run_kk_test


def _patch(monkeypatch, n_points: int, n_valid: int):
    monkeypatch.setattr(sip_fitting, "_load_single_spectrum", _loader(n_points))
    monkeypatch.setattr(sip_fitting, "run_kk_test", _narrow_kk(n_valid))


class TestTheGuardRefusesTheImpossible:
    def test_too_few_points_for_even_one_element_raises(self, monkeypatch):
        _patch(monkeypatch, n_points=31, n_valid=3)
        with pytest.raises(RuntimeError, match="too few to fit even one"):
            sip_fitting.auto_select_cole_cole_model("col32_1mMNaCl", max_elements=4)

    def test_the_error_says_how_to_proceed(self, monkeypatch):
        _patch(monkeypatch, n_points=31, n_valid=2)
        with pytest.raises(RuntimeError) as exc:
            sip_fitting.auto_select_cole_cole_model("col32_1mMNaCl", max_elements=4)
        msg = str(exc.value)
        assert "apply_kk_first=False" in msg
        assert "2 usable points" in msg

    def test_the_sibling_tools_agree_on_the_same_limit(self, monkeypatch):
        """The guard this tool was missing is the one its siblings already had."""
        _patch(monkeypatch, n_points=31, n_valid=3)
        with pytest.raises(RuntimeError, match="too few"):
            sip_fitting.fit_cole_cole_model("col32_1mMNaCl", n_elements=1)


class TestTheCandidateSetIsReported:
    def test_a_narrow_window_reduces_the_orders_considered(self, monkeypatch):
        """9 valid points support 2 elements (4 per element), not 4."""
        _patch(monkeypatch, n_points=31, n_valid=9)
        result = sip_fitting.auto_select_cole_cole_model(
            "col32_1mMNaCl", max_elements=4
        )

        assert result.max_elements_requested == 4
        assert result.max_elements_considered == 2
        assert max(c.n_elements for c in result.all_candidates) == 2

    def test_the_selected_order_is_within_what_was_considered(self, monkeypatch):
        _patch(monkeypatch, n_points=31, n_valid=9)
        result = sip_fitting.auto_select_cole_cole_model(
            "col32_1mMNaCl", max_elements=4
        )
        assert result.selected_n_elements <= result.max_elements_considered

    def test_no_order_is_fitted_with_more_parameters_than_points(self, monkeypatch):
        """The defect stated directly: 3n+1 parameters needs more than 3n+1 points."""
        _patch(monkeypatch, n_points=31, n_valid=9)
        result = sip_fitting.auto_select_cole_cole_model(
            "col32_1mMNaCl", max_elements=4
        )
        for candidate in result.all_candidates:
            assert 3 * candidate.n_elements + 1 < 9, (
                f"order {candidate.n_elements} was fitted to 9 points"
            )

    def test_a_wide_window_considers_everything_asked_for(self, monkeypatch):
        _patch(monkeypatch, n_points=31, n_valid=31)
        result = sip_fitting.auto_select_cole_cole_model(
            "col32_1mMNaCl", max_elements=3
        )

        assert result.max_elements_requested == 3
        assert result.max_elements_considered == 3
        assert max(c.n_elements for c in result.all_candidates) == 3

    def test_requested_and_considered_agree_when_nothing_was_dropped(self, monkeypatch):
        """The two fields are what let a reader tell the cases apart."""
        _patch(monkeypatch, n_points=31, n_valid=31)
        result = sip_fitting.auto_select_cole_cole_model(
            "col32_1mMNaCl", max_elements=2
        )
        assert result.max_elements_considered == result.max_elements_requested

    def test_the_reduction_is_logged(self, monkeypatch, caplog):
        _patch(monkeypatch, n_points=31, n_valid=9)
        with caplog.at_level("WARNING", logger="tools.sip_fitting"):
            sip_fitting.auto_select_cole_cole_model("col32_1mMNaCl", max_elements=4)
        assert "support at most 2" in caplog.text

    def test_skipping_kk_fits_the_full_spectrum(self, monkeypatch):
        """With no KK trim there is nothing to reduce."""
        _patch(monkeypatch, n_points=31, n_valid=3)
        result = sip_fitting.auto_select_cole_cole_model(
            "col32_1mMNaCl", max_elements=2, apply_kk_first=False
        )
        assert result.max_elements_considered == 2
        assert result.kk_applied is False
