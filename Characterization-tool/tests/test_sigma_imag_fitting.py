"""Tests for fitting sigma''(f), and for refusing to claim an unresolved tau."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from src.drt.sigma_imag import (  # noqa: E402
    cole_cole_sigma_imag,
    fit_sigma_imag_spectrum,
)


def spectrum(f, d_sigma=1.5, tau_s=0.3, c=0.6, noise=0.0, seed=0):
    s = cole_cole_sigma_imag(f, d_sigma, tau_s, c)
    if noise:
        s = s + np.random.default_rng(seed).normal(0, noise, f.size)
    return s


class TestItRecoversAKnownRelaxation:
    def test_tau_is_recovered_from_a_clean_in_band_peak(self):
        f = np.logspace(-2, 2, 41)
        fit = fit_sigma_imag_spectrum(f, spectrum(f, tau_s=0.3, noise=0.002))
        assert fit.tau_s == pytest.approx(0.3, rel=0.05)
        assert fit.tau_is_identifiable

    def test_the_exponent_is_recovered(self):
        f = np.logspace(-2, 2, 41)
        fit = fit_sigma_imag_spectrum(f, spectrum(f, c=0.45, noise=0.002))
        assert fit.c == pytest.approx(0.45, abs=0.05)

    def test_a_different_tau_gives_a_different_answer(self):
        """Guards against returning the starting guess regardless of the data."""
        f = np.logspace(-2, 2, 41)
        slow = fit_sigma_imag_spectrum(f, spectrum(f, tau_s=1.0, noise=0.001))
        fast = fit_sigma_imag_spectrum(f, spectrum(f, tau_s=0.01, noise=0.001))
        assert slow.tau_s > 5 * fast.tau_s


class TestItRefusesToClaimAnUnresolvedTau:
    def test_a_peak_above_the_band_is_flagged_out_of_band(self):
        """The real failure mode here: 9 of 15 digitized spectra were still
        rising at the top measured frequency, so the relaxation is at or above
        it and tau is an extrapolation."""
        f = np.logspace(-2, 2, 41)          # peak at 1/(2 pi 1e-5) ~ 16 kHz
        fit = fit_sigma_imag_spectrum(f, spectrum(f, tau_s=1e-5, c=0.8))
        assert not fit.peak_in_band
        assert not fit.tau_is_identifiable
        assert any("outside" in w or "above" in w for w in fit.warnings)

    def test_a_wide_interval_disqualifies_tau_even_when_the_peak_is_in_band(self):
        """A peak inside the band is necessary but not sufficient. A nearly flat
        spectrum admits a peak almost anywhere, and the standard error says so."""
        f = np.logspace(-2, 2, 41)
        noisy = fit_sigma_imag_spectrum(f, spectrum(f, c=0.08, noise=0.05, seed=3))
        if noisy.peak_in_band and noisy.relative_tau_error is not None:
            assert (noisy.relative_tau_error > 0.5) == (not noisy.tau_is_identifiable)

    def test_identifiability_tracks_the_relative_error_threshold(self):
        f = np.logspace(-2, 2, 41)
        fit = fit_sigma_imag_spectrum(f, spectrum(f, noise=0.002))
        rel = fit.relative_tau_error
        assert rel is not None
        assert fit.tau_is_identifiable == (fit.peak_in_band and rel <= 0.5)

    def test_a_broad_relaxation_is_noted_but_not_disqualified(self):
        """c ~ 0.2 is ordinary in natural sediment. Treating broad as unresolved
        would reject almost every real spectrum."""
        f = np.logspace(-3, 3, 61)
        fit = fit_sigma_imag_spectrum(f, spectrum(f, c=0.2, noise=0.0005))
        assert fit.c < 0.3
        assert any("broad relaxation" in w for w in fit.warnings)
        assert fit.tau_is_identifiable, "a broad but well-located peak still constrains tau"


class TestBadInputIsRefused:
    @pytest.mark.parametrize("f,s,match", [
        ([1.0, 2.0], [0.1, 0.2], "at least 4"),
        ([0.0, 1.0, 2.0, 3.0], [0.1, 0.2, 0.3, 0.4], "must be positive"),
        ([1.0, 2.0, 3.0, 4.0], [0.0, 0.0, 0.0, 0.0], "no relaxation"),
        ([1.0, 2.0, 3.0], [0.1, 0.2], "differ in length"),
    ])
    def test_unusable_input_raises(self, f, s, match):
        with pytest.raises(ValueError, match=match):
            fit_sigma_imag_spectrum(f, s)

    def test_a_nan_is_refused_rather_than_fitted(self):
        f = np.logspace(-2, 2, 10)
        s = spectrum(f)
        s[3] = np.nan
        with pytest.raises(ValueError, match="finite"):
            fit_sigma_imag_spectrum(f, s)


class TestTheSeriesToolPassesIdentifiabilityThrough:
    """The series tool is what the agent actually calls, so the flag has to
    survive the wrapper, not merely exist in the module underneath it."""

    @staticmethod
    def _stub_table():
        import pandas as pd

        rows = []
        # One stage whose peak sits mid-band (tau resolvable) and one whose
        # relaxation is far above the top frequency (tau not resolvable).
        for stage, tau in (("resolved", 0.3), ("unresolved", 1e-6)):
            freqs = np.logspace(-2, 2, 41)
            for f, s in zip(freqs, cole_cole_sigma_imag(freqs, 1.5, tau, 0.7)):
                rows.append({
                    "series_key": "1", "stage": stage,
                    "frequency_hz": float(f), "sigma_imag": float(s),
                    "sigma_real_level": 500.0,
                    "digitization_method": "color_centroid", "marker_pixels": 100,
                })
        return pd.DataFrame(rows)

    def _run(self, monkeypatch):
        import tools.sigma_imag_fitting as mod
        import tools.dataset_registry as registry

        monkeypatch.setattr(
            registry, "load_digitized_spectra",
            lambda series, run_id=None: (self._stub_table(), {"series": series}),
        )
        return mod.fit_sigma_imag_series_tool("stub")

    def test_an_unresolved_stage_is_reported_as_unresolved(self, monkeypatch):
        result = self._run(monkeypatch)
        by_stage = {s.stage: s for s in result.stages}
        assert by_stage["unresolved"].tau_is_identifiable is False, (
            "the wrapper claimed tau for a spectrum whose peak is far above the band"
        )

    def test_a_resolved_stage_is_still_reported_as_resolved(self, monkeypatch):
        result = self._run(monkeypatch)
        by_stage = {s.stage: s for s in result.stages}
        assert by_stage["resolved"].tau_is_identifiable is True

    def test_the_count_matches_the_per_stage_flags(self, monkeypatch):
        result = self._run(monkeypatch)
        assert result.n_with_identifiable_tau == sum(
            1 for s in result.stages if s.tau_is_identifiable
        )
        assert result.n_with_identifiable_tau == 1

    def test_chargeability_is_computed_from_the_sigma_real_level(self, monkeypatch):
        result = self._run(monkeypatch)
        for stage in result.stages:
            assert stage.chargeability is not None and stage.chargeability > 0


class TestChargeabilityMeansWhatTheForwardModelMeans:
    """The series tool used to report sigma''_peak / sigma' as chargeability and
    describe it as the forward model's m. For a Cole-Cole that ratio is about
    m/(1-m) * tan(c*pi/4)/2: on the apatite column 10-41x smaller than m, by a
    factor that moved with the spectral width."""

    M_TRUE = 0.04
    SIGMA_0 = 500.0

    def _series(self, monkeypatch, widths):
        import pandas as pd
        import tools.dataset_registry as registry
        import tools.sigma_imag_fitting as mod

        d_sigma = self.M_TRUE * self.SIGMA_0 / (1 - self.M_TRUE)
        rows = []
        for c in widths:
            freqs = np.logspace(-2, 3, 51)
            for f, s in zip(freqs, cole_cole_sigma_imag(freqs, d_sigma, 0.05, c)):
                rows.append({"series_key": "1", "stage": f"c{c}", "frequency_hz": float(f),
                             "sigma_imag": float(s), "sigma_real_level": self.SIGMA_0,
                             "digitization_method": "color_centroid", "marker_pixels": 100})
        table = pd.DataFrame(rows)
        monkeypatch.setattr(registry, "load_digitized_spectra",
                            lambda series, run_id=None: (table, {"series": series}))
        return {s.stage: s for s in mod.fit_sigma_imag_series_tool("stub").stages}

    def test_it_recovers_the_seigel_chargeability(self, monkeypatch):
        stage = self._series(monkeypatch, [0.6])["c0.6"]
        assert stage.chargeability == pytest.approx(self.M_TRUE, rel=0.02)

    def test_spectral_width_does_not_change_it(self, monkeypatch):
        stages = self._series(monkeypatch, [0.3, 0.8])
        broad, narrow = stages["c0.3"], stages["c0.8"]
        assert broad.chargeability == pytest.approx(narrow.chargeability, rel=0.05)
        # ...whereas the old quantity moves by a factor of ~2.5 at the same m.
        assert narrow.peak_loss_ratio / broad.peak_loss_ratio > 2.0

    def test_the_peak_ratio_follows_the_cole_cole_relation(self, monkeypatch):
        stage = self._series(monkeypatch, [0.5])["c0.5"]
        m = self.M_TRUE
        expected = m / (1 - m) * math.tan(0.5 * math.pi / 4) / 2
        assert stage.peak_loss_ratio == pytest.approx(expected, rel=0.03)

    def test_the_error_propagates_from_the_relaxation_strength(self):
        from tools.sigma_imag_fitting import seigel_chargeability

        m, std = seigel_chargeability(d_sigma=20.0, d_sigma_std=2.0, sigma_0=480.0)
        assert m == pytest.approx(20.0 / 500.0)
        assert std == pytest.approx(2.0 * 480.0 / 500.0 ** 2)
        assert seigel_chargeability(20.0, None, 480.0)[1] is None
