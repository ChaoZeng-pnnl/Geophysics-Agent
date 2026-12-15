"""Pooling b, and how far the fluid-versus-surface verdicts can be pushed.

The flip points are checked against independent fluid_only_chargeability calls,
not against the tool's own arithmetic.
"""
import math

import pytest

from tools.fluid_correction import fluid_only_chargeability, pool_surface_salinity_exponent
from tools.inverse import fluid_state_from_conductivity

R = 20e-6


def _states(us_cm):
    st = [fluid_state_from_conductivity(v) for v in us_cm]
    return [s.fluid_conductivity_s_m for s in st], [s.ionic_strength_mol_l for s in st]


# ---------------------------------------------------------------------------
class TestPoolExponent:
    def test_inverse_variance_mean_and_error(self):
        p = pool_surface_salinity_exponent(labels=["2", "3"], exponents=[0.32, 0.37], exponent_std=[0.08, 0.07])
        w2, w3 = 1 / 0.08 ** 2, 1 / 0.07 ** 2
        assert p.exponent == pytest.approx((0.32 * w2 + 0.37 * w3) / (w2 + w3))
        assert p.exponent_std == pytest.approx(1 / math.sqrt(w2 + w3))   # consistent: not inflated
        assert p.consistent and p.degrees_of_freedom == 1

    def test_an_uncertain_fit_is_left_out_and_named(self):
        p = pool_surface_salinity_exponent(labels=["1", "2", "3"], exponents=[-0.2, 0.32, 0.37],
                                           exponent_std=[0.45, 0.08, 0.07])
        assert p.excluded_labels == ["1"] and p.used_labels == ["2", "3"]
        assert "Left out" in p.interpretation
        none = pool_surface_salinity_exponent(labels=["a", "b"], exponents=[0.3, 0.4], exponent_std=[None, 0.1])
        assert none.excluded_labels == ["a"]

    def test_disagreeing_fits_inflate_the_error_and_say_so(self):
        p = pool_surface_salinity_exponent(labels=["a", "b"], exponents=[0.1, 0.5], exponent_std=[0.05, 0.05])
        bare = 1 / math.sqrt(2 / 0.05 ** 2)
        assert p.chi_square == pytest.approx(32.0)
        assert p.exponent_std == pytest.approx(bare * math.sqrt(32.0))
        assert not p.consistent and "disagree" in p.interpretation

    def test_nothing_usable_is_refused(self):
        with pytest.raises(ValueError, match="nothing to pool"):
            pool_surface_salinity_exponent(labels=["a"], exponents=[0.3], exponent_std=[0.5])

    def test_mismatched_lengths_are_refused(self):
        with pytest.raises(ValueError, match="must match"):
            pool_surface_salinity_exponent(labels=["a", "b"], exponents=[0.3], exponent_std=[0.1, 0.1])


