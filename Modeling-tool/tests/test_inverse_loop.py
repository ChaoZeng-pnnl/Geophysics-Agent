"""Tests for the two stages that close the inverse loop.

Stage 1: an evolving fluid state on a shared time axis, taken from measurement.
Stage 4: forward-model parameters fitted to it, with an honest account of what
the observations can and cannot separate.
"""
from __future__ import annotations

import math

import pytest

from src.schema import ObservationTimeline, TimelinePoint
from tools.inverse import (
    build_observation_timeline,
    estimate_forward_parameters,
    fluid_state_from_conductivity,
)

# Effluent conductivities digitized from the column record, in uS/cm.
EFF_PV = [2.37, 2.88, 3.45, 4.00, 4.57, 5.13, 5.69, 6.25, 6.66, 7.38]
EFF_EC = [6800.0, 2400.0, 2051.0, 1989.0, 641.0, 832.0, 521.0, 489.0, 432.0, 352.0]

STAGES = ["pre", "day7", "day12", "day30", "day70"]
DAYS = [0.0, 7.0, 12.0, 30.0, 70.0]


def a_timeline(**overrides):
    kwargs = dict(
        column="pair1",
        stage_labels=STAGES,
        stage_time_days=DAYS,
        observed_tau_s=[0.094, 0.131, 0.060, 0.206, 1.997],
        observed_tau_s_std=[0.380, 0.028, 0.012, 0.030, 0.925],
        tau_identifiable=[False, True, True, True, True],
        sigma_real_us_cm=[28.0, 720.0, 690.0, 360.0, 70.0],
        observed_chargeability=[0.0155, 0.00093, 0.00109, 0.00192, 0.00903],
        observed_chargeability_std=[0.0016, 0.00009, 0.00011, 0.00019, 0.0009],
        effluent_pore_volumes=EFF_PV,
        effluent_conductivity_us_cm=EFF_EC,
        pore_volumes_per_day=0.0533,
        pore_volumes_at_day_zero=1.911,
    )
    kwargs.update(overrides)
    return build_observation_timeline(**kwargs)


class TestFluidStateComesFromTheEngineNotACorrelation:
    def test_conductivity_converts_and_ionic_strength_is_solved_for(self):
        state = fluid_state_from_conductivity(1000.0)
        assert state.fluid_conductivity_s_m == pytest.approx(0.1, rel=1e-9)
        # ~10 mM NaCl is about 1045 uS/cm, so 1000 uS/cm sits just under it.
        assert 0.008 < state.ionic_strength_mol_l < 0.011
        assert state.source == "phreeqc_nacl_equivalent"

    def test_a_saltier_water_gives_a_higher_ionic_strength(self):
        assert (fluid_state_from_conductivity(6800.0).ionic_strength_mol_l
                > fluid_state_from_conductivity(352.0).ionic_strength_mol_l)

    def test_it_round_trips_against_the_engine(self):
        """The solved NaCl concentration must reproduce the conductance asked for."""
        from tools.phreeqc_tools import _get_engine
        state = fluid_state_from_conductivity(2400.0)
        sol = _get_engine().add_solution({
            "units": "mmol/l", "temp": 20.0, "pH": 7.0,
            "Na": state.equivalent_nacl_mmol_L, "Cl": state.equivalent_nacl_mmol_L,
        })
        assert float(sol.sc) == pytest.approx(2400.0, rel=0.01)

    @pytest.mark.parametrize("bad", [0.0, -5.0])
    def test_a_non_positive_conductance_is_refused(self, bad):
        with pytest.raises(ValueError, match="must be positive"):
            fluid_state_from_conductivity(bad)


