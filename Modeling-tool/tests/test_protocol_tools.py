"""Protocol-anchored fluid states, and the phosphate/bicarbonate conductance fix.

Prompted by PNNL-30440: the apatite column was static for about six weeks after
injection, so no constant-flow day-to-pore-volume mapping exists, and its
phosphate-rich pore water was being given about half its conductance.
"""
from __future__ import annotations

import pytest

from tools.bulk_fluid import fluid_from_bulk_conductivity
from tools.inverse import build_observation_timeline
from tools.phreeqc_tools import _DEFAULT_DATABASE, run_phreeqc_speciation

F_TRUE = 9.0
SIGMA_S = 2.0
FLUIDS = [300.0, 6000.0, 2500.0, 400.0]          # uS/cm: AGW, injectate, static end, post flush
LABELS = ["pre", "day7", "day30", "day70"]


def bulk(fluids, f=F_TRUE, sigma_s=SIGMA_S):
    return [w / f + sigma_s for w in fluids]


class TestBulkDerivedFluid:
    def test_it_recovers_the_formation_factor_and_every_fluid(self):
        out = fluid_from_bulk_conductivity(
            labels=LABELS, sigma_bulk_us_cm=bulk(FLUIDS), reference_index=0,
            reference_fluid_us_cm=300.0, reference_fluid_std_us_cm=30.0,
            surface_conductivity_us_cm=SIGMA_S)
        assert out.apparent_formation_factor == pytest.approx(F_TRUE, rel=1e-9)
        for st, w in zip(out.stages, FLUIDS):
            assert st.fluid_conductivity_us_cm == pytest.approx(w, rel=1e-9)
            assert st.fluid_conductivity_s_m == pytest.approx(w * 1e-4, rel=1e-9)

    def test_the_reference_uncertainty_sets_the_error_on_f(self):
        out = fluid_from_bulk_conductivity(
            labels=LABELS, sigma_bulk_us_cm=bulk(FLUIDS, sigma_s=0.0), reference_index=0,
            reference_fluid_us_cm=300.0, reference_fluid_std_us_cm=100.0)
        assert out.apparent_formation_factor_std / out.apparent_formation_factor == pytest.approx(1 / 3)

    def test_matching_independent_fluid_passes_the_check(self):
        out = fluid_from_bulk_conductivity(
            labels=LABELS, sigma_bulk_us_cm=bulk(FLUIDS), reference_index=0,
            reference_fluid_us_cm=300.0, reference_fluid_std_us_cm=30.0,
            surface_conductivity_us_cm=SIGMA_S,
            check_labels=["day30", "day70"], check_fluid_us_cm=[2500.0, 400.0],
            check_fluid_std_us_cm=[250.0, 40.0])
        assert all(c.consistent for c in out.checks)
        assert "explained by the pore fluid" in out.interpretation

    def test_a_surface_term_that_grew_fails_the_check(self):
        """Extra surface conduction after injection makes sigma' read as saltier water."""
        sigma = bulk(FLUIDS)
        sigma[3] += 40.0
        out = fluid_from_bulk_conductivity(
            labels=LABELS, sigma_bulk_us_cm=sigma, reference_index=0,
            reference_fluid_us_cm=300.0, reference_fluid_std_us_cm=15.0,
            surface_conductivity_us_cm=SIGMA_S,
            check_labels=["day70"], check_fluid_us_cm=[400.0], check_fluid_std_us_cm=[20.0])
        check = out.checks[0]
        assert not check.consistent and check.ratio > 1.5
        assert "not all pore fluid" in out.interpretation

    def test_a_lab_factor_that_does_not_transfer_is_called_out(self):
        out = fluid_from_bulk_conductivity(
            labels=LABELS, sigma_bulk_us_cm=bulk(FLUIDS, sigma_s=0.0), reference_index=0,
            reference_fluid_us_cm=300.0, reference_fluid_std_us_cm=10.0,
            lab_formation_factor=3.75, lab_formation_factor_std=0.14)
        assert out.lab_formation_factor_conflict_sigma > 2
        assert "does not describe this column" in out.interpretation

    @pytest.mark.parametrize("kw, match", [
        ({"reference_fluid_std_us_cm": 0.0}, "positive"),
        ({"reference_index": 9}, "outside"),
        ({"surface_conductivity_us_cm": 1e6}, "not above the surface term"),
    ])
    def test_unusable_input_is_refused(self, kw, match):
        args = dict(labels=LABELS, sigma_bulk_us_cm=bulk(FLUIDS), reference_index=0,
                    reference_fluid_us_cm=300.0, reference_fluid_std_us_cm=30.0)
        args.update(kw)
        with pytest.raises(ValueError, match=match):
            fluid_from_bulk_conductivity(**args)