# ---------------------------------------------------------------------------
class TestStageFluidRobustness:
    def _args(self, **kw):
        a = dict(labels=["s1", "s2", "s3"], fluid_conductivity_us_cm=[300.0, 300.0, 300.0],
                 fluid_conductivity_std_us_cm=[30.0, 30.0, 30.0],
                 observed_chargeability=[0.070, 0.071, 0.150],
                 observed_chargeability_std=[0.003, 0.003, 0.006], mean_pore_radius_m=R,
                 surface_salinity_exponents=[0.35])
        a.update(kw)
        return a

    def test_a_doubled_m_at_constant_fluid_is_a_robust_surface_change(self):
        from tools.verdict_robustness import stage_fluid_robustness
        r = stage_fluid_robustness(**self._args())
        assert r.n_runs == 3
        assert r.fluid_only_verdicts == {"surface_change_indicated": 1.0} and r.fluid_only_robust
        assert sum(c.count for c in r.combinations) == r.n_runs

    def test_every_stage_fluid_is_moved_by_its_own_sigma(self, monkeypatch):
        import tools.verdict_robustness as vr
        seen = []
        real = vr.fluid_state_from_conductivity

        def spy(v, **kw):
            seen.append(round(v, 6))
            return real(v, **kw)
        monkeypatch.setattr(vr, "fluid_state_from_conductivity", spy)
        vr.stage_fluid_robustness(**self._args(fluid_conductivity_us_cm=[300.0, 320.0, 340.0],
                                               fluid_conductivity_std_us_cm=[30.0, 10.0, 20.0]))
        assert {270.0, 300.0, 330.0, 310.0, 320.0, 330.0, 320.0, 340.0, 360.0} <= set(seen)

    def test_a_fluid_error_over_half_its_value_still_runs_all_shifts(self):
        """Live regression 2026-11-11: 150 +/- 87 uS/cm shifted -1 sigma is 63, and the
        unshifted error (87) made the fluid-only tool refuse every run."""
        from tools.verdict_robustness import stage_fluid_robustness
        r = stage_fluid_robustness(labels=["pre", "day70"], fluid_conductivity_us_cm=[150.0, 415.0],
                                   fluid_conductivity_std_us_cm=[87.0, 64.0],
                                   observed_chargeability=[0.08747, 0.066868],
                                   observed_chargeability_std=[0.00111, 0.004868], mean_pore_radius_m=R,
                                   surface_salinity_exponents=[0.35])
        assert r.n_runs == 3 and sum(c.count for c in r.combinations) == 3

    def test_the_shifted_fluid_keeps_its_relative_error(self, monkeypatch):
        import tools.verdict_robustness as vr
        errors = []
        real = vr.fluid_only_chargeability

        def spy(**kw):
            errors.append([round(e * 1e4, 6) for e in kw["fluid_conductivity_std_sm"]])
            return real(**kw)
        monkeypatch.setattr(vr, "fluid_only_chargeability", spy)
        vr.stage_fluid_robustness(**self._args(fluid_conductivity_us_cm=[300.0, 320.0, 340.0],
                                               fluid_conductivity_std_us_cm=[30.0, 10.0, 20.0]))
        # shifts -1, 0, +1: each error scales with its shifted fluid; the unshifted run is untouched
        assert errors == [[27.0, 9.6875, 18.823529], [30.0, 10.0, 20.0], [33.0, 10.3125, 21.176471]]

    def test_a_verdict_split_by_the_exponent_is_not_robust(self):
        """Stage 2 at a fluid 10x saltier, its m set to what b = 0.5 predicts: the
        fluid explains it at b = 0.5 and not at b = 0, so neither verdict reaches 90%."""
        from tools.verdict_robustness import stage_fluid_robustness
        sw, ionic = _states([300.0, 3000.0])
        pred = fluid_only_chargeability(labels=["s1", "s2"], fluid_conductivity_sm=sw, ionic_strength_mol_l=ionic,
                                        observed_chargeability=[0.10, 0.05], observed_chargeability_std=[0.001, 0.001],
                                        mean_pore_radius_m=R, surface_salinity_exponent=0.5)
        m2 = pred.points[1].predicted_scaled_surface      # Sigma_s ~ sqrt(I), b = 0.5
        r = stage_fluid_robustness(labels=["s1", "s2"], fluid_conductivity_us_cm=[300.0, 3000.0],
                                   fluid_conductivity_std_us_cm=[0.0, 0.0], observed_chargeability=[0.10, m2],
                                   observed_chargeability_std=[0.001, 0.001], mean_pore_radius_m=R,
                                   surface_salinity_exponents=[0.0, 0.5])
        assert r.fluid_only_verdicts == {"fluid_explains": 0.5, "surface_change_indicated": 0.5}
        assert not r.fluid_only_robust and "unsettled" in r.interpretation

    @pytest.mark.parametrize("kw,match", [
        (dict(observed_chargeability_std=[0.003, None, 0.006]), "positive chargeability error"),
        (dict(fluid_conductivity_std_us_cm=[400.0, 30.0, 30.0]), "not positive"),
        (dict(reference_labels=["nope"]), "not a stage"),
        (dict(surface_salinity_exponents=[0.0] * 11, reference_labels=["s1", "s2"]), "at most"),
        (dict(fluid_conductivity_us_cm=[300.0, 300.0]), "entries for 3 stages"),
    ])
    def test_unusable_input_is_refused(self, kw, match):
        from tools.verdict_robustness import stage_fluid_robustness
        with pytest.raises(ValueError, match=match):
            stage_fluid_robustness(**self._args(**kw))


