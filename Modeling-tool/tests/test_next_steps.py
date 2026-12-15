"""Independent constraints, spectral width, fluid-only prediction, sensitivity, design.

Synthetic data comes from the forward model itself at known parameters, so each
test can say what the right answer is.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from src.schema import ObservationTimeline, TimelinePoint
from tools.constraints import pore_size_constraint
from tools.design import rank_next_measurements
from tools.fluid_correction import fluid_only_chargeability
from tools.inverse import build_observation_timeline, estimate_forward_parameters
from tools.openpnm_tools import estimate_sip_parameters

R, D, S = 12e-6, 1.0e-9, 3e-9
SW = [0.30, 0.20, 0.10, 0.06]
IONIC = [0.03, 0.02, 0.01, 0.006]


def _predict(sigma_w, ionic, radius=R, d=D, s=S, spread=0.3):
    return estimate_sip_parameters(
        mean_pore_radius_m=radius, std_pore_radius_m=spread * radius,
        fluid_conductivity_sm=sigma_w, ionic_strength_mol_l=ionic,
        surface_conductance_s=s, surface_diffusivity_m2_s=d, porosity=0.35,
    )


def _timeline(noise=0.03, seed=0, with_c=False, spread=0.3):
    rng = np.random.default_rng(seed)
    points = []
    for i, (sw, ionic) in enumerate(zip(SW, IONIC)):
        est = _predict(sw, ionic, spread=spread)
        tau = est.tau_peak_s * (1 + noise * rng.standard_normal())
        m = est.chargeability_mean * (1 + noise * rng.standard_normal())
        points.append(TimelinePoint(
            label=f"s{i}", time_days=float(i), fluid_conductivity_s_m=sw,
            ionic_strength_mol_l=ionic, fluid_chemistry_source="measured",
            observed_tau_s=tau, observed_tau_s_std=noise * tau, tau_is_identifiable=True,
            observed_chargeability=m, observed_chargeability_std=noise * m,
            observed_c=est.c_exponent if with_c else None,
            observed_c_std=0.02 if with_c else None,
        ))
    return ObservationTimeline(column="synthetic", points=points, n_points=len(points),
                               n_with_fluid_chemistry=len(points),
                               n_with_identifiable_tau=len(points), time_axis_note="",
                               limitations=[])


def _by_name(result):
    return {p.name: p for p in result.parameters}


# --------------------------------------------------------------------------
class TestTheForwardModelReportsWhatAFitWouldMeasure:
    def test_tau_peak_is_the_spectrum_centre_not_the_population_mean(self):
        narrow = _predict(0.1, 0.01, spread=0.1)
        broad = _predict(0.1, 0.01, spread=1.0)
        assert narrow.tau_peak_s == pytest.approx(narrow.tau_mean_s, rel=0.1)
        # The large-pore tail pulls the mean long; the spectrum's peak does not follow.
        assert broad.tau_mean_s > 2.5 * broad.tau_peak_s

    def test_a_wider_population_gives_a_broader_spectrum(self):
        cs = [_predict(0.1, 0.01, spread=f).c_exponent for f in (0.1, 0.3, 1.0, 3.0)]
        assert cs == sorted(cs, reverse=True)
        assert cs[0] > 0.95 and cs[-1] < 0.6

    def test_the_width_is_smooth_enough_to_differentiate(self):
        """A rounded or loosely converged c is flat at finite-difference scale."""
        def c(f):
            return _predict(0.011, 0.001, radius=2.4e-6, s=5e-9, spread=f).c_exponent
        coarse = (c(1.0 * (1 + 1e-4)) - c(1.0)) / 1e-4
        fine = (c(1.0 * (1 + 1e-6)) - c(1.0)) / 1e-6
        assert coarse != 0 and fine == pytest.approx(coarse, rel=0.05)


# --------------------------------------------------------------------------
class TestAnIndependentRadiusEntersAsAConstraint:
    def test_number_weighting_is_used_for_volume_distributions(self):
        r = np.array([2, 5, 10, 20]) * 1e-6
        frac_volume = np.array([0.1, 0.2, 0.3, 0.4])
        vol = pore_size_constraint(bin_radius_m=r.tolist(), bin_fraction=frac_volume.tolist())
        num = pore_size_constraint(bin_radius_m=r.tolist(), bin_fraction=frac_volume.tolist(),
                                   bin_weighting="number")
        assert vol.measured_pore_radius_m < num.measured_pore_radius_m / 2

    def test_pores_below_resolution_are_excluded_and_counted(self):
        radii = [0.5e-6] * 30 + list(np.linspace(5e-6, 15e-6, 70))
        c = pore_size_constraint(pore_radii_m=radii, voxel_size_m=1e-6)
        assert c.fraction_excluded_below_resolution == pytest.approx(0.30)
        assert c.measured_pore_radius_m == pytest.approx(10e-6, rel=0.01)
        assert any("excluded" in note for note in c.limitations)

    def test_the_uncertainty_includes_representativeness(self):
        c = pore_size_constraint(pore_radii_m=list(np.linspace(8e-6, 12e-6, 400)),
                                 representativeness_relative_error=0.2)
        assert c.measured_pore_radius_std_m >= 0.2 * c.measured_pore_radius_m

    def test_the_fit_arguments_are_accepted_by_the_fit(self):
        import inspect
        from tools.inverse import fit_forward_to_stages
        c = pore_size_constraint(pore_radii_m=list(np.linspace(8e-6, 16e-6, 50)))
        assert set(c.fit_arguments) <= set(inspect.signature(fit_forward_to_stages).parameters)

    def test_without_a_constraint_the_exact_degeneracy_is_reported(self):
        """m depends only on Sigma_s/r and tau only on r^2/D_eff in this model, so
        no amount of precision separates them. Numerical Jacobian noise used to
        hide this and report sub-percent errors on all three."""
        result = estimate_forward_parameters(_timeline(noise=1e-4))
        assert not any(p.identifiable for p in result.parameters)
        assert any("no measurement constrains it" in d for d in result.degenerate_combinations)

    def test_the_blind_direction_is_credited_to_the_measurement(self):
        result = estimate_forward_parameters(_timeline(noise=0.03), measured_pore_radius_m=R,
                                             measured_pore_radius_std_m=0.1 * R)
        assert any("the independent measurement determines it" in d
                   for d in result.degenerate_combinations)

    def test_a_precise_dataset_does_not_drown_a_constraint(self):
        result = estimate_forward_parameters(_timeline(noise=1e-4), measured_pore_radius_m=R,
                                             measured_pore_radius_std_m=0.1 * R)
        assert all(p.identifiable for p in result.parameters)
        assert _by_name(result)["surface_diffusivity_m2_s"].value == pytest.approx(D, rel=0.02)

    def test_a_radius_constraint_makes_the_diffusivity_recoverable(self):
        """With r measured, tau's r^2/D_eff gives D_eff -- nothing has to be held."""
        timeline = _timeline(noise=0.03)
        result = estimate_forward_parameters(timeline, measured_pore_radius_m=R,
                                             measured_pore_radius_std_m=0.1 * R)
        d = _by_name(result)["surface_diffusivity_m2_s"]
        assert d.identifiable and d.value == pytest.approx(D, rel=0.3)
        assert result.constraints and result.constraints[0].parameter == "pore_radius_m"
        assert result.constraint_chi_square is not None

    def test_a_contradicted_measurement_is_reported_as_tension(self):
        """With D_eff known, tau fixes r; a radius measured at 4x cannot be absorbed.
        (With D_eff free it could -- that is the degeneracy -- and no tension shows.)"""
        result = estimate_forward_parameters(_timeline(noise=0.03), measured_pore_radius_m=4 * R,
                                             measured_pore_radius_std_m=0.1 * 4 * R,
                                             hold_surface_diffusivity=True,
                                             initial_surface_diffusivity_m2_s=D)
        assert abs(result.constraints[0].pull_sigma) > 2
        assert "pulls it" in result.constraints[0].note

    def test_held_and_measured_together_is_refused(self):
        with pytest.raises(ValueError, match="both held and measured"):
            estimate_forward_parameters(_timeline(), hold_pore_radius=True,
                                        measured_pore_radius_m=R, measured_pore_radius_std_m=R / 5)

    def test_a_measurement_without_an_uncertainty_is_refused(self):
        with pytest.raises(ValueError, match="1-sigma"):
            estimate_forward_parameters(_timeline(), measured_pore_radius_m=R)

    def test_a_near_exact_fit_does_not_report_zero_error(self):
        """The covariance used to be scaled by reduced chi2 even when it was << 1."""
        result = estimate_forward_parameters(_timeline(noise=1e-4), measured_pore_radius_m=R,
                                             measured_pore_radius_std_m=0.1 * R)
        r = _by_name(result)["pore_radius_m"]
        # The constraint alone allows 10%; precise data barely narrows r along the
        # degenerate direction. Scaling by reduced chi2 (~0.4 here) took it to ~5%.
        assert r.std is not None and r.std / r.value > 0.07