class TestPerStageFluidInTheTimeline:
    COMMON = dict(column="c", stage_labels=["pre", "day7"], stage_time_days=[0.0, 7.0],
                  observed_tau_s=[None, None], observed_tau_s_std=[None, None],
                  tau_identifiable=[False, False], sigma_real_us_cm=[30.0, 700.0])

    def test_supplied_values_are_used_without_any_flow_mapping(self):
        tl = build_observation_timeline(**self.COMMON, stage_fluid_conductivity_us_cm=[300.0, None],
                                        stage_fluid_source="protocol")
        pre, day7 = tl.points
        assert pre.fluid_conductivity_s_m == pytest.approx(0.03, rel=0.01)
        assert pre.fluid_chemistry_source == "protocol"
        assert day7.fluid_conductivity_s_m is None
        assert "no day-to-pore-volume mapping" in tl.time_axis_note

    def test_a_flow_mapping_and_per_stage_fluid_together_are_refused(self):
        with pytest.raises(ValueError, match="not both"):
            build_observation_timeline(**self.COMMON, stage_fluid_conductivity_us_cm=[300.0, 6000.0],
                                       effluent_pore_volumes=[1.0, 2.0],
                                       effluent_conductivity_us_cm=[6000.0, 300.0],
                                       pore_volumes_per_day=0.1)

    def test_the_length_must_match(self):
        with pytest.raises(ValueError, match="one per stage"):
            build_observation_timeline(**self.COMMON, stage_fluid_conductivity_us_cm=[300.0])


class TestPhosphateAndBicarbonateCarryCurrent:
    """These species had no diffusion coefficient: the donor database writes the
    same reactions with the terms in a different order, and the port matched
    reaction text literally."""

    def test_the_species_have_diffusion_coefficients(self):
        text = open(_DEFAULT_DATABASE, encoding="latin-1").read()
        for reaction in ("H+ + PO4-3 = HPO4-2", "2H+ + PO4-3 = H2PO4-", "H+ + CO3-2 = HCO3-"):
            block = text[text.index(reaction):text.index(reaction) + 300]
            assert "-dw" in block, reaction

    def test_a_sodium_phosphate_solution_has_its_conductance(self):
        # 10 mM Na2HPO4 is about 1.8-1.9 mS/cm; with HPO4-2 silent it read 888.
        sc = run_phreeqc_speciation(ph=9.0, temp_c=25, na_mg_l=459.8, phosphate_mg_l_as_p=309.7,
                                    cl_mg_l=0.01).aqueous_state.specific_conductance_uS_cm
        assert 1400 < sc < 2200

    def test_a_bicarbonate_solution_has_its_conductance(self):
        # 10 mM NaHCO3 is about 0.9 mS/cm.
        sc = run_phreeqc_speciation(ph=8.3, temp_c=25, na_mg_l=229.9,
                                    alkalinity_mg_l_as_caco3=500.4).aqueous_state.specific_conductance_uS_cm
        assert 750 < sc < 1100

    def test_sodium_chloride_is_unchanged(self):
        sc = run_phreeqc_speciation(ph=7.0, temp_c=25, na_mg_l=22.99,
                                    cl_mg_l=35.45).aqueous_state.specific_conductance_uS_cm
        assert sc == pytest.approx(123.19, abs=0.05)