class TestTheTimelineCarriesMeasuredChemistry:
    def test_stages_inside_the_record_get_its_fluid_state(self):
        """Only the stages the effluent record actually covers. The earlier
        stages fall before it and are left unset rather than extrapolated."""
        timeline = a_timeline()
        inside = [p for p in timeline.points
                  if p.pore_volumes is not None and min(EFF_PV) <= p.pore_volumes <= max(EFF_PV)]
        assert inside, "fixture should cover part of the effluent record"
        assert timeline.n_with_fluid_chemistry == len(inside)
        for point in inside:
            assert point.fluid_chemistry_source == "measured_effluent_phreeqc_equivalent"
            assert point.fluid_conductivity_s_m is not None

    def test_the_fluid_gets_fresher_as_the_experiment_runs(self):
        """The whole reason for attaching effluent chemistry: sigma_w falls by an
        order of magnitude across the run, which is the confounder competing with
        precipitation for every change in chargeability."""
        timeline = a_timeline()
        with_fluid = [p for p in timeline.points if p.fluid_conductivity_s_m is not None]
        assert len(with_fluid) >= 2
        assert with_fluid[0].fluid_conductivity_s_m > 5 * with_fluid[-1].fluid_conductivity_s_m

    def test_without_a_flow_rate_nothing_is_joined_and_it_says_so(self):
        """Days and pore volumes cannot be related by guessing."""
        timeline = a_timeline(pore_volumes_per_day=None)
        assert timeline.n_with_fluid_chemistry == 0
        assert "could not be put on one axis" in timeline.time_axis_note
        assert any("flow rate" in l for l in timeline.limitations)

    def test_an_unresolved_tau_is_carried_but_marked(self):
        timeline = a_timeline()
        pre = timeline.points[0]
        assert pre.observed_tau_s is not None
        assert pre.tau_is_identifiable is False
        assert any("not resolved" in n for n in pre.notes)

    def test_a_stage_before_the_effluent_record_gets_no_fluid_state(self):
        """The pre-amendment baseline precedes the effluent record, so its nearest
        sample is the injection peak -- the saltiest water of the run -- when the
        pre-amendment pore fluid was the freshest. Snapping to the nearest sample
        inverts the confounder at exactly the point the baseline comes from."""
        timeline = a_timeline()
        pre = timeline.points[0]
        assert pre.pore_volumes < min(EFF_PV)
        assert pre.fluid_conductivity_s_m is None
        assert pre.fluid_chemistry_source == "unspecified"
        assert any("outside the effluent record" in n for n in pre.notes)

    def test_mismatched_input_lengths_are_refused(self):
        with pytest.raises(ValueError, match="entries but there are"):
            a_timeline(stage_time_days=[0.0, 7.0])


def a_chargeability_only_timeline():
    """A timeline whose only residuals come from chargeability.

    With no identifiable tau the objective depends on the model's chargeability
    alone, so anything that flattens that output flattens the whole fit. That is
    what makes this the fixture for the rounding defect: with tau residuals in
    play the optimiser can still move through tau and the defect hides.
    """
    return build_observation_timeline(
        column="m_only",
        stage_labels=["day12", "day30", "day70"],
        stage_time_days=[12.0, 30.0, 70.0],
        observed_tau_s=[0.0231, 0.0037, 0.1506],
        observed_tau_s_std=[0.0149, 0.0095, 1.07],
        tau_identifiable=[False, False, False],
        sigma_real_us_cm=[695.0, 555.0, 85.0],
        observed_chargeability=[0.00088, 0.00097, 0.00461],
        observed_chargeability_std=[0.00009, 0.0001, 0.00046],
        effluent_pore_volumes=EFF_PV,
        effluent_conductivity_us_cm=EFF_EC,
        pore_volumes_per_day=0.0533,
        pore_volumes_at_day_zero=1.911,
    )