# ---------------------------------------------------------------------------
class TestChargeabilityErrorTolerance:
    LABELS = ["s1", "s2", "s3", "s4"]
    M = [0.070, 0.071, 0.110, 0.150]
    STD = [0.003, 0.003, 0.006, 0.006]

    def _args(self, **kw):
        sw, ionic = _states([300.0] * 4)
        a = dict(labels=self.LABELS, fluid_conductivity_sm=sw, ionic_strength_mol_l=ionic,
                 observed_chargeability=self.M, observed_chargeability_std=self.STD, mean_pore_radius_m=R,
                 surface_salinity_exponent=0.35, surface_salinity_exponent_std=0.05)
        a.update(kw)
        return a

    def _verdict(self, k):
        a = self._args()
        r = fluid_only_chargeability(
            labels=a["labels"], fluid_conductivity_sm=a["fluid_conductivity_sm"],
            ionic_strength_mol_l=a["ionic_strength_mol_l"], observed_chargeability=self.M,
            observed_chargeability_std=[s * k for s in self.STD], mean_pore_radius_m=R,
            surface_salinity_exponent=0.35, surface_salinity_exponent_std=0.05)
        return r.verdict

    def test_the_flip_is_where_an_independent_call_turns(self):
        from tools.verdict_robustness import chargeability_error_tolerance
        t = chargeability_error_tolerance(**self._args())
        assert t.verdict_at_stated_error == "surface_change_indicated"
        k = t.verdict_flip_factor
        assert k is not None and 1.0 < k < 10.0
        assert self._verdict(k - 0.05) == "surface_change_indicated"
        assert self._verdict(k + 0.01) == "fluid_explains"

    def test_the_verdict_flip_is_the_last_stage_to_fall_back(self):
        from tools.verdict_robustness import chargeability_error_tolerance
        t = chargeability_error_tolerance(**self._args())
        flips = {s.label: s.flip_factor for s in t.stages}
        assert flips["s1"] is None and flips["s2"] is None       # reference, and a stage already within
        assert flips["s3"] < flips["s4"] == t.verdict_flip_factor

    def test_each_flip_is_given_as_a_relative_repeatability(self):
        from tools.verdict_robustness import chargeability_error_tolerance
        t = chargeability_error_tolerance(**self._args())
        s4 = next(s for s in t.stages if s.label == "s4")
        assert s4.repeatability_threshold_fraction == pytest.approx(s4.flip_factor * 0.006 / 0.150, abs=1e-4)
        assert t.verdict_repeatability_threshold_fraction == s4.repeatability_threshold_fraction
        assert f"{t.verdict_repeatability_threshold_fraction:.0%}" in t.interpretation

    def test_a_departure_beyond_the_scan_is_said_to_hold(self):
        from tools.verdict_robustness import chargeability_error_tolerance
        t = chargeability_error_tolerance(**self._args(max_factor=1.5))
        assert t.verdict_flip_factor is None
        assert "do" in t.interpretation and "not rest on the error size" in t.interpretation

    def test_no_departure_means_no_flip(self):
        from tools.verdict_robustness import chargeability_error_tolerance
        t = chargeability_error_tolerance(**self._args(observed_chargeability=[0.070, 0.071, 0.069, 0.072]))
        assert t.verdict_at_stated_error == "fluid_explains" and t.verdict_flip_factor is None
        assert all(s.flip_factor is None for s in t.stages)

    def test_near_repeat_pairs_give_an_empirical_factor(self):
        from tools.verdict_robustness import chargeability_error_tolerance
        t = chargeability_error_tolerance(**self._args(near_repeat_pairs=[["s1", "s2"], ["s3", "s4"]]))
        z1 = 0.001 / math.sqrt(2 * 0.003 ** 2)
        z2 = 0.040 / math.sqrt(2 * 0.006 ** 2)
        assert t.near_repeat_sigma["s3/s4"] == pytest.approx(z2, abs=1e-3)
        assert t.empirical_factor == pytest.approx(math.sqrt((z1 ** 2 + z2 ** 2) / 2), abs=1e-3)
        assert t.verdict_at_empirical_factor == self._verdict(t.empirical_factor)

    def test_the_empirical_factor_never_shrinks_the_errors(self):
        from tools.verdict_robustness import chargeability_error_tolerance
        t = chargeability_error_tolerance(**self._args(near_repeat_pairs=[["s1", "s2"]]))
        assert t.near_repeat_sigma["s1/s2"] < 1 and t.empirical_factor == 1.0

    @pytest.mark.parametrize("kw,match", [
        (dict(surface_salinity_exponent=None), "surface_salinity_exponent"),
        (dict(max_factor=1.0), "max_factor"),
        (dict(near_repeat_pairs=[["s1", "zz"]]), "must name two stages"),
        (dict(observed_chargeability_std=[0.003, 0.0, 0.006, 0.006]), "positive chargeability error"),
    ])
    def test_unusable_input_is_refused(self, kw, match):
        from tools.verdict_robustness import chargeability_error_tolerance
        with pytest.raises(ValueError, match=match):
            chargeability_error_tolerance(**self._args(**kw))