class TestTheDatabaseBuildMatchesReactionsNotText:
    def test_the_same_reaction_in_a_different_order_matches(self):
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location(
            "build_fixed_database", Path(__file__).resolve().parents[1] / "database" / "build_fixed_database.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert mod._canonical("H+ + PO4-3 = HPO4-2") == mod._canonical("PO4-3 + H+ = HPO4-2")
        assert mod._canonical("2H+ + PO4-3 = H2PO4-") == mod._canonical("PO4-3 + 2 H+ = H2PO4-")
        # ...but a different reaction does not.
        assert mod._canonical("H+ + PO4-3 = HPO4-2") != mod._canonical("Ca+2 + PO4-3 = CaPO4-")
        assert mod._canonical("Ca+2 = Ca+2") != mod._canonical("Ca+2 + H2O = CaOH+ + H+")


class TestTheSurfaceSalinityExponent:
    """Sigma_s ~ I^b, fitted across a salinity step where the surface is unchanged."""

    R, S0 = 20e-6, 4e-9
    US = [300.0, 6000.0, 2500.0, 400.0, 400.0]
    LABELS = ["pre", "day7", "day30", "day70", "day70b"]

    def _data(self, b, last_factor=3.0, noise=0.05):
        from tools.inverse import fluid_state_from_conductivity
        from tools.openpnm_tools import estimate_sip_parameters
        states = [fluid_state_from_conductivity(u) for u in self.US]
        i0 = states[0].ionic_strength_mol_l
        ms = []
        for i, st in enumerate(states):
            factor = last_factor if i == len(states) - 1 else 1.0
            ms.append(estimate_sip_parameters(
                mean_pore_radius_m=self.R, std_pore_radius_m=0.3 * self.R,
                fluid_conductivity_sm=st.fluid_conductivity_s_m, ionic_strength_mol_l=st.ionic_strength_mol_l,
                surface_conductance_s=self.S0 * (st.ionic_strength_mol_l / i0) ** b * factor,
                porosity=0.35).chargeability_mean)
        return dict(labels=self.LABELS, fluid_conductivity_sm=[s.fluid_conductivity_s_m for s in states],
                    ionic_strength_mol_l=[s.ionic_strength_mol_l for s in states],
                    observed_chargeability=ms, observed_chargeability_std=[noise * m for m in ms])

    @pytest.mark.parametrize("b", [0.0, 0.25, 0.5])
    def test_it_recovers_the_exponent(self, b):
        from tools.fluid_correction import fit_surface_salinity_exponent
        fit = fit_surface_salinity_exponent(**self._data(b), calibration_labels=["pre", "day7"],
                                            mean_pore_radius_m=self.R)
        assert fit.exponent == pytest.approx(b, abs=0.01)
        assert fit.exponent_std and fit.exponent_std < 0.1

    def test_it_says_which_fixed_reading_is_rejected(self):
        from tools.fluid_correction import fit_surface_salinity_exponent
        fit = fit_surface_salinity_exponent(**self._data(0.25), calibration_labels=["pre", "day7"],
                                            mean_pore_radius_m=self.R)
        assert abs(fit.sigma_from_constant) > 2 and abs(fit.sigma_from_sqrt) > 2
        assert "Both fixed readings are rejected" in fit.interpretation

    def test_the_fitted_exponent_flags_only_the_changed_stage(self):
        """The fixed readings flag unchanged stages when b is between them; the
        fitted one flags only the stage whose surface tripled."""
        from tools.fluid_correction import fit_surface_salinity_exponent, fluid_only_chargeability
        data = self._data(0.25)
        fit = fit_surface_salinity_exponent(**data, calibration_labels=["pre", "day7"], mean_pore_radius_m=self.R)
        out = fluid_only_chargeability(**data, mean_pore_radius_m=self.R,
                                       surface_salinity_exponent=fit.exponent,
                                       surface_salinity_exponent_std=fit.exponent_std,
                                       exponent_calibration_labels=["pre", "day7"])
        res = {p.label: p.residual_sigma_fitted for p in out.points}
        assert res["pre"] is None and res["day7"] is None      # calibration stages test nothing
        assert abs(res["day30"]) < 1 and abs(res["day70"]) < 1
        assert res["day70b"] > 5
        assert out.verdict == "surface_change_indicated" and "day70b" in out.interpretation
        assert out.verdict_scaled_surface == "surface_change_indicated"   # the fixed reading over-calls
        unchanged = fluid_only_chargeability(**self._data(0.25, last_factor=1.0), mean_pore_radius_m=self.R,
                                             surface_salinity_exponent=0.25, surface_salinity_exponent_std=0.02,
                                             exponent_calibration_labels=["pre", "day7"])
        assert unchanged.verdict == "fluid_explains"

    def test_the_exponent_uncertainty_widens_the_predictions(self):
        from tools.fluid_correction import fluid_only_chargeability
        data = self._data(0.25)
        tight = fluid_only_chargeability(**data, mean_pore_radius_m=self.R, surface_salinity_exponent=0.25,
                                         surface_salinity_exponent_std=0.0)
        loose = fluid_only_chargeability(**data, mean_pore_radius_m=self.R, surface_salinity_exponent=0.25,
                                         surface_salinity_exponent_std=0.2)
        assert abs(loose.points[-1].residual_sigma_fitted) < abs(tight.points[-1].residual_sigma_fitted)

    @pytest.mark.parametrize("calib, match", [
        (["pre"], "at least two"),
        (["day70", "day70b"], "less than 2x"),
        (["pre", "nope"], "not a stage"),
    ])
    def test_unusable_calibrations_are_refused(self, calib, match):
        from tools.fluid_correction import fit_surface_salinity_exponent
        with pytest.raises(ValueError, match=match):
            fit_surface_salinity_exponent(**self._data(0.25), calibration_labels=calib, mean_pore_radius_m=self.R)