class TestParameterEstimationReportsWhatIsIdentifiable:
    def test_the_chargeability_channel_is_differentiable(self):
        """Guards the defect this work uncovered: the forward model rounded
        chargeability to four decimals, so a value near 9e-04 was piecewise
        constant, the Jacobian was exactly zero, and the optimiser reported
        convergence without having moved at all.

        Measured through a chargeability-only timeline. With tau residuals
        present the fit still moves through tau and the defect goes unseen.
        """
        result = estimate_forward_parameters(
            a_chargeability_only_timeline(),
            initial_pore_radius_m=1e-5,
            initial_surface_diffusivity_m2_s=1.3e-9,
            initial_surface_conductance_s=5e-9,
        )
        by_name = {p.name: p.value for p in result.parameters}
        assert abs(by_name["pore_radius_m"] - 1e-5) / 1e-5 > 1e-3, (
            "pore radius did not move on a chargeability-only objective: the "
            "model's chargeability output is piecewise constant"
        )

    def test_diffusivity_is_untouched_when_no_tau_is_identifiable(self):
        """Chargeability does not depend on D_eff, so with no usable tau there is
        nothing in the data that can move it. It must come back unrecovered."""
        result = estimate_forward_parameters(
            a_chargeability_only_timeline(), initial_surface_diffusivity_m2_s=1.3e-9
        )
        d_eff = next(p for p in result.parameters if p.name == "surface_diffusivity_m2_s")
        assert d_eff.value == pytest.approx(1.3e-9, rel=1e-6)
        assert not d_eff.identifiable

    def test_it_reduces_the_misfit(self):
        timeline = a_timeline()
        result = estimate_forward_parameters(timeline)
        assert result.converged
        assert result.n_residuals > 0
        assert result.chi_square < 1e4

    def test_parameters_with_intervals_wider_than_themselves_are_not_claimed(self):
        """tau constrains r^2/D_eff and chargeability constrains Sigma_s/r, so
        three unknowns are seen through two combinations. The estimator must say
        so rather than present one member of the family as the answer."""
        result = estimate_forward_parameters(a_timeline())
        for p in result.parameters:
            if p.std is not None and p.value > 0 and p.std / p.value > 0.5:
                assert not p.identifiable, f"{p.name} claimed despite a {p.std/p.value:.0%} interval"
        assert result.degenerate_combinations, "expected the degeneracy to be reported"

    def test_a_bad_reduced_chi_square_is_stated_not_buried(self):
        result = estimate_forward_parameters(a_timeline())
        if result.reduced_chi_square and result.reduced_chi_square > 3.0:
            assert "does not reproduce" in result.interpretation

    def test_a_timeline_without_fluid_chemistry_is_refused(self):
        """Not an empty result -- the forward model cannot be evaluated at all."""
        timeline = a_timeline(pore_volumes_per_day=None)
        with pytest.raises(ValueError, match="No timepoint carries fluid chemistry"):
            estimate_forward_parameters(timeline)

    def test_nothing_to_fit_is_refused(self):
        timeline = a_timeline(
            tau_identifiable=[False] * 5,
            observed_chargeability=[None] * 5,
            observed_chargeability_std=[None] * 5,
        )
        with pytest.raises(ValueError, match="No residuals"):
            estimate_forward_parameters(timeline)

    def test_an_absurd_starting_point_cannot_produce_an_absurd_answer(self):
        """Started at a 10 cm 'pore' and with the bounds removed, the optimiser
        walks a near-degenerate direction out to a pore radius of 1e22 m -- larger
        than the observable universe -- because nothing in the data opposes it.
        The bounds are what keep a degenerate fit inside the physics."""
        result = estimate_forward_parameters(
            a_chargeability_only_timeline(),
            initial_pore_radius_m=1e-1,
            initial_surface_diffusivity_m2_s=1e-3,
            initial_surface_conductance_s=1e-2,
        )
        by_name = {p.name: p.value for p in result.parameters}
        assert by_name["pore_radius_m"] <= 1e-2, by_name["pore_radius_m"]
        assert by_name["surface_diffusivity_m2_s"] <= 1e-7
        assert by_name["surface_conductance_s"] <= 1e-6

    def test_a_parameter_resting_on_a_bound_is_not_reported_as_recovered(self):
        result = estimate_forward_parameters(
            a_chargeability_only_timeline(), initial_pore_radius_m=1e-1,
        )
        radius = next(p for p in result.parameters if p.name == "pore_radius_m")
        if radius.value >= 1e-2 * 0.99:
            assert not radius.identifiable
            assert any("ran to its physical bound" in d for d in result.degenerate_combinations)

    def test_the_limitations_say_this_is_calibration_not_chemistry(self):
        result = estimate_forward_parameters(a_timeline())
        assert any("not chemistry" in l for l in result.limitations)