# ---------------------------------------------------------------------------
class TestFluidErrorIsCarried:
    """Found by the synthetic column: a precise m against a fluid taken as exact read an
    ordinary 10% fluid error as a surface change."""

    def _case(self):
        true_us = [300.0, 2400.0, 900.0]
        sw, ionic = _states(true_us)
        exact = fluid_only_chargeability(labels=["d0", "d5", "d20"], fluid_conductivity_sm=sw,
                                         ionic_strength_mol_l=ionic, observed_chargeability=[0.04, 0.02, 0.03],
                                         observed_chargeability_std=[0.0004, 0.0004, 0.0004],
                                         mean_pore_radius_m=R, surface_salinity_exponent=0.35)
        m_true = [0.04] + [p.predicted_fitted_exponent for p in exact.points[1:]]
        measured_us = [300.0, 2400.0, 900.0 * 1.10]            # day 20 reads 10% high
        msw, mion = _states(measured_us)
        return dict(labels=["d0", "d5", "d20"], fluid_conductivity_sm=msw, ionic_strength_mol_l=mion,
                    observed_chargeability=m_true, observed_chargeability_std=[0.0004] * 3,
                    mean_pore_radius_m=R, surface_salinity_exponent=0.35), [0.05 * v * 1e-4 for v in measured_us]

    def test_without_the_fluid_error_a_fluid_scatter_reads_as_a_surface_change(self):
        args, _ = self._case()
        r = fluid_only_chargeability(**args)
        assert abs(r.points[2].residual_sigma_fitted) > 2
        assert any("No fluid error was supplied" in l for l in r.limitations)

    def test_with_it_the_same_stage_is_explained_by_the_fluid(self):
        args, fstd = self._case()
        r = fluid_only_chargeability(**args, fluid_conductivity_std_sm=fstd)
        assert abs(r.points[2].residual_sigma_fitted) <= 2
        assert r.verdict == "fluid_explains"
        assert not any("No fluid error was supplied" in l for l in r.limitations)

    def test_the_reference_fluid_error_reaches_every_stage(self):
        args, fstd = self._case()
        only_ref = [fstd[0], 0.0, 0.0]
        r = fluid_only_chargeability(**args, fluid_conductivity_std_sm=only_ref)
        bare = fluid_only_chargeability(**args, fluid_conductivity_std_sm=[0.0, 0.0, 0.0])
        for p, q in zip(r.points[1:], bare.points[1:]):
            assert p.predicted_fitted_exponent_std > q.predicted_fitted_exponent_std

    def test_the_fitted_prediction_reports_its_error(self):
        args, fstd = self._case()
        r = fluid_only_chargeability(**args, fluid_conductivity_std_sm=fstd)
        p = r.points[2]
        assert p.predicted_fitted_exponent_std > 0
        assert p.residual_sigma_fitted == pytest.approx(
            (p.observed_chargeability - p.predicted_fitted_exponent)
            / math.hypot(p.observed_chargeability_std, p.predicted_fitted_exponent_std), abs=2e-3)

    @pytest.mark.parametrize("bad,match", [([1e-4], "entries for 3 stages"),
                                           ([-1e-5, 0, 0], "non-negative"),
                                           ([1.0, 0, 0], "smaller than")])
    def test_unusable_fluid_errors_are_refused(self, bad, match):
        args, _ = self._case()
        with pytest.raises(ValueError, match=match):
            fluid_only_chargeability(**args, fluid_conductivity_std_sm=bad)

    def test_robustness_carries_each_stages_own_error(self):
        """The shared shift alone called the false change robust; with each stage's error
        in the residuals it is not a change at all."""
        from tools.verdict_robustness import stage_fluid_robustness
        args, fstd = self._case()
        r = stage_fluid_robustness(labels=args["labels"], fluid_conductivity_us_cm=[300.0, 2400.0, 990.0],
                                   fluid_conductivity_std_us_cm=[15.0, 120.0, 49.5],
                                   observed_chargeability=args["observed_chargeability"],
                                   observed_chargeability_std=[0.0004] * 3, mean_pore_radius_m=R,
                                   surface_salinity_exponents=[0.35])
        assert r.fluid_only_verdicts.get("fluid_explains", 0) >= 2 / 3