# --------------------------------------------------------------------------
class TestTheSpreadCanBeFittedFromTheSpectralWidth:
    def test_the_measured_width_is_what_places_the_spread(self):
        """tau and m are generated at spread 0.3, c at spread 1.0, and c is weighted
        far more heavily. A fit that uses c lands near 1.0; one that ignored c would
        stay at the 0.3 that tau and m support."""
        timeline = _timeline(noise=0.0, spread=0.3)
        points = []
        for p, sw, ionic in zip(timeline.points, SW, IONIC):
            points.append(p.model_copy(update={
                "observed_c": _predict(sw, ionic, spread=1.0).c_exponent,
                "observed_c_std": 0.002,
                "observed_tau_s_std": 0.5 * p.observed_tau_s,
                "observed_chargeability_std": 0.5 * p.observed_chargeability,
            }))
        result = estimate_forward_parameters(
            timeline.model_copy(update={"points": points}), hold_surface_diffusivity=True,
            initial_surface_diffusivity_m2_s=D, fit_distribution_width=True)
        assert _by_name(result)["pore_radius_std_fraction"].value > 0.7

    def test_it_refuses_without_a_measured_width(self):
        with pytest.raises(ValueError, match="observed_c"):
            estimate_forward_parameters(_timeline(), fit_distribution_width=True)

    def test_a_spectrum_broader_than_the_model_can_make_is_called_out(self):
        timeline = _timeline(noise=0.02, with_c=True)
        broad = [p.model_copy(update={"observed_c": 0.2, "observed_c_std": 0.02})
                 for p in timeline.points]
        result = estimate_forward_parameters(timeline.model_copy(update={"points": broad}),
                                             hold_surface_diffusivity=True,
                                             fit_distribution_width=True)
        assert "broader than any single" in result.interpretation

    def test_the_width_stays_an_input_unless_asked(self):
        result = estimate_forward_parameters(_timeline(), hold_surface_diffusivity=True)
        assert "pore_radius_std_fraction" not in _by_name(result)


