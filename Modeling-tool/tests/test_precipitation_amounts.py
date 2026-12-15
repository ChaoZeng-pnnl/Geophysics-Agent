"""Tests for the precipitation amounts PHREEQC reports.

Two bugs motivate these, both of which produced a confidently wrong number
rather than an error, and both of which fed couple_phreeqc_to_sip and changed
the mechanistic verdict:

  1. phreeqpython's Solution.total() returns mmol/kgw, not mol/kgw, so every
     amount was 1000x too large. A solution holding 5 mg/L Fe (8.95e-05 mol/L)
     reported 2.8e-02 mol/L of Mackinawite -- roughly 300x more iron than was
     in the water. Nothing downstream noticed: couple_phreeqc_to_sip turned it
     into a volume fraction of ~1.6e-03 and predicted a SIP shift from it, all
     of it dimensionally plausible. The mass balance below is the only place
     this is catchable, which is why these tests compare against the dissolved
     inventory rather than asserting a range.

  2. The amount is recovered from an Fe/S mass balance, so a mineral limited by
     any other element could not be quantified -- and was reported as 0.0,
     which reads as "equilibrated, precipitated nothing". Calcite at pH 8.5
     precipitated to saturation and came back as 0.0.

The first class of bug is caught by comparing against the dissolved inventory:
you cannot precipitate more iron than the solution contains. The second by
asserting None, never 0.0, for a mineral the balance does not follow.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.phreeqc_tools import (  # noqa: E402
    MINERAL_MOLAR_VOLUMES_M3_MOL,
    simulate_equilibrium_precipitation,
)

# Atomic weight of iron, for converting the mg/L input to a molar inventory.
_FE_G_MOL = 55.845


def _fe_mol_per_l(mg_per_l: float) -> float:
    return mg_per_l / _FE_G_MOL / 1000.0


class TestAmountsRespectTheDissolvedInventory:
    """The 1000x unit error, pinned against conservation of mass."""

    def test_mackinawite_cannot_exceed_the_iron_in_solution(self):
        ferrous_mg_l = 5.0
        result = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=ferrous_mg_l, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )

        amount = result.amounts_precipitated_mol_L["Mackinawite"]
        inventory = _fe_mol_per_l(ferrous_mg_l)          # 8.95e-05 mol/L

        assert amount is not None, "Mackinawite is an Fe mineral; it must be tracked"
        assert amount > 0.0, "Mackinawite is supersaturated here and must precipitate"
        # FeS is 1 Fe per formula unit, so the amount is bounded by the Fe present.
        assert amount <= inventory * 1.01, (
            f"reported {amount:.3e} mol/L of Mackinawite from {inventory:.3e} mol/L "
            "of dissolved Fe -- more iron precipitated than the solution holds, "
            "which is the mmol/mol confusion in Solution.total()"
        )

    def test_amount_is_millimolar_scale_not_molar(self):
        """A guard on the order of magnitude, independent of the bound above."""
        result = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )
        amount = result.amounts_precipitated_mol_L["Mackinawite"]
        assert 1e-9 < amount < 1e-3, (
            f"{amount:.3e} mol/L is outside the plausible range for a 5 mg/L Fe "
            "solution; a result near 1e-2 means the mmol->mol conversion was lost"
        )

    def test_total_iron_across_minerals_is_conserved(self):
        """Several Fe phases equilibrated in sequence still cannot invent iron."""
        ferrous_mg_l = 5.0
        result = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=ferrous_mg_l, sulfide_mg_l=2.0,
        )
        tracked = {
            mineral: amount
            for mineral, amount in result.amounts_precipitated_mol_L.items()
            if amount is not None
        }
        assert tracked, "the default mineral set is all Fe phases; some must be tracked"
        assert sum(tracked.values()) <= _fe_mol_per_l(ferrous_mg_l) * 1.01, (
            f"the Fe phases sum to {sum(tracked.values()):.3e} mol/L from "
            f"{_fe_mol_per_l(ferrous_mg_l):.3e} mol/L of dissolved Fe: {tracked}"
        )

    def test_volume_fraction_from_the_amount_stays_physical(self):
        """The number's consumer: Vf = n * Vm * 1000 / porosity must stay << 1.

        This is the assertion the 0.99 clamp in couple_phreeqc_to_sip used to
        hide. At the true amount a 5 mg/L Fe solution yields Vf ~ 1e-06.
        """
        result = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )
        amount = result.amounts_precipitated_mol_L["Mackinawite"]
        volume_fraction = amount * MINERAL_MOLAR_VOLUMES_M3_MOL["Mackinawite"] * 1000.0 / 0.35
        assert volume_fraction < 1e-3, (
            f"Vf = {volume_fraction:.3e} for a trace-iron solution; anything "
            "approaching 1 means the amount is overstated by orders of magnitude"
        )


class TestUntrackedMineralsAreNotReportedAsZero:
    """The false zero: None means 'not counted', 0.0 means 'none precipitated'."""

    def test_calcite_amount_is_none_not_zero(self):
        result = simulate_equilibrium_precipitation(
            ph=8.5, ca_mg_l=400.0, alkalinity_mg_l_as_caco3=500.0,
            minerals_to_allow=["Calcite"],
        )

        assert result.amounts_precipitated_mol_L["Calcite"] is None, (
            "Calcite is limited by Ca, which the Fe/S balance does not follow; "
            "reporting 0.0 states that nothing precipitated"
        )
        assert "Calcite" in result.minerals_not_tracked

    def test_calcite_still_equilibrates_while_being_unquantified(self):
        """Not tracking the amount must not mean skipping the chemistry."""
        result = simulate_equilibrium_precipitation(
            ph=8.5, ca_mg_l=400.0, alkalinity_mg_l_as_caco3=500.0,
            minerals_to_allow=["Calcite"],
        )

        assert "Calcite" not in result.minerals_skipped
        calcite_si = next(
            (s.SI for s in result.final_saturation_indices if s.mineral == "Calcite"),
            None,
        )
        assert calcite_si is not None, "Calcite SI must still be reported"
        assert calcite_si == pytest.approx(0.0, abs=1e-3), (
            "Calcite was supersaturated and allowed to precipitate, so the final "
            f"SI should sit at equilibrium, got {calcite_si}"
        )
        # The chemistry moved even though the amount is unquantified.
        assert (
            result.final_aqueous_state.ionic_strength_mol_L
            < result.initial_aqueous_state.ionic_strength_mol_L
        )

    def test_iron_minerals_are_still_tracked(self):
        """The not-tracked list must not swallow the phases the balance follows."""
        result = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite", "Siderite"],
        )
        assert result.minerals_not_tracked == []
        for mineral in ("Mackinawite", "Siderite"):
            assert result.amounts_precipitated_mol_L[mineral] is not None


class TestMineralsAbsentFromTheDatabase:
    """A phase the database does not define is skipped, and says so."""

    def test_skipped_minerals_are_reported(self):
        result = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
        )
        # vitens.dat (the default) has no Ferrihydrite or Lepidocrocite.
        for mineral in result.minerals_skipped:
            assert result.amounts_precipitated_mol_L[mineral] is None, (
                f"{mineral} was never equilibrated, so it cannot carry an amount"
            )

    def test_a_skipped_mineral_is_never_reported_as_zero(self):
        result = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite", "Ferrihydrite"],
        )
        if "Ferrihydrite" in result.minerals_skipped:
            assert result.amounts_precipitated_mol_L["Ferrihydrite"] is None
        # Either way the mineral that is present must still have been quantified.
        assert result.amounts_precipitated_mol_L["Mackinawite"] is not None


class TestDissolvedTotalsUseTheRightAccessor:
    """phreeqpython's Solution.total() sums only the species it matches by name
    and misses complexes; total_element() is the real dissolved total.

    This is not cosmetic. The amounts here are differences between a before and
    an after snapshot, so an accessor that under-reports whenever an element is
    complexed manufactures an apparent loss from solution -- that is, a
    precipitation event that never happened -- and couple_phreeqc_to_sip turns
    it into a predicted SIP shift.
    """

    def test_total_under_reports_a_complexed_element(self):
        from phreeqpython import PhreeqPython
        from tools.phreeqc_tools import _DATABASE

        pp = PhreeqPython(database=_DATABASE)
        sol = pp.add_solution({
            "units": "mg/l", "temp": 20.0, "pH": 7.2, "pe": -3.0,
            "Fe(2)": 5.0, "S(-2)": 3.0, "S(6)": 960.0,
            "Ca": 200.0, "Na": 500.0, "Cl": 200.0,
        })
        assert sol.total_element("S") > sol.total("S"), (
            "expected sulfate complexes (CaSO4, NaSO4-) to be invisible to total()"
        )

    def test_no_phantom_siderite_without_any_carbon(self):
        """The observable consequence. This water has no carbon, so FeCO3 cannot
        form; under total() the sulfide-complexed iron looks like iron lost from
        solution and Siderite is reported at ~5e-05 mol/L."""
        result = simulate_equilibrium_precipitation(
            ph=7.2, temp_c=20.0, pe=-3.0, ferrous_mg_l=5.0, sulfide_mg_l=3.0,
            sulfate_mg_l=960.0, ca_mg_l=200.0, na_mg_l=500.0, cl_mg_l=200.0,
        )
        siderite = result.amounts_precipitated_mol_L.get("Siderite")
        assert siderite == 0.0, (
            f"Siderite is FeCO3 and this solution has no carbon, so nothing can "
            f"precipitate; got {siderite}"
        )
