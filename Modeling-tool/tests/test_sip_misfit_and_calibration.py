"""Tests for the three changes that close the forward/observation loop.

A. the corrected phosphate database loads, computes conductance, and speciates P
B. the forward model's calibration (D_eff, surface-conductance scaling) is adjustable
C. a prediction can be compared to a measurement in units of the measurement's sigma
"""
from __future__ import annotations

import math
from pathlib import Path

import pytest

from tools.openpnm_tools import estimate_sip_parameters, simulate_mineral_precipitation_effect
from tools.phreeqc_tools import _DEFAULT_DATABASE, _engine, run_phreeqc_speciation
from tools.sip_mechanistic import _TAU_AGREEMENT_DECADES, couple_phreeqc_to_sip
from tools.sip_misfit import compare_sip_prediction_to_observation

FLUID_1mM = dict(fluid_conductivity_sm=0.0123, ionic_strength_mol_l=0.001)
COUPLING = dict(
    mineral="Mackinawite",
    moles_precipitated_mol_l=8.95e-05,
    baseline_pore_radius_m=1e-5,
    baseline_pore_radius_std_m=3e-6,
    baseline_porosity=0.35,
    fluid_chemistry_source="measured",
    **FLUID_1mM,
)


# --------------------------------------------------------------------------
# A. the database
# --------------------------------------------------------------------------
class TestTheDatabaseCarriesPhosphorus:
    def test_the_default_database_is_the_corrected_copy_in_this_repo(self):
        path = Path(_DEFAULT_DATABASE)
        assert path.exists(), f"{path} is missing; run database/build_fixed_database.py"
        assert path.name == "wateq4f_PWN_fixed.dat"

    def test_the_shipped_copy_is_still_broken_so_the_fix_is_still_needed(self):
        """If phreeqpython ever ships a loadable copy, this test says so."""
        shipped = sorted(
            Path(__file__).resolve().parent.parent.glob(
                ".venv/lib/python*/site-packages/phreeqpython/database/wateq4f_PWN.dat"
            )
        )
        if not shipped:
            pytest.skip("phreeqpython database directory not present")
        with pytest.raises(RuntimeError, match="refused to load"):
            _engine(str(shipped[0]))

    def test_a_database_that_fails_to_load_raises_instead_of_answering_later(self):
        """The defect this guards: load_database() records errors and returns anyway,
        so every later query said 'No database is loaded' instead of the real cause."""
        bogus = Path(__file__).resolve().parent / "_not_a_database.dat"
        bogus.write_text("PHASES\nNonsense\n  A = B\n  log_k\n")
        try:
            with pytest.raises(RuntimeError, match="refused to load"):
                _engine(str(bogus))
        finally:
            bogus.unlink()

    def test_specific_conductance_still_matches_the_nacl_benchmark(self):
        """1 mM NaCl at 25 C is 123 uS/cm. The database swap must not lose this:
        wateq4f as shipped defines no -dw for Na+/Cl- and returns 0.0."""
        result = run_phreeqc_speciation(
            ph=7.0, temp_c=25.0, na_mg_l=22.99, cl_mg_l=35.45, minerals=[]
        )
        sc = result.aqueous_state.specific_conductance_uS_cm
        assert sc is not None and sc > 0, "conductance was lost in the database change"
        assert 115 <= sc <= 131, f"1 mM NaCl should be ~123 uS/cm, got {sc}"
        assert result.aqueous_state.fluid_conductivity_S_m == pytest.approx(sc * 1e-4, rel=1e-6)

    def test_the_richer_phosphate_phases_are_reachable(self):
        """Hydroxyapatite alone does not show which database is loaded: vitens
        defines it too, and Vivianite, so phosphate chemistry was never wholly
        unavailable. What wateq4f adds is the rest of the phase set -- Strengite,
        Fluorapatite, FCO3Apatite -- and Strengite is the cheapest to check
        because it needs only Fe(III) and P, both of which are existing inputs.
        """
        result = run_phreeqc_speciation(
            ph=5.5, temp_c=20.0, pe=8.0, ferric_mg_l=5.0,
            phosphate_mg_l_as_p=15.0, na_mg_l=23.0, cl_mg_l=35.5,
            minerals=["Strengite"],
        )
        reported = {si.mineral: si.SI for si in result.saturation_indices}
        unavailable = [u.mineral for u in result.saturation_indices_unavailable]
        assert "Strengite" in reported, (
            "Strengite has no SI, so the active database is not the corrected "
            f"wateq4f copy (unavailable={unavailable})"
        )

    def test_phosphate_speciation_works_at_all(self):
        result = run_phreeqc_speciation(
            ph=7.5, temp_c=20.0, ca_mg_l=80.0, phosphate_mg_l_as_p=15.0,
            na_mg_l=23.0, cl_mg_l=35.5, minerals=["Hydroxyapatite"],
        )
        reported = {si.mineral: si.SI for si in result.saturation_indices}
        unavailable = [u.mineral for u in result.saturation_indices_unavailable]
        assert "Hydroxyapatite" in reported, (
            f"apatite SI not reported; unavailable={unavailable}"
        )
        assert reported["Hydroxyapatite"] > 0, "this water should be supersaturated"