class TestTimeAxisReconciliation:
    """Recovering pore-volumes-per-day by matching two decay curves."""

    EFF_PV = [2.37, 2.88, 3.45, 4.00, 4.57, 5.13, 5.69, 6.25, 6.66, 7.38]
    EFF_EC = [6800.0, 2400.0, 2051.0, 1989.0, 641.0, 832.0, 521.0, 489.0, 432.0, 352.0]

    def _reconcile(self, **kw):
        from tools.inverse import reconcile_time_axis
        args = dict(
            stage_time_days=[7.0, 12.0, 30.0, 70.0],
            stage_bulk_conductivity_us_cm=[720.0, 690.0, 360.0, 70.0],
            effluent_pore_volumes=self.EFF_PV,
            effluent_conductivity_us_cm=self.EFF_EC,
        )
        args.update(kw)
        return reconcile_time_axis(**args)

    def test_it_recovers_a_plausible_flush_rate_and_formation_factor(self):
        r = self._reconcile()
        assert r.converged
        assert 0.01 < r.pore_volumes_per_day < 1.0
        assert 2.0 <= r.formation_factor <= 15.0, "outside what granular material shows"

    def test_it_never_claims_to_be_a_measurement(self):
        """Everything downstream inherits this scatter; calling it a flow rate
        would hide that."""
        r = self._reconcile()
        assert r.is_a_measurement is False
        assert r.relative_scatter_pct > 0
        assert any("not read from a flow record" in l for l in r.limitations)

    def test_multiple_starting_points_are_tried(self):
        """A single start returns whichever local minimum its guess fell into.
        Two single-start runs gave +/-34% and +/-47% alignments with different
        formation factors -- different answers, not a tolerance."""
        r = self._reconcile()
        assert r.n_starting_points > 1

    def test_the_result_does_not_depend_on_the_order_of_the_effluent_samples(self):
        import random
        pairs = list(zip(self.EFF_PV, self.EFF_EC))
        random.Random(7).shuffle(pairs)
        shuffled = self._reconcile(
            effluent_pore_volumes=[p for p, _ in pairs],
            effluent_conductivity_us_cm=[e for _, e in pairs],
        )
        assert shuffled.pore_volumes_per_day == pytest.approx(
            self._reconcile().pore_volumes_per_day, rel=1e-6
        )

    def test_an_implausible_formation_factor_is_called_out(self):
        """Bulk and effluent that do not describe the same flush should not come
        back as a confident alignment."""
        r = self._reconcile(stage_bulk_conductivity_us_cm=[7.0, 690.0, 36.0, 700.0])
        if not (2.0 <= r.formation_factor <= 15.0):
            assert any("outside the range" in l for l in r.limitations)

    @pytest.mark.parametrize("kw,match", [
        (dict(stage_time_days=[7.0, 12.0],
              stage_bulk_conductivity_us_cm=[720.0, 690.0]), "at least 3 stages"),
        (dict(stage_bulk_conductivity_us_cm=[720.0]), "differ in length"),
        (dict(stage_bulk_conductivity_us_cm=[720.0, 690.0, -1.0, 70.0]), "must be positive"),
    ])
    def test_unusable_input_is_refused(self, kw, match):
        with pytest.raises(ValueError, match=match):
            self._reconcile(**kw)


