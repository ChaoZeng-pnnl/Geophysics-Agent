"""Tests for the difference between "we computed nothing" and "the answer is zero".

Three P1 findings, one theme: the tool knew something it did not pass on, and
the caller's only reasonable reading of the silence was wrong.

  - A mineral whose SI could not be computed was dropped from the list, which
    looks exactly like a mineral that is undersaturated.
  - The ionic-strength proxy was labelled a fluid conductivity change.
  - Each mineral is equilibrated in its own sequential equalize() call, so a
    phase can be re-supersaturated by a later one. Its recorded amount is then
    neither an equilibrium nor a kinetic quantity, and nothing said so.
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools.phreeqc_tools import (  # noqa: E402
    _SI_EQUILIBRIUM_TOL,
    _TARGET_MINERALS,
    run_phreeqc_speciation,
    simulate_equilibrium_precipitation,
)


class TestUncomputedSaturationIndices:
    def test_minerals_without_an_si_are_named(self):
        """A trace Fe/S solution can say nothing about the carbonates."""
        r = run_phreeqc_speciation(ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0)

        computed = {s.mineral for s in r.saturation_indices}
        unavailable = {u.mineral for u in r.saturation_indices_unavailable}

        assert computed, "Mackinawite and Pyrite are computable here"
        assert unavailable, (
            "no Ca, Mg or C is present, so the carbonates cannot have an SI — "
            "they must be reported as unavailable, not simply omitted"
        )
        assert not computed & unavailable, "a mineral cannot be in both lists"
        # Every mineral asked for is accounted for in one list or the other.
        # Compared against the target list itself, so adding a mineral to that
        # list does not silently make this assertion vacuous or wrong.
        assert computed | unavailable == set(_TARGET_MINERALS)

    def test_every_unavailable_mineral_carries_a_reason(self):
        r = run_phreeqc_speciation(ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0)
        for u in r.saturation_indices_unavailable:
            assert u.reason in {"no_value_returned", "engine_error"}, u.reason

    def test_an_unavailable_si_is_not_a_negative_si(self):
        """The guard against the misreading: absent must not mean SI < 0."""
        r = run_phreeqc_speciation(ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0)
        unavailable = {u.mineral for u in r.saturation_indices_unavailable}
        assert unavailable, "this fixture is pointless if everything computed"
        # Nothing unavailable may leak into either SI-bearing list.
        assert not (unavailable & set(r.supersaturated_minerals))
        assert not (unavailable & {s.mineral for s in r.saturation_indices})

    def test_precipitation_result_reports_them_too(self):
        p = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )
        assert p.final_saturation_indices_unavailable, (
            "the final SI sweep covers all target minerals, several of which "
            "cannot be computed for this solution"
        )


class TestIonicStrengthProxyIsLabelledHonestly:
    def test_field_reports_the_ionic_strength_change(self):
        p = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )
        i0 = p.initial_aqueous_state.ionic_strength_mol_L
        i1 = p.final_aqueous_state.ionic_strength_mol_L
        expected = 100.0 * (i1 - i0) / i0

        assert p.ionic_strength_change_pct == pytest.approx(expected, rel=1e-3), (
            "the value must be the ionic-strength change it is now named for"
        )

    def test_the_misleading_name_is_gone(self):
        """It was described to the model as a conductivity calculation."""
        p = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )
        assert not hasattr(p, "fluid_conductivity_change_pct")
        assert "ionic_strength_change_pct" in p.model_dump()


class TestSequentialEqualizeIsFlagged:
    def test_remineralized_phase_is_reported_as_not_at_equilibrium(self):
        """Calcite raises pH, which re-supersaturates Mackinawite.

        This is the case the agent caught during deployment verification: the
        run ends with Mackinawite at SI ~ +4.9 while its recorded amount was
        taken at its own equilibrium, several steps earlier.
        """
        p = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite", "Calcite"],
        )

        flagged = {s.mineral: s.SI for s in p.minerals_not_at_equilibrium}
        assert "Mackinawite" in flagged, (
            "Mackinawite ends this run supersaturated; its amount is not an "
            "equilibrium amount and the result must say so"
        )
        assert flagged["Mackinawite"] > _SI_EQUILIBRIUM_TOL

    def test_a_clean_single_mineral_run_flags_nothing(self):
        """The flag must not fire when the equilibration really did settle."""
        p = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )
        assert p.minerals_not_at_equilibrium == []
        mack = next(s for s in p.final_saturation_indices if s.mineral == "Mackinawite")
        assert mack.SI == pytest.approx(0.0, abs=_SI_EQUILIBRIUM_TOL)

    def test_only_allowed_minerals_can_be_flagged(self):
        """A report_si_only phase is supposed to stay supersaturated."""
        p = simulate_equilibrium_precipitation(
            ph=7.2, pe=-2.0, ferrous_mg_l=5.0, sulfide_mg_l=2.0,
            minerals_to_allow=["Mackinawite"],
        )
        pyrite = [s for s in p.final_saturation_indices if s.mineral == "Pyrite"]
        if pyrite:
            assert pyrite[0].SI > 0, "fixture assumes pyrite stays supersaturated"
        assert "Pyrite" not in {s.mineral for s in p.minerals_not_at_equilibrium}, (
            "Pyrite was never allowed to precipitate, so its SI is not a "
            "failed equilibration"
        )
