"""A second relaxation in sigma'': kept when BIC demands it, and kept out of m.

Found on the real spectra (figure 6a: one Cole-Cole term, R^2 0-0.9) and on the
synthetic column, where a single term absorbed a relaxation above the band and
inflated d_sigma -- and with it Seigel m -- by a salinity-dependent factor.
"""
import math

import numpy as np
import pytest

from src.drt.sigma_imag import cole_cole_sigma_imag as cc
from src.drt.sigma_imag import fit_sigma_imag_spectrum

F = 10 ** np.linspace(-2, 2, 33)
MAIN = cc(F, 1.0, 1 / (2 * np.pi * 0.3), 0.4)        # main relaxation: d_sigma = 1, peak 0.3 Hz


def _spectrum(amp, peak_hz, noise=0.01, seed=7):
    rng = np.random.default_rng(seed)
    second = cc(F, amp, 1 / (2 * np.pi * peak_hz), 0.6) if amp else 0.0
    return (MAIN + second) * (1 + noise * rng.standard_normal(F.size))


def test_a_single_relaxation_stays_one_term():
    fit = fit_sigma_imag_spectrum(F, _spectrum(0.0, 40))
    assert fit.n_terms == 1 and fit.d_sigma_one_term is None
    assert fit.d_sigma == pytest.approx(1.0, rel=0.05)


@pytest.mark.parametrize("peak_hz", [40, 300])
def test_a_second_relaxation_is_kept_out_of_the_main_amplitude(peak_hz):
    fit = fit_sigma_imag_spectrum(F, _spectrum(0.8, peak_hz))
    assert fit.n_terms == 2 and fit.delta_bic_two_terms > 10
    assert fit.d_sigma == pytest.approx(1.0, rel=0.05)
    assert fit.d_sigma_one_term > 2.0                   # what a single term would have reported
    assert fit.peak_frequency_hz == pytest.approx(0.3, rel=0.25)
    assert any("second relaxation is present" in w for w in fit.warnings)


def test_a_weak_second_term_gives_a_wide_error_not_a_confident_wrong_value():
    fit = fit_sigma_imag_spectrum(F, _spectrum(0.05, 40))
    assert fit.d_sigma_std is not None
    assert abs(fit.d_sigma - 1.0) <= 2 * fit.d_sigma_std


def test_the_tool_reports_the_model_choice():
    from tools.sigma_imag_fitting import fit_sigma_imag_spectrum_tool
    out = fit_sigma_imag_spectrum_tool(list(F), list(_spectrum(0.8, 40)))
    assert out.n_terms == 2 and out.second_tau_s is not None
    assert out.second_tau_s == pytest.approx(1 / (2 * math.pi * 40), rel=0.5)
