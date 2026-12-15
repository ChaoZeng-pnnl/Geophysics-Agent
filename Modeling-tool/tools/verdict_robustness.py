"""How far the fluid-versus-surface verdicts can be pushed before they change.

Two questions the budget and the fluid-only prediction cannot answer about
themselves, both arising when each stage's pore fluid is supplied directly (a
protocol, an effluent window, or bulk sigma') rather than through an inferred
time axis (that case is modeling_timeline_sensitivity):

  stage_fluid_robustness       do the verdicts survive the fluid's own error, the
                               surface-salinity exponent and the reference stage?
  chargeability_error_tolerance  how much larger may the m errors be before the
                               fluid-only verdict turns? Single-fit errors
                               understate repeatability (3-24x on the NaCl
                               controls), so a verdict reported without this is
                               an overclaim waiting to happen.

Both re-run the registered tools; nothing here is new physics.
"""
from __future__ import annotations

import math
from collections import Counter
from typing import Annotated, Dict, List, Optional, Tuple

from src.schema import (
    ChargeabilityErrorTolerance,
    StageErrorTolerance,
    StageFluidRobustness,
    VerdictCombination,
)
from tools.fluid_correction import fluid_only_chargeability
from tools.inverse import confounder_budget, fluid_state_from_conductivity

_ROBUST_FRACTION = 0.9
_RESIDUAL_LIMIT = 2.0
_MIN_REL_M_ERROR_FOR_REFERENCE = 0.3
_MAX_RUNS = 60
_FLIP_TOLERANCE = 0.01


def _check_lengths(n: int, **seqs) -> None:
    for name, seq in seqs.items():
        if seq is not None and len(seq) != n:
            raise ValueError(f"{name} has {len(seq)} entries for {n} stages.")


def _default_reference(m: List[float], std: List[float]) -> int:
    for i, (mi, si) in enumerate(zip(m, std)):
        if si / mi < _MIN_REL_M_ERROR_FOR_REFERENCE:
            return i
    raise ValueError(
        f"No stage has m known to better than {_MIN_REL_M_ERROR_FOR_REFERENCE:.0%}; there is no "
        f"stage to anchor the fluid-only prediction on.")


def _fractions(values: List[str]) -> Dict[str, float]:
    c = Counter(values)
    return {k: round(v / len(values), 3) for k, v in sorted(c.items())}


