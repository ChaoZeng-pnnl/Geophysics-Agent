"""Which fitted term a stage is reported by, on the spectra where it went wrong.

Found 2026-11-10 reading the agent's SMI answer (PNNL-30440 Fig 3.48, digitized):

- day 55 peaks at 0.26 Hz like day 46, but was fitted as a flat c = 0.06 term at
  1e-5 Hz plus a small 0.39 Hz term, so the stage was called "unusable" and its
  chargeability came from an extrapolated amplitude 3.5x day 46's;
- day 15 peaks at 0.25 Hz, but the broad 22 Hz term won on in-band area, so its
  tau (7 ms) was declared "a different relaxation" and dropped from the trend.

Points: tests/data/smi_fig348_days15_46_55.csv (copied from report/pnnl_smi/out).
"""
import csv
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import pytest

from src.drt.sigma_imag import cole_cole_sigma_imag as cc
from src.drt.sigma_imag import fit_sigma_imag_spectrum

DATA = Path(__file__).parent / "data" / "smi_fig348_days15_46_55.csv"


def _stages():
    by = defaultdict(list)
    with open(DATA) as fh:
        for r in csv.DictReader(fh):
            by[r["stage"]].append((float(r["frequency_hz"]), float(r["sigma_imag_uScm"])))
    out = {}
    for stage, pts in by.items():
        pts.sort()
        out[stage] = tuple(map(np.array, zip(*pts)))
    return out


@pytest.fixture(scope="module")
def fits():
    return {stage: fit_sigma_imag_spectrum(f, s) for stage, (f, s) in _stages().items()}


def test_day55_is_fitted_like_day46_it_resembles(fits):
    d46, d55 = fits["day46"], fits["day55"]
    assert d55.tau_is_identifiable
    assert d55.c >= 0.1
    # Its peak lies near the measured 0.26 Hz maximum, not decades below the band.
    assert 0.05 <= d55.peak_frequency_hz <= 0.5
    # The two spectra nearly coincide, so their main amplitudes must too.
    assert d55.d_sigma == pytest.approx(d46.d_sigma, rel=0.15)


def test_day15_is_reported_by_its_low_frequency_relaxation_and_flagged(fits):
    d15 = fits["day15"]
    assert d15.n_terms == 2
    assert d15.main_term_ambiguous
    assert 0.03 <= d15.peak_frequency_hz <= 0.5            # measured maximum is at 0.25 Hz
    assert any("not unique" in w for w in d15.warnings)


def test_a_flat_background_term_is_not_allowed(fits):
    for fit in fits.values():
        assert fit.c >= 0.1
        if fit.second_c is not None:
            assert fit.second_c >= 0.1


F = 10 ** np.linspace(-2, 2, 33)


def test_two_in_band_terms_report_the_lower_frequency_one_even_if_it_is_shorter():
    # A narrow 40 Hz term is taller than the broad 0.3 Hz relaxation of interest.
    rng = np.random.default_rng(3)
    s = (cc(F, 1.0, 1 / (2 * np.pi * 0.3), 0.4) + cc(F, 0.8, 1 / (2 * np.pi * 40), 0.6)) \
        * (1 + 0.01 * rng.standard_normal(F.size))
    fit = fit_sigma_imag_spectrum(F, s)
    assert fit.n_terms == 2 and fit.main_term_ambiguous
    assert fit.peak_frequency_hz == pytest.approx(0.3, rel=0.3)


def test_a_term_with_no_amplitude_is_not_a_second_relaxation():
    s = cc(F, 1.5, 0.3, 0.7)                     # one clean relaxation, no noise
    fit = fit_sigma_imag_spectrum(F, s)
    assert fit.n_terms == 1
    assert fit.tau_s_std is not None and fit.tau_is_identifiable


def test_a_small_in_band_term_does_not_displace_a_relaxation_above_the_band():
    rng = np.random.default_rng(5)
    s = cc(F, 1.5, 1e-6, 0.7) * (1 + 0.01 * rng.standard_normal(F.size))
    fit = fit_sigma_imag_spectrum(F, s)
    assert not fit.tau_is_identifiable
    assert not fit.main_term_ambiguous