# --------------------------------------------------------------------------
# B. the calibration is adjustable
# --------------------------------------------------------------------------
class TestTheForwardModelCanBeCalibrated:
    def test_tau_scales_inversely_with_the_diffusivity(self):
        """tau = r^2/(2 D_eff): halving D_eff must double tau. Without this the
        forward model has no knob to reconcile a predicted tau with a measured one."""
        base = estimate_sip_parameters(**FLUID_1mM)
        half = estimate_sip_parameters(surface_diffusivity_m2_s=6.5e-10, **FLUID_1mM)
        assert half.tau_mean_s == pytest.approx(2.0 * base.tau_mean_s, rel=1e-3)

    def test_the_diffusivity_used_is_reported(self):
        est = estimate_sip_parameters(surface_diffusivity_m2_s=9.1e-10, **FLUID_1mM)
        assert est.surface_diffusivity_m2_s_used == 9.1e-10

    def test_diffusivity_does_not_touch_chargeability(self):
        """tau and m are set by different physics; a knob for one must not move the
        other, or fitting tau would silently corrupt m."""
        base = estimate_sip_parameters(**FLUID_1mM)
        half = estimate_sip_parameters(surface_diffusivity_m2_s=6.5e-10, **FLUID_1mM)
        assert half.chargeability_mean == base.chargeability_mean

    def test_surface_conductance_scaling_moves_chargeability(self):
        base = estimate_sip_parameters(**FLUID_1mM)
        high = estimate_sip_parameters(surface_conductance_ref_s=5e-8, **FLUID_1mM)
        assert high.chargeability_mean > base.chargeability_mean

    @pytest.mark.parametrize("bad", [0.0, -1e-9])
    def test_a_non_positive_diffusivity_is_refused(self, bad):
        """Zero would divide tau by zero and travel a long way before it looked wrong."""
        with pytest.raises(ValueError, match="must be positive"):
            estimate_sip_parameters(surface_diffusivity_m2_s=bad, **FLUID_1mM)

    def test_the_calibration_reaches_the_coupling_tool(self):
        base = couple_phreeqc_to_sip(**COUPLING)
        half = couple_phreeqc_to_sip(surface_diffusivity_m2_s=6.5e-10, **COUPLING)
        assert half.initial_tau_s == pytest.approx(2.0 * base.initial_tau_s, rel=1e-3)

    def test_the_calibration_reaches_the_precipitation_tool(self):
        base = simulate_mineral_precipitation_effect(
            mineral="Mackinawite", volume_fraction_precipitated=0.01, **FLUID_1mM
        )
        half = simulate_mineral_precipitation_effect(
            mineral="Mackinawite", volume_fraction_precipitated=0.01,
            surface_diffusivity_m2_s=6.5e-10, **FLUID_1mM,
        )
        # Both endpoints move together, so the *shift* is calibration-independent.
        assert half.tau_shift_decades == pytest.approx(base.tau_shift_decades, abs=1e-6)