class TestConfounderBudget:
    """Splitting a chargeability change into the pore fluid and the surface."""

    def _budget(self, **kw):
        from tools.inverse import confounder_budget
        args = dict(
            labels=["day12", "day30", "day70", "day90"],
            fluid_conductivity_sm=[0.50, 0.20, 0.05, 0.02],
            observed_chargeability=[0.0010, 0.0025, 0.0100, 0.0250],
        )
        args.update(kw)
        return confounder_budget(**args)

    def test_a_pure_fluid_effect_is_identified_as_one(self):
        """m*sigma_w held exactly constant: the chargeability moved 25x and
        nothing about the surface changed."""
        b = self._budget(
            fluid_conductivity_sm=[0.50, 0.20, 0.05, 0.02],
            observed_chargeability=[0.0010, 0.0025, 0.0100, 0.0250],
        )
        assert b.surface_term_fold_change == pytest.approx(1.0, abs=0.01)
        assert b.chargeability_fold_change > 20
        assert b.explained_by_fluid
        assert b.verdict == "mostly_fluid"

    def test_a_real_surface_change_is_not_explained_away(self):
        """Chargeability held constant while the fluid changed 25x means the
        surface term moved 25x -- something about the surface did change."""
        b = self._budget(
            fluid_conductivity_sm=[0.50, 0.20, 0.05, 0.02],
            observed_chargeability=[0.005, 0.005, 0.005, 0.005],
        )
        assert b.verdict == "surface_change_survives"
        assert not b.explained_by_fluid

    def test_the_surface_term_is_the_product(self):
        b = self._budget()
        for p in b.points:
            assert p.surface_term == pytest.approx(p.chargeability * p.fluid_conductivity_s_m)

    def test_uncertainty_carries_into_the_surface_term(self):
        b = self._budget(observed_chargeability_std=[1e-4, 2e-4, 5e-4, 1e-3])
        assert b.points[0].surface_term_std == pytest.approx(1e-4 * 0.50)

    def test_a_short_series_is_flagged_as_weak(self):
        b = self._budget(labels=["a", "b"], fluid_conductivity_sm=[0.5, 0.05],
                         observed_chargeability=[0.001, 0.009])
        assert any("Only 2 points" in l for l in b.limitations)

    def test_it_never_claims_a_mineral(self):
        b = self._budget(observed_chargeability=[0.005] * 4)
        assert any("identifies no mineral" in l for l in b.limitations)

    # The SMI column (PNNL-30440 Fig 3.48, bulk-derived fluid): six well-measured
    # stages whose surface term rises 2.33x, plus a day-3 m of 0.024 +/- 0.029.
    _SMI = dict(
        labels=["day3", "day15", "day26", "day27", "day33", "day46", "day55"],
        fluid_conductivity_sm=[0.1082, 0.03344, 0.03398, 0.03341, 0.03341, 0.02925, 0.02929],
        observed_chargeability=[0.0240, 0.0695, 0.1079, 0.1399, 0.1618, 0.1543, 0.1423],
        observed_chargeability_std=[0.0289, 0.0032, 0.0072, 0.0136, 0.0173, 0.0091, 0.0070],
    )

    def test_an_m_indistinguishable_from_zero_does_not_set_the_fold_change(self):
        """Taken at face value day 3 makes m vary 6.7x and calls a 2.3x surface
        rise 'mostly fluid'. It must be flagged and left out instead."""
        b = self._budget(**self._SMI)
        assert b.excluded_from_fold_change == ["day3"]
        assert [p.determined for p in b.points] == [False] + [True] * 6
        assert b.chargeability_fold_change == pytest.approx(0.1618 / 0.0695, rel=1e-3)
        assert b.surface_term_fold_change == pytest.approx(2.33, abs=0.01)
        assert b.verdict == "surface_change_survives"
        assert any("day3" in l and "not distinguishable from zero" in l for l in b.limitations)
        assert len(b.points) == 7          # listed, not dropped

    def test_the_detection_line_is_two_sigma(self):
        common = dict(labels=["a", "b", "c"], fluid_conductivity_sm=[0.1, 0.1, 0.1],
                      observed_chargeability=[0.010, 0.010, 0.012])
        at = self._budget(**common, observed_chargeability_std=[0.005, 0.001, 0.001])
        below = self._budget(**common, observed_chargeability_std=[0.0051, 0.001, 0.001])
        assert at.excluded_from_fold_change == []
        assert below.excluded_from_fold_change == ["a"]

    def test_too_few_determined_points_give_no_verdict(self):
        b = self._budget(labels=["a", "b", "c"], fluid_conductivity_sm=[0.5, 0.2, 0.05],
                         observed_chargeability=[0.001, 0.002, 0.03],
                         observed_chargeability_std=[0.002, 0.003, 0.001])
        assert b.verdict == "undetermined"
        assert b.explained_by_fluid is None and b.surface_term_fold_change is None
        assert b.excluded_from_fold_change == ["a", "b"]

    def test_a_missing_error_is_taken_at_face_value_and_said(self):
        b = self._budget(observed_chargeability_std=[None, 2e-4, 5e-4, 1e-3])
        assert b.excluded_from_fold_change == []
        assert any("No chargeability error given for day12" in l for l in b.limitations)

    @pytest.mark.parametrize("kw,match", [
        (dict(observed_chargeability=[0.001]), "same length"),
        (dict(fluid_conductivity_sm=[0.5, 0.2, 0.0, 0.02]), "must both be positive"),
        (dict(labels=["a"], fluid_conductivity_sm=[0.5], observed_chargeability=[0.001]),
         "at least 2 points"),
    ])
    def test_unusable_input_is_refused(self, kw, match):
        with pytest.raises(ValueError, match=match):
            self._budget(**kw)


