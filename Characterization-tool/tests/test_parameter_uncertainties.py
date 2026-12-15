"""Tests for the standard errors reported alongside fitted SIP parameters.

Reporting tau or m with no interval invites them to be read as measurements,
and the agent that consumes these results has to be able to tell "no interval
was estimable" apart from "the interval is small". So the contract these tests
pin down is two-sided: a well-conditioned fit gets finite errors that actually
bracket the truth, and a fit that cannot support them reports None rather than
a plausible-looking number.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.drt.sip_analysis import (  # noqa: E402
    extract_pelton_parameters,
    generate_pelton_guess_sets,
    parameter_standard_errors,
    pelton_parameter_uncertainties,
    pelton_physical_bounds,
)
from src.drt.sip_models import (  # noqa: E402
    PeltonCCElement,
    PeltonColeColeModel,
    fit_pelton_cole_cole,
)

TRUE = {"z_dc": 120.0, "m": 0.15, "tau": 0.05, "c": 0.55}


def _synthetic_spectrum(noise_frac=0.002, seed=0):
    freq = np.logspace(-2, 3, 60)
    model = PeltonColeColeModel(
        z_dc=TRUE["z_dc"],
        elements=[PeltonCCElement("CC1", TRUE["m"], TRUE["tau"], TRUE["c"])],
    )
    z = model.predict_z(freq)
    rng = np.random.default_rng(seed)
    scale = noise_frac * np.abs(z)
    z = z + rng.normal(0, scale) + 1j * rng.normal(0, scale)
    return freq, z


def _fit(freq, z):
    bounds = pelton_physical_bounds(freq, z, 1)
    best = None
    for guess in generate_pelton_guess_sets(freq, z, 1):
        try:
            model = fit_pelton_cole_cole(freq, z, 1, guess, bounds)
        except Exception:
            continue
        rss = float(np.sum(np.abs(model.predict_z(freq) - z) ** 2))
        if best is None or rss < best[0]:
            best = (rss, model)
    assert best is not None, "no Pelton guess set converged on the synthetic spectrum"
    return best[1]


def test_errors_are_finite_and_positive_on_a_clean_fit():
    freq, z = _synthetic_spectrum()
    errors = parameter_standard_errors(_fit(freq, z))
    assert errors is not None
    assert errors.shape == (4,)                     # z_dc, m, log tau, c
    assert np.all(np.isfinite(errors)) and np.all(errors > 0)


def test_reported_intervals_bracket_the_true_parameters():
    freq, z = _synthetic_spectrum()
    model = _fit(freq, z)
    (m, tau, c), = extract_pelton_parameters(model)
    (m_std, tau_std, c_std), = pelton_parameter_uncertainties(model)

    # 3 sigma is a loose bracket on purpose: the point is that the error bars
    # are of the right order, not that this particular noise draw is typical.
    assert abs(m - TRUE["m"]) < 3 * m_std
    assert abs(tau - TRUE["tau"]) < 3 * tau_std
    assert abs(c - TRUE["c"]) < 3 * c_std


def test_tau_error_is_converted_out_of_log_space():
    freq, z = _synthetic_spectrum()
    model = _fit(freq, z)
    raw = parameter_standard_errors(model)
    (_, tau, _), = extract_pelton_parameters(model)
    (_, tau_std, _), = pelton_parameter_uncertainties(model)
    # sigma_tau = tau * sigma_log_tau; the raw slot is the log-space error.
    assert tau_std == pytest.approx(tau * raw[2], rel=1e-9)
    assert tau_std != pytest.approx(raw[2])


def test_noisier_data_widens_the_intervals():
    quiet = pelton_parameter_uncertainties(_fit(*_synthetic_spectrum(noise_frac=0.002)))
    noisy = pelton_parameter_uncertainties(_fit(*_synthetic_spectrum(noise_frac=0.02)))
    assert noisy[0][0] > quiet[0][0]        # chargeability
    assert noisy[0][1] > quiet[0][1]        # tau


def test_no_fit_result_reports_no_errors():
    """A model that was never fitted must not acquire error bars."""
    model = PeltonColeColeModel(
        z_dc=100.0, elements=[PeltonCCElement("CC1", 0.1, 0.01, 0.5)]
    )
    assert parameter_standard_errors(model) is None
    assert pelton_parameter_uncertainties(model) is None