def stage_fluid_robustness(
    labels: Annotated[List[str], "Stage labels, in time order."],
    fluid_conductivity_us_cm: Annotated[List[float], "Pore-fluid conductivity per stage (uS/cm)."],
    fluid_conductivity_std_us_cm: Annotated[
        List[float], "Its 1-sigma per stage (uS/cm), e.g. the spread of the effluent window."],
    observed_chargeability: Annotated[List[float], "Seigel chargeability per stage."],
    observed_chargeability_std: Annotated[List[float], "1-sigma per stage."],
    mean_pore_radius_m: Annotated[float, "Pore radius (m); the prediction depends on it weakly."],
    surface_salinity_exponents: Annotated[
        List[float],
        "The b values to try in Sigma_s ~ I^b, e.g. [0, measured, 0.5] -- the measured b from "
        "modeling_fit_surface_salinity_exponent or modeling_pool_surface_salinity_exponent.",
    ] = [0.0, 0.5],
    surface_salinity_exponent_std: Annotated[
        Optional[List[float]], "1-sigma for each b above; default 0 for all."] = None,
    reference_labels: Annotated[
        Optional[List[str]],
        "Reference stages to try. Default: the first stage whose m is known to better than 30%.",
    ] = None,
    pore_radius_std_fraction: float = 0.3,
    porosity: float = 0.35,
    temperature_c: float = 20.0,
) -> StageFluidRobustness:
    """Re-derive the budget and fluid-only verdicts across what was not measured.

    Every stage's fluid is moved together by -1, 0 and +1 of its own sigma
    (correlated, as when the stages share one source such as an effluent
    window or one formation-factor anchor), crossed with each exponent and each
    reference stage. The answer is how often each verdict holds. A verdict is
    called robust when it holds in at least 90% of runs.
    """
    n = len(labels)
    _check_lengths(n, fluid_conductivity_us_cm=fluid_conductivity_us_cm,
                   fluid_conductivity_std_us_cm=fluid_conductivity_std_us_cm,
                   observed_chargeability=observed_chargeability,
                   observed_chargeability_std=observed_chargeability_std)
    if n < 2:
        raise ValueError("need at least 2 stages.")
    if any(s is None or s <= 0 for s in observed_chargeability_std):
        raise ValueError("every stage needs a positive chargeability error; robustness without one "
                         "is not defined.")
    if any(s < 0 for s in fluid_conductivity_std_us_cm):
        raise ValueError("fluid errors cannot be negative.")
    if not surface_salinity_exponents:
        raise ValueError("give at least one surface-salinity exponent.")
    b_std = list(surface_salinity_exponent_std) if surface_salinity_exponent_std else [0.0] * len(
        surface_salinity_exponents)
    if len(b_std) != len(surface_salinity_exponents):
        raise ValueError("surface_salinity_exponent_std must match surface_salinity_exponents.")
    labels = [str(l) for l in labels]
    if reference_labels:
        for r in reference_labels:
            if r not in labels:
                raise ValueError(f"Reference label {r!r} is not a stage.")
        refs = [labels.index(r) for r in reference_labels]
    else:
        refs = [_default_reference(observed_chargeability, observed_chargeability_std)]
    shifts = [-1.0, 0.0, 1.0]
    n_runs = len(shifts) * len(surface_salinity_exponents) * len(refs)
    if n_runs > _MAX_RUNS:
        raise ValueError(f"{n_runs} runs requested; at most {_MAX_RUNS}. Try fewer exponents or "
                         f"reference stages.")

    cache: Dict[float, Tuple[float, float]] = {}

    def state(us_cm: float) -> Tuple[float, float]:
        key = round(us_cm, 9)
        if key not in cache:
            s = fluid_state_from_conductivity(us_cm, temperature_c=temperature_c)
            cache[key] = (s.fluid_conductivity_s_m, s.ionic_strength_mol_l)
        return cache[key]

    combos: Counter = Counter()
    budgets, fluids = [], []
    for shift in shifts:
        fluid = [v + shift * s for v, s in zip(fluid_conductivity_us_cm, fluid_conductivity_std_us_cm)]
        if any(v <= 0 for v in fluid):
            raise ValueError(f"a fluid shifted by {shift:+g} sigma is not positive; the fluid errors "
                             f"are larger than the values.")
        # Each stage's own error moves with its value: a conductivity error is a
        # relative one, so the shifted fluid keeps the same fractional error. Passing
        # the unshifted error broke the -1 sigma run whenever a stage's error was over
        # half its value (150 +/- 87 uS/cm became 63 +/- 87, which the fluid-only tool
        # rightly refuses). The unshifted run is unchanged.
        fluid_std = [e * f / v if v > 0 else e
                     for e, f, v in zip(fluid_conductivity_std_us_cm, fluid, fluid_conductivity_us_cm)]
        states = [state(v) for v in fluid]
        sw = [s[0] for s in states]
        ionic = [s[1] for s in states]
        budget = confounder_budget(labels=labels, fluid_conductivity_sm=sw,
                                   observed_chargeability=observed_chargeability,
                                   observed_chargeability_std=observed_chargeability_std)
        for b, bs in zip(surface_salinity_exponents, b_std):
            for ref in refs:
                fo = fluid_only_chargeability(
                    labels=labels, fluid_conductivity_sm=sw, ionic_strength_mol_l=ionic,
                    observed_chargeability=observed_chargeability,
                    observed_chargeability_std=observed_chargeability_std,
                    mean_pore_radius_m=mean_pore_radius_m, pore_radius_std_fraction=pore_radius_std_fraction,
                    reference_index=ref, porosity=porosity,
                    surface_salinity_exponent=b, surface_salinity_exponent_std=bs,
                    # each stage's own error stays in every run, so a single stage's fluid
                    # cannot read as a surface change; the shared shift tests the source
                    fluid_conductivity_std_sm=[e * 1e-4 for e in fluid_std])
                combos[(budget.verdict, fo.verdict)] += 1
                budgets.append(budget.verdict)
                fluids.append(fo.verdict)

    bf, ff = _fractions(budgets), _fractions(fluids)
    lb = max(bf.items(), key=lambda kv: kv[1])
    lf = max(ff.items(), key=lambda kv: kv[1])
    reading = (f"Across {n_runs} runs (fluid -1/0/+1 sigma x {len(surface_salinity_exponents)} exponent(s) "
               f"x {len(refs)} reference stage(s)): the fluid-only verdict is {lf[0]} in {lf[1]:.0%}, the "
               f"budget {lb[0]} in {lb[1]:.0%}. ")
    reading += ("The fluid-only verdict is robust to these inputs." if lf[1] >= _ROBUST_FRACTION else
                "The fluid-only verdict depends on inputs the data do not fix; report it as unsettled.")
    return StageFluidRobustness(
        n_runs=n_runs, fluid_shifts_sigma=shifts, exponents=list(surface_salinity_exponents),
        reference_labels=[labels[i] for i in refs],
        combinations=[VerdictCombination(budget_verdict=k[0], fluid_only_verdict=k[1], count=v)
                      for k, v in sorted(combos.items())],
        budget_verdicts=bf, fluid_only_verdicts=ff, leading_budget_verdict=lb[0],
        leading_fluid_only_verdict=lf[0], budget_robust=lb[1] >= _ROBUST_FRACTION,
        fluid_only_robust=lf[1] >= _ROBUST_FRACTION, interpretation=reading,
        limitations=[
            "Robust to these inputs is not robust to the chargeability errors: use "
            "modeling_chargeability_error_tolerance for that.",
            "The shared shift tests a bias in the fluid's source (all stages together); each "
            "stage's own error is carried in every run's residuals.",
            "The budget does not depend on the exponent or the reference; it is counted once per "
            "fluid shift for every combination.",
        ])


