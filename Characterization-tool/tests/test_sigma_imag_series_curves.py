"""The series fit must carry what a "points with the fitted curve" plot needs.

Found 2026-11-09: asked to plot sigma'' against frequency for every stage of a
digitized series with the fitted curve, the agent refused. fit_sigma_imag_series
returned parameters only, and the tools that return points reject this series
kind. Each stage now carries its points and the fitted curve on a smooth grid.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from src.drt.sigma_imag import cole_cole_sigma_imag  # noqa: E402

FREQS = np.logspace(-2, 2, 33)


def _table(two_terms=False):
    rows = []
    s = cole_cole_sigma_imag(FREQS, 1.5, 0.3, 0.6)
    if two_terms:
        s = s + cole_cole_sigma_imag(FREQS, 0.8, 3e-3, 0.7)
    for f, v in zip(FREQS[::-1], s[::-1]):        # stored out of order on purpose
        rows.append({"series_key": "1", "stage": "day10", "frequency_hz": float(f),
                     "sigma_imag": float(v), "sigma_real_level": 500.0,
                     "digitization_method": "color_centroid", "marker_pixels": 100})
    return pd.DataFrame(rows)


def _stage(monkeypatch, two_terms=False):
    import tools.dataset_registry as registry
    import tools.sigma_imag_fitting as mod
    monkeypatch.setattr(registry, "load_digitized_spectra",
                        lambda series, run_id=None: (_table(two_terms), {"series": series}))
    return mod.fit_sigma_imag_series_tool("stub").stages[0]


def test_the_measured_points_are_returned_in_frequency_order(monkeypatch):
    st = _stage(monkeypatch)
    assert len(st.frequency_hz) == len(st.sigma_imag) == FREQS.size
    assert st.frequency_hz == sorted(st.frequency_hz)
    np.testing.assert_allclose(st.sigma_imag, cole_cole_sigma_imag(
        np.array(st.frequency_hz), 1.5, 0.3, 0.6), rtol=1e-3)


def test_the_curve_spans_the_band_and_matches_the_points(monkeypatch):
    st = _stage(monkeypatch)
    f = np.array(st.curve_frequency_hz)
    assert len(f) == len(st.curve_sigma_imag) == 60
    np.testing.assert_allclose([f[0], f[-1]], [FREQS[0], FREQS[-1]], rtol=1e-3)
    on_points = np.interp(np.log10(st.frequency_hz), np.log10(f), st.curve_sigma_imag)
    np.testing.assert_allclose(on_points, st.sigma_imag, rtol=0.02)


def test_with_two_terms_the_curve_is_their_sum_and_main_is_one(monkeypatch):
    st = _stage(monkeypatch, two_terms=True)
    assert st.n_terms == 2
    total, main = np.array(st.curve_sigma_imag), np.array(st.curve_sigma_imag_main)
    assert np.all(total >= main - 1e-12) and np.max(total - main) > 0.05 * np.max(total)


def test_with_one_term_main_equals_the_curve(monkeypatch):
    st = _stage(monkeypatch)
    assert st.n_terms == 1
    assert st.curve_sigma_imag == st.curve_sigma_imag_main