class TestAnUnderdeterminedFitSaysSo:
    def test_fewer_residuals_than_parameters_is_called_out(self):
        """chi2 near zero with 2 residuals and 3 parameters is arithmetic, not
        agreement, and must not read as a good fit."""
        timeline = a_timeline(
            tau_identifiable=[False] * 5,
            observed_chargeability=[0.0155, None, 0.00109, None, 0.00903],
            observed_chargeability_std=[0.0016, None, 0.00011, None, 0.0009],
        )
        result = estimate_forward_parameters(timeline)
        # With no resolved tau, D_eff moves no residual and is not fitted, so two
        # chargeabilities face two parameters (r, Sigma_s) -- and those enter only
        # as Sigma_s/r, so one direction is still free.
        assert result.n_parameters == 2
        assert any("affects no residual" in d for d in result.degenerate_combinations)
        assert any("no measurement constrains it" in d for d in result.degenerate_combinations)
        assert any("constrains nothing" in l for l in result.limitations)


class TestHoldingAParameterBreaksTheDegeneracy:
    """tau constrains r^2/D_eff and chargeability constrains Sigma_s/r, so three
    unknowns are seen through two combinations. Holding one is how the other two
    become recoverable, and the result has to say which was held."""

    EFF_PV = [2.37, 2.88, 3.45, 4.00, 4.57, 5.13, 5.69, 6.25, 6.66, 7.38]
    EFF_EC = [6800.0, 2400.0, 2051.0, 1989.0, 641.0, 832.0, 521.0, 489.0, 432.0, 352.0]

    def _timeline(self, taus, ms, tau_b, m_b):
        tl = build_observation_timeline(
            column="probe",
            stage_labels=[f"r{i}" for i in range(len(taus))],
            stage_time_days=[float(i) for i in range(len(taus))],
            observed_tau_s=taus, observed_tau_s_std=[None] * len(taus),
            tau_identifiable=[True] * len(taus),
            sigma_real_us_cm=[None] * len(taus),
            observed_chargeability=ms, observed_chargeability_std=[None] * len(ms),
            tau_s_reproducibility=tau_b, chargeability_reproducibility=m_b,
        )
        for p in tl.points:
            p.fluid_conductivity_s_m = 0.0109
            p.ionic_strength_mol_l = 0.001
            p.fluid_chemistry_source = "nominal"
        return tl

    def _real(self):
        # The three clean runs of col32_1mMNaCl, as measured.
        return self._timeline(
            [0.00225, 0.00254, 0.00252], [0.3795, 0.3882, 0.3505], 0.00016364, 0.019747
        )

    def test_holding_the_diffusivity_recovers_the_other_two(self):
        """Free, nothing is recovered. Held, both come back with intervals."""
        free = estimate_forward_parameters(self._real())
        held = estimate_forward_parameters(self._real(), hold_surface_diffusivity=True)
        assert held.n_parameters == 2 and free.n_parameters == 3
        by = {q.name: q for q in held.parameters}
        assert by["pore_radius_m"].identifiable
        assert by["surface_conductance_s"].identifiable
        assert by["pore_radius_m"].std is not None

    def test_the_held_parameter_is_never_claimed_as_recovered(self):
        held = estimate_forward_parameters(self._real(), hold_surface_diffusivity=True)
        d_eff = next(q for q in held.parameters if q.name == "surface_diffusivity_m2_s")
        assert d_eff.value == pytest.approx(1.3e-9)
        assert not d_eff.identifiable
        assert any("was held at its supplied value" in d for d in held.degenerate_combinations)

    def test_the_calibrated_model_actually_fits(self):
        """The point of recalibrating: reduced chi2 near 1 instead of hundreds."""
        held = estimate_forward_parameters(self._real(), hold_surface_diffusivity=True)
        assert held.reduced_chi_square is not None
        assert held.reduced_chi_square < 3.0, held.reduced_chi_square

    def test_the_fitted_radius_explains_the_tau_discrepancy(self):
        """tau goes as r^2, so the ~17x tau overestimate under a 10 um default
        should correspond to a fitted radius near 10/sqrt(17) = 2.4 um."""
        held = estimate_forward_parameters(self._real(), hold_surface_diffusivity=True)
        radius = next(q.value for q in held.parameters if q.name == "pore_radius_m")
        assert 1.5e-6 < radius < 4e-6, radius

    def test_holding_everything_is_refused(self):
        with pytest.raises(ValueError, match="nothing to fit"):
            estimate_forward_parameters(
                self._real(), hold_pore_radius=True,
                hold_surface_diffusivity=True, hold_surface_conductance=True,
            )

    def test_a_held_parameter_keeps_its_supplied_value_exactly(self):
        held = estimate_forward_parameters(
            self._real(), hold_surface_conductance=True,
            initial_surface_conductance_s=7.3e-9,
        )
        s = next(q for q in held.parameters if q.name == "surface_conductance_s")
        assert s.value == pytest.approx(7.3e-9, rel=1e-9)