# --------------------------------------------------------------------------
# C. the misfit
# --------------------------------------------------------------------------
class TestTheMisfitIsMeasuredInSigma:
    def test_the_same_difference_flips_verdict_with_the_uncertainty(self):
        """The whole point: a difference is only real relative to the measurement's
        precision. A fixed threshold cannot express this."""
        args = dict(predicted_chargeability=0.0402, observed_chargeability=0.0315)
        precise = compare_sip_prediction_to_observation(observed_chargeability_std=0.0012, **args)
        coarse = compare_sip_prediction_to_observation(observed_chargeability_std=0.02, **args)
        assert precise.verdict == "inconsistent"
        assert coarse.verdict == "consistent"

    def test_residual_in_sigma_is_the_residual_over_the_standard_error(self):
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.0421, observed_tau_s=0.0417, observed_tau_s_std=0.0002
        )
        entry = r.parameters[0]
        assert entry.residual == pytest.approx(0.0004, abs=1e-9)
        assert entry.residual_in_sigma == pytest.approx(2.0, rel=1e-3)

    def test_chargeability_is_compared_not_only_tau(self):
        """m had no comparison path at all, though it is the parameter that carries
        the chemistry: tau does not move with fluid conductivity and m does."""
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.0417, observed_tau_s=0.0421, observed_tau_s_std=0.0009,
            predicted_chargeability=0.0402, observed_chargeability=0.0315,
            observed_chargeability_std=0.0012,
        )
        assert {e.parameter for e in r.parameters} == {"tau_s", "chargeability"}
        assert r.n_compared == 2 and r.n_with_uncertainty == 2
        by_name = {e.parameter: e for e in r.parameters}
        assert by_name["tau_s"].agrees_within_uncertainty is True
        assert by_name["chargeability"].agrees_within_uncertainty is False
        assert r.verdict == "inconsistent"

    def test_chi_square_sums_the_squared_residuals(self):
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.0421, observed_tau_s=0.0417, observed_tau_s_std=0.0002,
            predicted_chargeability=0.043, observed_chargeability=0.040,
            observed_chargeability_std=0.001,
        )
        assert r.chi_square == pytest.approx(2.0**2 + 3.0**2, rel=1e-3)

    def test_a_missing_sigma_is_undetermined_not_agreement(self):
        """A fit that could not support an interval must not read as a pass."""
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.0417, observed_tau_s=0.0421, observed_tau_s_std=None
        )
        assert r.verdict == "undetermined"
        assert r.chi_square is None
        assert r.parameters[0].residual_in_sigma is None
        assert r.parameters[0].agrees_within_uncertainty is None
        assert "not agreement" in r.interpretation.lower()

    @pytest.mark.parametrize("kwargs", [
        {"observed_tau_s_std": 0.0},
        {"observed_tau_s_reproducibility": 0.0},
        {"observed_tau_s_std": -0.001},
    ])
    def test_a_non_positive_uncertainty_is_refused(self, kwargs):
        """The fitting tools return None, never 0, when no interval is supportable;
        a zero here would divide by zero and report infinite confidence. Holds for
        the between-run figure as well as the within-fit one."""
        with pytest.raises(ValueError, match="positive, finite"):
            compare_sip_prediction_to_observation(
                predicted_tau_s=0.04, observed_tau_s=0.04, **kwargs
            )

    def test_between_run_scatter_is_preferred_over_the_within_fit_error(self):
        """The fix for the 91-sigma misfit. A model predicting one value for a
        series must be judged against how much the series moves, not against how
        well one curve matched one spectrum."""
        args = dict(predicted_chargeability=0.0154, observed_chargeability=0.182,
                    observed_chargeability_std=0.0049)
        tight = compare_sip_prediction_to_observation(**args)
        honest = compare_sip_prediction_to_observation(
            observed_chargeability_reproducibility=0.1184, **args)
        assert tight.parameters[0].uncertainty_source == "within_fit"
        assert honest.parameters[0].uncertainty_source == "between_run"
        assert abs(honest.parameters[0].residual_in_sigma) < abs(
            tight.parameters[0].residual_in_sigma) / 10
        assert tight.verdict == "inconsistent" and honest.verdict == "consistent"

    def test_falling_back_to_the_within_fit_error_is_flagged(self):
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.04, observed_tau_s=0.05, observed_tau_s_std=0.001)
        assert r.n_from_within_fit_only == 1
        assert any("overstated" in l for l in r.limitations)

    def test_no_flag_when_reproducibility_was_used(self):
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.04, observed_tau_s=0.05,
            observed_tau_s_reproducibility=0.01)
        assert r.n_from_within_fit_only == 0
        assert not any("overstated" in l for l in r.limitations)

    def test_an_empty_comparison_is_an_error_not_an_empty_pass(self):
        with pytest.raises(ValueError, match="Nothing to compare"):
            compare_sip_prediction_to_observation(predicted_tau_s=0.04)

    def test_comparing_one_parameter_says_so_in_the_limitations(self):
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.0417, observed_tau_s=0.0417, observed_tau_s_std=0.001
        )
        assert any("Only tau_s was compared" in l for l in r.limitations)

    def test_consistency_is_not_claimed_as_confirmation(self):
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.0417, observed_tau_s=0.0417, observed_tau_s_std=0.001
        )
        assert r.verdict == "consistent"
        assert "weaker than confirmation" in r.interpretation

    def test_the_prediction_uncertainty_is_named_as_excluded(self):
        r = compare_sip_prediction_to_observation(
            predicted_tau_s=0.0417, observed_tau_s=0.0417, observed_tau_s_std=0.001
        )
        assert any("D_eff" in l for l in r.limitations)


class TestTheDocumentedToleranceIsTheOneApplied:
    def test_hypothesis_support_uses_a_factor_of_three_not_ten(self):
        """The schema documented 'within a factor of 3'; the code tested one decade,
        a factor of 10, which called almost any pair of shifts consistent."""
        assert _TAU_AGREEMENT_DECADES == pytest.approx(math.log10(3.0), rel=1e-9)
        assert _TAU_AGREEMENT_DECADES < 1.0
