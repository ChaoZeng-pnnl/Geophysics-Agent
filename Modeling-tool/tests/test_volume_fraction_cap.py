"""A precipitate cannot fill more than the pore space that holds it.

couple_phreeqc_to_sip converts mol/L precipitated into a pore volume fraction
and feeds that to the pore-network model. The conversion used a bare
`volume_fraction = min(volume_fraction, 0.99)` with the comment "physical upper
bound", which is where this finding comes from: past 1.0 the three inputs
(moles, porosity, molar volume) contradict each other, and the cap does not
reconcile them -- it turns an impossible input into "pore space almost entirely
filled", computes a tau shift from that, and returns it with nothing saying the
number came from the cap rather than from the mass balance.

One correction to the original review note, which claimed this clamp is "what
kept the 1000x error from ever looking impossible". It is not. At the
concentrations these columns run, the 1000x mmol/mol error took Mackinawite to
2.76e-02 mol/L, which is a volume fraction of ~1.6e-03 at porosity 0.35 -- three
orders of magnitude below the cap. The cap never fired, so it masked nothing;
the 1000x bug had to be caught by the mass balance instead, which is what
test_precipitation_amounts.py does. What the cap does do is report a capped
number as though it had been computed, and that is the defect fixed here.

Reaching the cap takes an input that is wrong by much more than 1000x, or a
porosity entered an order of magnitude too low -- both covered below.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.phreeqc_tools import MINERAL_MOLAR_VOLUMES_M3_MOL  # noqa: E402
from tools.sip_mechanistic import couple_phreeqc_to_sip  # noqa: E402

VM_MACKINAWITE = MINERAL_MOLAR_VOLUMES_M3_MOL["Mackinawite"]

BASE = dict(
    mineral="Mackinawite",
    baseline_pore_radius_m=1e-5,
    baseline_pore_radius_std_m=3e-6,
    baseline_porosity=0.35,
    fluid_conductivity_sm=0.015,
    ionic_strength_mol_l=1e-3,
)


def _moles_for_volume_fraction(vf: float, porosity: float = 0.35) -> float:
    """Invert vf = mol/L x Vm x 1000 / porosity."""
    return vf * porosity / (VM_MACKINAWITE * 1000.0)


class TestImpossibleInputFailsLoudly:
    def test_more_precipitate_than_pore_volume_raises(self):
        moles = _moles_for_volume_fraction(1.4)
        with pytest.raises(ValueError, match="more than the pore volume"):
            couple_phreeqc_to_sip(moles_precipitated_mol_l=moles, **BASE)

    def test_a_1000x_unit_error_is_not_what_this_guard_catches(self):
        """States the limit of this fix, so the review note is not repeated.

        5 mg/L of Fe is 8.95e-05 mol/L; misread as mmol it becomes 8.95e-02,
        a volume fraction of ~5e-03. The guard does not fire, and should not:
        that error is the mass balance's to catch, not this one's.
        """
        off_by_1000 = 8.95e-05 * 1000.0
        result = couple_phreeqc_to_sip(moles_precipitated_mol_l=off_by_1000, **BASE)
        assert result.volume_fraction_capped is False
        assert result.volume_fraction_computed < 0.01

    def test_an_input_wrong_by_enough_does_raise(self):
        """1e6 times a realistic amount puts it past the pore volume."""
        with pytest.raises(ValueError, match="more than the pore volume"):
            couple_phreeqc_to_sip(moles_precipitated_mol_l=8.95e-05 * 1e6, **BASE)

    def test_the_error_names_the_inputs_to_check(self):
        moles = _moles_for_volume_fraction(2.0)
        with pytest.raises(ValueError) as exc:
            couple_phreeqc_to_sip(moles_precipitated_mol_l=moles, **BASE)
        msg = str(exc.value)
        assert "mol/L" in msg and "mmol/L" in msg
        assert "baseline_porosity" in msg

    def test_low_porosity_reaches_the_limit_sooner(self):
        """The limit is the pore volume, not an absolute amount."""
        moles = _moles_for_volume_fraction(0.5, porosity=0.35)
        inputs = dict(BASE, baseline_porosity=0.05)
        with pytest.raises(ValueError):
            couple_phreeqc_to_sip(moles_precipitated_mol_l=moles, **inputs)


class TestCapIsRecordedWhenItApplies:
    def test_a_fraction_between_the_cap_and_one_is_reported_as_capped(self):
        moles = _moles_for_volume_fraction(0.995)
        result = couple_phreeqc_to_sip(moles_precipitated_mol_l=moles, **BASE)
        assert result.volume_fraction_capped is True
        assert result.volume_fraction_computed == pytest.approx(0.99)
        assert result.volume_fraction_uncapped == pytest.approx(0.995, rel=1e-3)

    def test_the_cap_appears_in_the_limitations_the_reader_sees(self):
        moles = _moles_for_volume_fraction(0.995)
        result = couple_phreeqc_to_sip(moles_precipitated_mol_l=moles, **BASE)
        assert any("capped at 0.99" in lim for lim in result.limitations)

    def test_an_ordinary_amount_is_not_capped_and_the_two_agree(self):
        moles = _moles_for_volume_fraction(0.02)
        result = couple_phreeqc_to_sip(moles_precipitated_mol_l=moles, **BASE)
        assert result.volume_fraction_capped is False
        assert result.volume_fraction_uncapped == pytest.approx(
            result.volume_fraction_computed
        )
        assert not any("capped" in lim for lim in result.limitations)

    def test_a_realistic_amount_still_produces_a_prediction(self):
        """The guard must not have made the ordinary path raise."""
        result = couple_phreeqc_to_sip(moles_precipitated_mol_l=8.95e-05, **BASE)
        assert result.volume_fraction_capped is False
        assert result.volume_fraction_computed < 1e-3
        assert result.predicted_tau_s > 0
        assert result.hypothesis_statement

    def test_zero_precipitation_is_not_an_error(self):
        result = couple_phreeqc_to_sip(moles_precipitated_mol_l=0.0, **BASE)
        assert result.volume_fraction_computed == 0.0
        assert result.volume_fraction_capped is False