def chargeability_error_tolerance(
    labels: Annotated[List[str], "Stage labels, in time order."],
    fluid_conductivity_sm: Annotated[List[float], "Pore-fluid conductivity per stage (S/m)."],
    ionic_strength_mol_l: Annotated[List[float], "Ionic strength per stage (mol/L)."],
    observed_chargeability: Annotated[List[float], "Seigel chargeability per stage."],
    observed_chargeability_std: Annotated[List[float], "1-sigma per stage, as stated by the fit."],
    mean_pore_radius_m: Annotated[float, "Pore radius (m)."],
    reference_index: Annotated[
        Optional[int], "Reference stage; default the first with m known to better than 30%."] = None,
    surface_salinity_exponent: Annotated[
        Optional[float], "b in Sigma_s ~ I^b (measured or pooled). Required: the scan needs one verdict."
    ] = None,
    surface_salinity_exponent_std: float = 0.0,
    near_repeat_pairs: Annotated[
        Optional[List[List[str]]],
        "Pairs of stages close enough in time that little should have changed between them, "
        "e.g. [['day26','day27'], ['day46','day55']]. Their spread gives an empirical error "
        "multiple. Optional.",
    ] = None,
    max_factor: Annotated[float, "Largest error multiple to scan (at most 30)."] = 10.0,
    fluid_conductivity_std_sm: Annotated[
        Optional[List[Optional[float]]], "1-sigma of each stage's fluid (S/m); carried, not scaled."
    ] = None,
    pore_radius_std_fraction: float = 0.3,
    porosity: float = 0.35,
) -> ChargeabilityErrorTolerance:
    """Find how much larger the chargeability errors can be before the verdict turns.

    Every stage's error (reference included) is multiplied by k. For each stage
    that sits outside the fluid-only prediction at the stated errors, k is
    bisected to where it falls within 2 sigma; the verdict turns to
    fluid_explains at the largest of these. Each k is also given as a relative
    repeatability of m (k x std / m), the number to compare with replicate runs:
    the departure from the fluid holds while m repeats better than that.
    """
    n = len(labels)
    _check_lengths(n, fluid_conductivity_sm=fluid_conductivity_sm, ionic_strength_mol_l=ionic_strength_mol_l,
                   observed_chargeability=observed_chargeability,
                   observed_chargeability_std=observed_chargeability_std)
    if n < 2:
        raise ValueError("need at least 2 stages.")
    if any(s is None or s <= 0 for s in observed_chargeability_std):
        raise ValueError("every stage needs a positive chargeability error to scale.")
    if surface_salinity_exponent is None:
        raise ValueError(
            "give surface_salinity_exponent (measured or pooled b). Without it the fluid-only "
            "verdict brackets b = 0 and 0.5 and a single flip point is not defined.")
    if not 1.0 < max_factor <= 30.0:
        raise ValueError("max_factor must be in (1, 30].")
    labels = [str(l) for l in labels]
    m, s = list(observed_chargeability), list(observed_chargeability_std)
    ref = _default_reference(m, s) if reference_index is None else reference_index
    if not 0 <= ref < n:
        raise ValueError(f"reference_index {ref} is out of range for {n} stages.")

    if fluid_conductivity_std_sm is not None and len(fluid_conductivity_std_sm) != n:
        raise ValueError(f"fluid_conductivity_std_sm has {len(fluid_conductivity_std_sm)} entries for {n} stages.")

    def residuals(k: float, idx: List[int]) -> Dict[str, Optional[float]]:
        order = [ref] + [i for i in idx if i != ref]
        fs = None if fluid_conductivity_std_sm is None else [fluid_conductivity_std_sm[i] for i in order]
        fo = fluid_only_chargeability(
            labels=[labels[i] for i in order], fluid_conductivity_sm=[fluid_conductivity_sm[i] for i in order],
            ionic_strength_mol_l=[ionic_strength_mol_l[i] for i in order],
            observed_chargeability=[m[i] for i in order], observed_chargeability_std=[s[i] * k for i in order],
            mean_pore_radius_m=mean_pore_radius_m, pore_radius_std_fraction=pore_radius_std_fraction,
            reference_index=0, porosity=porosity, surface_salinity_exponent=surface_salinity_exponent,
            surface_salinity_exponent_std=surface_salinity_exponent_std, fluid_conductivity_std_sm=fs)
        return {p.label: p.residual_sigma_fitted for p in fo.points}

    def verdict(k: float) -> str:
        res = residuals(k, list(range(n)))
        known = [r for r in res.values() if r is not None]
        if not known:
            return "undetermined"
        return "fluid_explains" if all(abs(r) <= _RESIDUAL_LIMIT for r in known) else "surface_change_indicated"

    at_one = residuals(1.0, list(range(n)))
    stages = []
    for i, lbl in enumerate(labels):
        r1 = at_one.get(lbl)
        flip = None
        if i != ref and r1 is not None and abs(r1) > _RESIDUAL_LIMIT:
            if abs(residuals(max_factor, [i])[lbl]) > _RESIDUAL_LIMIT:
                flip = None   # still outside at max_factor
            else:
                lo, hi = 1.0, max_factor
                while hi - lo > _FLIP_TOLERANCE:
                    mid = 0.5 * (lo + hi)
                    if abs(residuals(mid, [i])[lbl]) > _RESIDUAL_LIMIT:
                        lo = mid
                    else:
                        hi = mid
                flip = round(hi, 2)
        stages.append(StageErrorTolerance(
            label=lbl, chargeability=m[i], chargeability_std=s[i],
            residual_sigma_at_stated_error=r1, flip_factor=flip,
            repeatability_threshold_fraction=None if flip is None else round(flip * s[i] / m[i], 4)))

    v1 = verdict(1.0)
    outside = [st for st in stages if st.residual_sigma_at_stated_error is not None
               and abs(st.residual_sigma_at_stated_error) > _RESIDUAL_LIMIT and st.label != labels[ref]]
    holds_beyond = [st.label for st in outside if st.flip_factor is None]
    flip_k, flip_rep = None, None
    if outside and not holds_beyond:
        last = max(outside, key=lambda st: st.flip_factor)
        flip_k, flip_rep = last.flip_factor, last.repeatability_threshold_fraction

    emp, near_sigma, v_emp = None, {}, None
    if near_repeat_pairs:
        z2 = []
        for pair in near_repeat_pairs:
            if len(pair) != 2 or pair[0] not in labels or pair[1] not in labels:
                raise ValueError(f"near-repeat pair {pair!r} must name two stages.")
            a, b = labels.index(pair[0]), labels.index(pair[1])
            z = (m[a] - m[b]) / math.sqrt(s[a] ** 2 + s[b] ** 2)
            near_sigma[f"{pair[0]}/{pair[1]}"] = round(abs(z), 3)
            z2.append(z * z)
        emp = round(max(1.0, math.sqrt(sum(z2) / len(z2))), 3)
        v_emp = verdict(emp)

    if v1 != "surface_change_indicated":
        reading = (f"At the stated errors the fluid-only verdict is {v1}; larger errors cannot create a "
                   f"departure, so there is no flip point to find.")
    elif holds_beyond:
        reading = (f"Stage(s) {', '.join(holds_beyond)} stay outside the fluid-only prediction even with "
                   f"errors {max_factor:g}x larger; the surface-change verdict does not rest on the error size.")
    else:
        reading = (f"The surface-change verdict holds until the m errors are {flip_k:g}x those stated, i.e. "
                   f"while m repeats to better than {flip_rep:.0%} at the stage that holds out longest. "
                   f"Compare that with replicate runs before reporting it.")
    if emp is not None:
        reading += (f" Near-repeat stages imply errors about {emp:g}x those stated (an upper reading if "
                    f"they hold real change); there the verdict is {v_emp}.")
    return ChargeabilityErrorTolerance(
        reference_label=labels[ref], verdict_at_stated_error=v1, stages=stages,
        verdict_flip_factor=flip_k, verdict_repeatability_threshold_fraction=flip_rep,
        max_factor=max_factor, empirical_factor=emp, near_repeat_sigma=near_sigma,
        verdict_at_empirical_factor=v_emp, interpretation=reading,
        limitations=[
            "Every stage's error is scaled by the same k. Errors that grow unevenly (one noisy "
            "stage) are not covered.",
            "Single-fit errors understate repeatability: on the NaCl controls the between-run "
            "scatter in m was 8.7x and 24x the single-fit error. Replicates are the real test.",
        ])