# --------------------------------------------------------------------------
class TestTheFluidOnlyPrediction:
    def _stages(self, surface):
        m = [_predict(sw, ionic, s=surface(i, ionic)).chargeability_mean
             for i, (sw, ionic) in enumerate(zip(SW, IONIC))]
        return dict(labels=[f"s{i}" for i in range(4)], fluid_conductivity_sm=SW,
                    ionic_strength_mol_l=IONIC, observed_chargeability=m,
                    observed_chargeability_std=[0.03 * x for x in m], mean_pore_radius_m=R)

    def test_an_unchanged_surface_is_explained_by_the_fluid(self):
        out = fluid_only_chargeability(**self._stages(lambda i, ionic: S))
        assert out.verdict_constant_surface == "fluid_explains"
        assert out.points[0].predicted_constant_surface == pytest.approx(
            out.points[0].observed_chargeability, rel=1e-6)

    def test_a_salinity_scaled_surface_is_distinguished(self):
        out = fluid_only_chargeability(**self._stages(lambda i, ionic: S * math.sqrt(ionic / IONIC[0])))
        assert out.verdict_scaled_surface == "fluid_explains"
        assert out.verdict_constant_surface == "surface_change_indicated"
        assert out.verdict == "depends_on_surface_scaling"

    def test_a_real_surface_change_is_not_explained_away(self):
        out = fluid_only_chargeability(**self._stages(lambda i, ionic: S * (3.0 if i == 3 else 1.0)))
        assert out.verdict == "surface_change_indicated"

    def test_the_radius_barely_matters(self):
        args = self._stages(lambda i, ionic: S)
        a = fluid_only_chargeability(**args)
        b = fluid_only_chargeability(**{**args, "mean_pore_radius_m": 3 * R})
        for p, q in zip(a.points, b.points):
            assert p.predicted_scaled_surface == pytest.approx(q.predicted_scaled_surface, rel=0.05)


# --------------------------------------------------------------------------
class TestEffluentMatching:
    def test_interpolation_lies_between_the_bracketing_samples(self):
        common = dict(column="c", stage_labels=["a"], stage_time_days=[10.0],
                      observed_tau_s=[None], observed_tau_s_std=[None], tau_identifiable=[False],
                      sigma_real_us_cm=[None], effluent_pore_volumes=[1.0, 2.0, 3.0],
                      effluent_conductivity_us_cm=[4000.0, 1000.0, 500.0],
                      pore_volumes_per_day=0.15, pore_volumes_at_day_zero=0.0)
        near = build_observation_timeline(**common).points[0]
        interp = build_observation_timeline(**common, effluent_matching="interpolate").points[0]
        # Stage at 1.5 PV: nearest is a tie broken to the first sample; interpolation is between.
        assert near.fluid_conductivity_s_m > interp.fluid_conductivity_s_m
        assert "interpolated" in interp.notes[0]

    def test_an_unknown_matching_rule_is_refused(self):
        with pytest.raises(ValueError, match="effluent_matching"):
            build_observation_timeline(
                column="c", stage_labels=["a"], stage_time_days=[1.0], observed_tau_s=[None],
                observed_tau_s_std=[None], tau_identifiable=[False], sigma_real_us_cm=[None],
                effluent_matching="closest")


