"""Points resampled from a smoothing fit are not independent measurements.

Found 2026-11-10 reading the agent's SMI answer: every Fig 3.48 point is
`polyfit_interpolated` (sigma' tan(phi) from two polynomials, resampled at 8 per
decade), yet the fit treated 32 grid points as 32 readings. Day 15's tau came out
at +/-3%, and a delta BIC of 132 was quoted as evidence for a second relaxation.
The curve carries about 10 independent values, so the errors are scaled by
sqrt(32/10) and the BIC is said to overstate the evidence.
"""
import math

import numpy as np
import pandas as pd
import pytest

from src.drt.sigma_imag import cole_cole_sigma_imag as cc
from src.drt.sigma_imag import fit_sigma_imag_spectrum

F = 10 ** np.linspace(-2, 2, 32)


def _spectrum(seed=11):
    rng = np.random.default_rng(seed)
    return (cc(F, 1.0, 1 / (2 * np.pi * 0.3), 0.4) + cc(F, 0.8, 1 / (2 * np.pi * 300), 0.6)) \
        * (1 + 0.01 * rng.standard_normal(F.size))


def test_errors_scale_with_the_independent_values_the_points_carry():
    s = _spectrum()
    raw = fit_sigma_imag_spectrum(F, s)
    fewer = fit_sigma_imag_spectrum(F, s, n_independent=8)
    factor = math.sqrt(32 / 8)
    assert fewer.error_scale == pytest.approx(factor, rel=1e-3)
    assert fewer.tau_s == pytest.approx(raw.tau_s)              # the estimate does not move
    assert fewer.tau_s_std == pytest.approx(raw.tau_s_std * factor, rel=1e-6)
    assert fewer.d_sigma_std == pytest.approx(raw.d_sigma_std * factor, rel=1e-6)
    assert any("independent values" in w for w in fewer.warnings)


def test_the_scaled_error_decides_identifiability():
    s = _spectrum()
    raw = fit_sigma_imag_spectrum(F, s)
    # Choose n_independent so the scaled relative error just exceeds the 50% gate.
    n_ind = max(4, int(32 * (raw.relative_tau_error / 0.55) ** 2))
    scaled = fit_sigma_imag_spectrum(F, s, n_independent=n_ind)
    assert scaled.relative_tau_error == pytest.approx(
        raw.relative_tau_error * math.sqrt(32 / n_ind), rel=1e-6)
    assert scaled.tau_is_identifiable is (scaled.relative_tau_error <= 0.5)


def test_no_scaling_when_every_point_is_independent():
    s = _spectrum()
    assert fit_sigma_imag_spectrum(F, s, n_independent=40).error_scale == 1.0
    assert fit_sigma_imag_spectrum(F, s).error_scale == 1.0


def test_too_few_independent_values_is_refused():
    with pytest.raises(ValueError, match="n_independent"):
        fit_sigma_imag_spectrum(F, _spectrum(), n_independent=3)


def _table(method):
    rows = []
    for stage in ("day10", "day20"):
        for f, v in zip(F, _spectrum()):
            rows.append({"series_key": "1", "stage": stage, "frequency_hz": float(f),
                         "sigma_imag": float(v), "sigma_real_level": 60.0,
                         "digitization_method": method, "marker_pixels": 0})
    return pd.DataFrame(rows)


def _run(monkeypatch, method, **kwargs):
    import tools.dataset_registry as registry
    import tools.sigma_imag_fitting as mod
    monkeypatch.setattr(registry, "load_digitized_spectra",
                        lambda series, run_id=None: (_table(method), {"series": series}))
    return mod.fit_sigma_imag_series_tool("stub", **kwargs)


def test_the_series_tool_scales_interpolated_stages_and_says_so(monkeypatch):
    out = _run(monkeypatch, "polyfit_interpolated")
    for st in out.stages:
        assert st.independent_points == 10
        assert st.error_scale == pytest.approx(math.sqrt(32 / 10), rel=1e-3)
    assert any("resampled from a smoothing fit" in l for l in out.limitations)


def test_the_caller_can_say_how_many_independent_values_there_are(monkeypatch):
    out = _run(monkeypatch, "polyfit_interpolated", independent_points_per_stage=16)
    assert all(st.error_scale == pytest.approx(math.sqrt(2), rel=1e-3) for st in out.stages)


def test_marker_by_marker_points_are_not_scaled(monkeypatch):
    out = _run(monkeypatch, "color_centroid")
    assert all(st.error_scale == 1.0 and st.independent_points == 32 for st in out.stages)
    assert not any("resampled" in l for l in out.limitations)