class TestImplausibleExponentIsFlagged:
    """On the synthetic column a biased m (an unresolved second relaxation) gave b = 0.65-0.92
    against a true 0.35; theory allows 0-0.5."""

    def _fit(self, m_day5):
        from tools.fluid_correction import fit_surface_salinity_exponent
        sw, ionic = _states([300.0, 2400.0])
        return fit_surface_salinity_exponent(labels=["d0", "d5"], fluid_conductivity_sm=sw, ionic_strength_mol_l=ionic,
                                             observed_chargeability=[0.04, m_day5],
                                             observed_chargeability_std=[0.0005, 0.0005],
                                             calibration_labels=["d0", "d5"], mean_pore_radius_m=R)

    def test_a_b_inside_the_range_is_plausible(self):
        sw, ionic = _states([300.0, 2400.0])
        exact = fluid_only_chargeability(labels=["d0", "d5"], fluid_conductivity_sm=sw, ionic_strength_mol_l=ionic,
                                         observed_chargeability=[0.04, 0.02], observed_chargeability_std=[0.0005] * 2,
                                         mean_pore_radius_m=R, surface_salinity_exponent=0.35)
        fit = self._fit(exact.points[1].predicted_fitted_exponent)
        assert fit.exponent == pytest.approx(0.35, abs=0.02) and fit.physically_plausible

    def test_a_b_far_above_half_is_flagged(self):
        sw, ionic = _states([300.0, 2400.0])
        exact = fluid_only_chargeability(labels=["d0", "d5"], fluid_conductivity_sm=sw, ionic_strength_mol_l=ionic,
                                         observed_chargeability=[0.04, 0.02], observed_chargeability_std=[0.0005] * 2,
                                         mean_pore_radius_m=R, surface_salinity_exponent=0.85)
        fit = self._fit(exact.points[1].predicted_fitted_exponent)
        assert fit.exponent > 0.7 and not fit.physically_plausible
        assert "do not base a verdict on it" in fit.interpretation
