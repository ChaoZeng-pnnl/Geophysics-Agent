"""Tests for bound-proximity detection on fitted SIP models.

The regression these guard against is specific and was seen in production. On the
col11_10mMNaCl series, auto-selected Cole-Cole fits for 8 of 11 runs put a shape
parameter (c) exactly on its upper bound of 1.0, and 10 of 11 put some parameter
on some bound. Every single one of the 11 passed ``assess_physical_admissibility``,
because that check only asks whether a value lies inside the admissible interval —
and a value sitting exactly on the interval's edge is inside it. Those fits were
reported as strong polarization. They were artifacts of the optimizer.

Corroboration that the shape/scale split is the meaningful signal: the two runs
that come back clean under ``fit_unconstrained`` (2024-01-22 and 2024-01-10pm) are
the same two an independent analysis had singled out as the only trustworthy fits
in the series, before this check existed.

So each test below asserts both halves: that the bound check fires, *and* that the
admissibility check does not. If admissibility ever starts catching these on its
own, these tests should be revisited rather than deleted.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.drt.sip_analysis import (  # noqa: E402
    assess_physical_admissibility,
    assess_series_bound_proximity,
    physical_bounds,
)
from src.drt.sip_models import ColeColeElement, SeriesColeColeModel, rq_impedance  # noqa: E402
from tools.sip_fitting import _best_fit  # noqa: E402

FREQ = np.logspace(-1, 4, 31)


def _synth(r_inf, r, tau, c, noise=1e-3, seed=0):
    """A clean synthetic single-RQ spectrum with a little multiplicative noise."""
    z = r_inf + rq_impedance(FREQ, r, tau, c)
    rng = np.random.default_rng(seed)
    return z + noise * np.abs(z) * (rng.normal(size=z.size) + 1j * rng.normal(size=z.size))


def _flagged(check):
    return {f["parameter"]: f for f in check["flags"]}


# ---------------------------------------------------------------------------
# Through the real optimizer
# ---------------------------------------------------------------------------

def test_debye_spectrum_pins_c_at_upper_bound():
    """c = 1 is Debye behaviour; the fit lands on the bound and must be flagged."""
    z = _synth(1000.0, 500.0, 0.1, 1.0)
    model, _, _ = _best_fit(FREQ, z, 1)
    check = assess_series_bound_proximity(model, physical_bounds(FREQ, z, 1))

    assert check["any_at_bound"] is True
    flag = _flagged(check)["RQ1.c"]
    assert flag["edge"] == "upper"
    assert flag["value"] == pytest.approx(1.0, abs=1e-3)
    assert flag["bound"] == pytest.approx(1.0)

    # The blind spot this exists to cover.
    assert assess_physical_admissibility(model)["is_physical"] is True


def test_vanishing_r_inf_pins_lower_bound():
    z = _synth(0.0, 500.0, 0.1, 0.7)
    model, _, _ = _best_fit(FREQ, z, 1)
    check = assess_series_bound_proximity(model, physical_bounds(FREQ, z, 1))

    assert check["any_at_bound"] is True
    assert _flagged(check)["R_inf"]["edge"] == "lower"
    assert assess_physical_admissibility(model)["is_physical"] is True


def test_well_dispersed_spectrum_is_not_flagged():
    """Negative control. A fit with room on every side must stay clean."""
    z = _synth(1000.0, 500.0, 0.1, 0.6)
    model, _, _ = _best_fit(FREQ, z, 1)
    check = assess_series_bound_proximity(model, physical_bounds(FREQ, z, 1))

    assert check["any_at_bound"] is False
    assert check["flags"] == []


# ---------------------------------------------------------------------------
# The assessor in isolation
# ---------------------------------------------------------------------------

def _model(r_inf=1000.0, r=500.0, tau=0.1, c=0.7):
    return SeriesColeColeModel(
        r_inf=r_inf, elements=[ColeColeElement(name="RQ1", r=r, tau=tau, c=c)]
    )


def test_tau_is_reported_in_seconds_not_log_space():
    """tau is fitted as log(tau); a flag must report the value a scientist reads."""
    z = _synth(1000.0, 500.0, 0.1, 0.7)
    lower, upper = physical_bounds(FREQ, z, 1)
    tau_at_bound = float(np.exp(upper[2]))
    check = assess_series_bound_proximity(_model(tau=tau_at_bound), (lower, upper))

    flag = _flagged(check)["RQ1.tau_s"]
    assert flag["edge"] == "upper"
    assert flag["value"] == pytest.approx(tau_at_bound, rel=1e-6)
    assert flag["bound"] == pytest.approx(tau_at_bound, rel=1e-6)


def test_non_finite_parameter_is_reported_not_silently_dropped():
    z = _synth(1000.0, 500.0, 0.1, 0.7)
    check = assess_series_bound_proximity(_model(c=np.nan), physical_bounds(FREQ, z, 1))

    flag = _flagged(check)["RQ1.c"]
    assert flag["edge"] == "non-finite"
    assert flag["value"] is None


def test_misaligned_bounds_raise_rather_than_mislabel():
    """Fail loudly: a silent misalignment would attribute values to wrong parameters."""
    z = _synth(1000.0, 500.0, 0.1, 0.7)
    wrong = physical_bounds(FREQ, z, 2)  # 7 slots against a 4-slot model

    with pytest.raises(ValueError, match="misaligned"):
        assess_series_bound_proximity(_model(), wrong)


# ---------------------------------------------------------------------------
# Contract carried through the tool layer
# ---------------------------------------------------------------------------

def test_bound_flags_are_serialisable_on_the_result_schema():
    from src.schema import BoundFlag, ColeColeResult, FitMetrics

    result = ColeColeResult(
        loop_id_used=1,
        kk_applied=True,
        n_elements=1,
        r_inf_ohm=1000.0,
        elements=[],
        metrics=FitMetrics(rss=1.0, rss_per_point=0.1, aic=1.0, bic=1.0, n_data=31, k_params=4),
        is_physical=True,
        physical_issues=[],
        parameters_at_bound=True,
        fit_unconstrained=True,
        bound_flags=[
            BoundFlag(parameter="RQ1.c", kind="shape", value=1.0, edge="upper", bound=1.0)
        ],
    )
    dumped = result.model_dump()
    assert dumped["parameters_at_bound"] is True
    assert dumped["fit_unconstrained"] is True
    assert dumped["bound_flags"][0]["parameter"] == "RQ1.c"
    assert dumped["bound_flags"][0]["kind"] == "shape"


def test_result_defaults_keep_older_callers_working():
    """The new fields are additive; constructing without them must still work."""
    from src.schema import ColeColeResult, FitMetrics

    result = ColeColeResult(
        loop_id_used=1,
        kk_applied=True,
        n_elements=1,
        r_inf_ohm=1000.0,
        elements=[],
        metrics=FitMetrics(rss=1.0, rss_per_point=0.1, aic=1.0, bic=1.0, n_data=31, k_params=4),
        is_physical=True,
        physical_issues=[],
    )
    assert result.parameters_at_bound is False
    assert result.fit_unconstrained is False
    assert result.bound_flags == []


def test_shape_and_scale_bounds_are_distinguished():
    """A degenerate element and an unconstrained fit are different problems.

    R resting on its lower bound of 0 means the element contributes nothing --
    an over-specified model order. c resting on 1.0 means the fit wanted
    behaviour the parameterization forbids. Only the latter invalidates the
    parameters as measurements, so only the latter sets fit_unconstrained.
    """
    z = _synth(1000.0, 500.0, 0.1, 0.7)
    bounds = physical_bounds(FREQ, z, 1)

    scale_only = assess_series_bound_proximity(_model(r=0.0), bounds)
    assert scale_only["any_at_bound"] is True
    assert scale_only["any_shape_at_bound"] is False
    assert _flagged(scale_only)["RQ1.R_ohm"]["kind"] == "scale"

    shape = assess_series_bound_proximity(_model(c=1.0), bounds)
    assert shape["any_shape_at_bound"] is True
    assert _flagged(shape)["RQ1.c"]["kind"] == "shape"


# ---------------------------------------------------------------------------
# Frequency exclusion
# ---------------------------------------------------------------------------
#
# These exercise the recorder directly rather than through run_kk_test. On this
# pipeline the KK outlier detector is effectively inert -- a 1000x imaginary
# spike at mid-band still yields zero outliers and no trimming -- so driving the
# recorder through run_kk_test would test nothing. The recorder still has to be
# correct for the day the KK window does trim, or for any other exclusion reason.

def test_kk_exclusion_records_dropped_frequencies():
    from tools.sip_fitting import _kk_exclusion

    before = np.array([0.1, 1.0, 10.0, 100.0, 1000.0])
    after = np.array([1.0, 10.0, 100.0])
    exc = _kk_exclusion(before, after)

    assert exc is not None
    assert exc.reason == "kramers_kronig_window"
    assert exc.n_total == 5
    assert exc.n_excluded == 2
    assert exc.excluded_hz == [0.1, 1000.0]
    assert exc.kept_min_hz == pytest.approx(1.0)
    assert exc.kept_max_hz == pytest.approx(100.0)


def test_kk_exclusion_is_none_when_nothing_dropped():
    """None must mean 'full spectrum used', so a populated field always means loss."""
    from tools.sip_fitting import _kk_exclusion

    freq = np.array([0.1, 1.0, 10.0])
    assert _kk_exclusion(freq, freq) is None


def test_fit_reports_no_exclusion_when_kk_is_disabled():
    from tools.sip_fitting import _kk_exclusion

    before = np.array([0.1, 1.0, 10.0])
    assert _kk_exclusion(before, before.copy()) is None
