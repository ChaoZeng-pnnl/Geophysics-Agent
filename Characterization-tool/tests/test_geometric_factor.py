"""Tests for how the cell constant reaches a conductivity number.

The instrument states k in cm and multiplies (rho = k*R); the conversion code
divides, because sigma = K*(1/Z) with K = 1/k. Passing 2.85 where 0.351 was
meant is wrong by k^2 -- a factor of ~8 for the PNNL columns, in the plausible
direction and with nothing to flag it. These tests pin the reciprocal down
against measured numbers, and pin down the refusal to guess when k is unknown.
"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.drt.sip_analysis import conductivity_components_us_cm, phase_shift_mrad  # noqa: E402
from tools._geometry import resolve_geometric_factor  # noqa: E402

# One row of a PNNL column measurement and the conductivity the instrument
# spreadsheet reports for it (k = 2.85 cm).
R_OHM = 6589.469689
PSI_RAD = -0.050093
EXPECTED_SIGMA_REAL = 53.18137     # uS/cm
EXPECTED_SIGMA_IMAG = 2.666245     # uS/cm
K_CM = 2.85


def _z():
    return np.array([R_OHM * np.exp(1j * PSI_RAD)])


def test_reciprocal_convention_reproduces_the_instrument_spreadsheet():
    k_inv, _ = resolve_geometric_factor(geometric_factor_cm=K_CM)
    sigma_real, sigma_imag = conductivity_components_us_cm(_z(), k_inv)
    assert sigma_real[0] == pytest.approx(EXPECTED_SIGMA_REAL, rel=1e-5)
    assert sigma_imag[0] == pytest.approx(EXPECTED_SIGMA_IMAG, rel=1e-5)


def test_passing_k_as_if_it_were_the_reciprocal_is_wrong_by_k_squared():
    """The mistake this API guards against, stated as a number."""
    wrong_real, _ = conductivity_components_us_cm(_z(), K_CM)
    assert wrong_real[0] == pytest.approx(EXPECTED_SIGMA_REAL * K_CM**2, rel=1e-6)


def test_resistivity_follows_rho_equals_k_times_r():
    k_inv, geometry = resolve_geometric_factor(geometric_factor_cm=K_CM)
    rho_ohm_cm = R_OHM * geometry["geometric_factor_cm"]
    assert rho_ohm_cm == pytest.approx(18779.989, rel=1e-6)
    assert k_inv == pytest.approx(1 / K_CM)


def test_imaginary_conductivity_is_positive_for_a_negative_recorded_phase():
    """sigma'' = |sigma| sin(-psi): the sign convention of equations 2.6-2.7."""
    k_inv, _ = resolve_geometric_factor(geometric_factor_cm=K_CM)
    _, sigma_imag = conductivity_components_us_cm(_z(), k_inv)
    assert PSI_RAD < 0 and sigma_imag[0] > 0
    assert phase_shift_mrad(_z())[0] == pytest.approx(-PSI_RAD * 1e3)


def test_run_metadata_supplies_k_when_the_caller_does_not():
    k_inv, geometry = resolve_geometric_factor({"geometric_factor_cm": K_CM})
    assert k_inv == pytest.approx(1 / K_CM)
    assert geometry["source"] == "run metadata (set at upload)"


def test_caller_overrides_the_run_and_the_disagreement_is_reported():
    k_inv, geometry = resolve_geometric_factor(
        {"geometric_factor_cm": K_CM}, geometric_factor_cm=1.5
    )
    assert k_inv == pytest.approx(1 / 1.5)
    assert geometry["warnings"] and "differs" in geometry["warnings"][0]


def test_unknown_k_yields_nothing_rather_than_a_default():
    k_inv, geometry = resolve_geometric_factor({"series": "col11_10mMNaCl"})
    assert k_inv is None
    assert geometry["source"] == "not available"
    assert geometry["geometric_factor_cm"] is None


@pytest.mark.parametrize("bad", [0, -2.85, float("nan"), 1e6])
def test_implausible_cell_constants_are_rejected(bad):
    with pytest.raises(ValueError):
        resolve_geometric_factor(geometric_factor_cm=bad)


def test_contradictory_pair_is_rejected():
    with pytest.raises(ValueError, match="reciprocals"):
        resolve_geometric_factor(geometric_factor_cm=2.85, geometric_factor_cm_inv=2.85)


def test_consistent_pair_is_accepted():
    k_inv, _ = resolve_geometric_factor(
        geometric_factor_cm=2.85, geometric_factor_cm_inv=1 / 2.85
    )
    assert k_inv == pytest.approx(1 / 2.85)