# --------------------------------------------------------------------------
class TestTheMeasurementRanking:
    def _args(self):
        tl = _timeline(noise=0.05)
        return dict(
            stage_labels=[p.label for p in tl.points], stage_time_days=[0.0, 7.0, 14.0, 21.0],
            observed_tau_s=[p.observed_tau_s for p in tl.points],
            observed_tau_s_std=[p.observed_tau_s_std for p in tl.points],
            tau_identifiable=[True] * 4, sigma_real_us_cm=[100.0] * 4,
            observed_chargeability=[p.observed_chargeability for p in tl.points],
            observed_chargeability_std=[p.observed_chargeability_std for p in tl.points],
            effluent_pore_volumes=[0.0, 0.7, 1.4, 2.1],
            effluent_conductivity_us_cm=[s * 1e4 for s in SW],
            pore_volumes_per_day=0.1, pore_radius_m=R, surface_diffusivity_m2_s=D,
            surface_conductance_s=S,
        )

    def test_an_independent_radius_ranks_above_replicates(self):
        out = rank_next_measurements(**self._args())
        names = [c.name for c in out.candidates]
        assert names.index("independent_pore_radius") < names.index("replicate_runs")

    def test_replicates_scale_the_information_as_expected(self):
        out = rank_next_measurements(**self._args(), extra_replicates=3)
        rep = next(c for c in out.candidates if c.name == "replicate_runs")
        assert rep.information_gain == pytest.approx(3 * math.log(4), rel=1e-3)

    def test_the_flow_rate_is_named_as_not_quantified(self):
        out = rank_next_measurements(**self._args())
        assert any("flow rate" in s for s in out.not_quantified_here)


class TestTheReferenceUncertaintyIsCarried:
    def test_an_uncertain_reference_widens_every_prediction(self):
        base = TestTheFluidOnlyPrediction()._stages(lambda i, ionic: S)
        tight = fluid_only_chargeability(**base)
        loose_std = list(base["observed_chargeability_std"])
        loose_std[0] = 0.7 * base["observed_chargeability"][0]
        loose = fluid_only_chargeability(**{**base, "observed_chargeability_std": loose_std})
        assert loose.points[-1].prediction_std > 5 * tight.points[-1].prediction_std


class TestSensitivityIsRepeatable:
    def _args(self, seed):
        return dict(
            stage_labels=["d7", "d30", "d70"], stage_time_days=[7.0, 30.0, 70.0],
            observed_chargeability=[0.013, 0.020, 0.092],
            observed_chargeability_std=[0.001, 0.001, 0.008],
            effluent_pore_volumes=[2.4, 3.0, 3.5, 4.0, 4.6, 5.2, 6.0, 7.0],
            effluent_conductivity_us_cm=[6800, 2400, 2000, 1900, 640, 830, 520, 350],
            reconcile_stage_time_days=[7.0, 12.0, 30.0, 70.0, 7.0, 12.0, 40.0, 70.0],
            reconcile_stage_bulk_conductivity_us_cm=[720, 690, 360, 70, 735, 700, 555, 110],
            effluent_relative_error=0.05, n_samples=3, seed=seed,
        )

    def test_the_same_seed_gives_the_same_answer(self):
        from tools.sensitivity import timeline_sensitivity
        a = timeline_sensitivity(**self._args(7))
        b = timeline_sensitivity(**self._args(7))
        assert a.model_dump() == b.model_dump()
        assert {s.matching for s in a.by_matching} == {"nearest", "interpolate"}

    def test_the_sample_count_is_bounded(self):
        from tools.sensitivity import timeline_sensitivity
        with pytest.raises(ValueError, match="n_samples"):
            timeline_sensitivity(**{**self._args(0), "n_samples": 1000})

    def test_samples_with_no_determined_fold_change_are_counted_not_crashed(self):
        """Two of three m within 2 sigma of zero: every budget is 'undetermined',
        which has no fold-change to put in the percentiles."""
        from tools.sensitivity import timeline_sensitivity
        out = timeline_sensitivity(**{**self._args(3),
                                      "observed_chargeability_std": [0.01, 0.02, 0.008]})
        for s in out.by_matching:
            assert s.budget_verdicts == {"undetermined": 1.0}
            assert s.surface_term_fold_change_p5_p50_p95 == []



class TestFewerResidualsThanParameters:
    def test_it_is_called_underdetermined(self):
        one = _timeline().points[0].model_copy(update={"tau_is_identifiable": False})
        timeline = ObservationTimeline(column="one", points=[one], n_points=1,
                                       n_with_fluid_chemistry=1, n_with_identifiable_tau=0,
                                       time_axis_note="", limitations=[])
        result = estimate_forward_parameters(timeline)
        assert result.n_residuals < result.n_parameters
        assert "underdetermined" in result.interpretation