class TestTheFitDoesNotNeedTheTimelineResent:
    """A live agent rebuilt the nested timeline by hand to pass it on, lost the
    fluid fields every time, and resent it twenty times. The combined tool takes
    the builder's own arguments, so there is nothing to copy."""

    def _builder_args(self):
        return dict(
            column="pair1", stage_labels=STAGES, stage_time_days=DAYS,
            observed_tau_s=[0.094, 0.131, 0.060, 0.206, 1.997],
            observed_tau_s_std=[0.380, 0.028, 0.012, 0.030, 0.925],
            tau_identifiable=[False, True, True, True, True],
            sigma_real_us_cm=[28.0, 720.0, 690.0, 360.0, 70.0],
            observed_chargeability=[0.0155, 0.00093, 0.00109, 0.00192, 0.00903],
            observed_chargeability_std=[0.0016, 0.00009, 0.00011, 0.00019, 0.0009],
            effluent_pore_volumes=EFF_PV, effluent_conductivity_us_cm=EFF_EC,
            pore_volumes_per_day=0.0533, pore_volumes_at_day_zero=1.911,
        )

    def test_it_matches_building_then_estimating(self):
        from tools.inverse import fit_forward_to_stages

        args = self._builder_args()
        combined = fit_forward_to_stages(**args, hold_surface_diffusivity=True)
        separate = estimate_forward_parameters(
            build_observation_timeline(**args), hold_surface_diffusivity=True)
        assert combined.n_residuals == separate.n_residuals > 0
        assert combined.chi_square == pytest.approx(separate.chi_square, rel=1e-9)
        for a, b in zip(combined.parameters, separate.parameters):
            assert (a.name, a.value) == (b.name, pytest.approx(b.value, rel=1e-9))

    def test_the_fit_options_reach_the_estimator(self):
        from tools.inverse import fit_forward_to_stages

        r = fit_forward_to_stages(**self._builder_args(), hold_surface_diffusivity=True,
                                  initial_surface_diffusivity_m2_s=2.0e-9)
        d = {p.name: p for p in r.parameters}["surface_diffusivity_m2_s"]
        assert d.value == pytest.approx(2.0e-9)

    def test_a_timeline_stripped_of_fluid_fields_says_what_arrived(self):
        """The old message told the agent to supply a flow rate it had supplied."""
        built = a_timeline()
        assert built.n_with_fluid_chemistry > 0
        stripped = built.model_copy(update={"points": [
            p.model_copy(update={"fluid_conductivity_s_m": None, "ionic_strength_mol_l": None})
            for p in built.points]})
        with pytest.raises(ValueError) as err:
            estimate_forward_parameters(stripped)
        msg = str(err.value)
        assert f"received {len(built.points)} point(s)" in msg
        assert "modeling_fit_forward_to_stages" in msg

    def test_registered_on_the_server(self):
        import asyncio
        from mcp_server import mcp_app

        names = {t.name for t in asyncio.run(mcp_app.list_tools())}
        assert "modeling_fit_forward_to_stages" in names


def test_fluid_state_with_divalent_composition_raises_ionic_strength():
    nacl = fluid_state_from_conductivity(2000.0)
    zn = fluid_state_from_conductivity(2000.0, composition_mmol_l={"Zn": 10.0, "Ca": 5.0, "Br": 30.0})
    assert zn.source == "phreeqc_composition_scaled" and zn.equivalent_nacl_mmol_L is None
    assert zn.ionic_strength_mol_l > 1.3 * nacl.ionic_strength_mol_l
    assert zn.composition_mmol_l["Br"] == pytest.approx(2 * (zn.composition_mmol_l["Zn"] + zn.composition_mmol_l["Ca"]), rel=1e-6)
    with pytest.raises(ValueError):
        fluid_state_from_conductivity(2000.0, composition_mmol_l={"Ca": 5.0, "Br": 5.0})
    with pytest.raises(ValueError):
        fluid_state_from_conductivity(2000.0, composition_mmol_l={"Xx": 5.0})
