"""Remove the pore-fluid effect from chargeability with the forward model itself.

confounder_budget asks whether m x sigma_w stays constant. That is the
surface-conduction limit of m = Sigma_s / (sigma_w r/3 + Sigma_s): right while m
is small, and blind to whether Sigma_s itself changes with salinity -- which, in
the model's own surface-conductance scaling, it does (Sigma_s ~ sqrt(I)). Here
the forward model predicts each stage's m from the reference stage and the fluid
alone, under both hypotheses, and the residuals say whether anything else is
needed.
"""
from __future__ import annotations

import math
from typing import Annotated, List, Optional

from scipy.optimize import brentq

from src.schema import (
    FluidOnlyPoint,
    FluidOnlyPrediction,
    PooledSurfaceSalinityExponent,
    SurfaceSalinityExponent,
)
from tools.openpnm_tools import estimate_sip_parameters

_RESIDUAL_LIMIT = 2.0
_SIGMA_S_BOUNDS = (1e-14, 1e-4)


def _m(radius, spread, sigma_w, ionic, sigma_s, porosity) -> float:
    return estimate_sip_parameters(
        mean_pore_radius_m=radius, std_pore_radius_m=radius * spread,
        fluid_conductivity_sm=sigma_w, ionic_strength_mol_l=ionic,
        surface_conductance_s=sigma_s, porosity=porosity,
    ).chargeability_mean


def _sigma_s_matching(m_target, radius, spread, sigma_w, ionic, porosity) -> float:
    lo, hi = _SIGMA_S_BOUNDS
    f = lambda log_s: _m(radius, spread, sigma_w, ionic, math.exp(log_s), porosity) - m_target
    a, b = math.log(lo), math.log(hi)
    if f(a) > 0 or f(b) < 0:
        raise ValueError(
            f"No surface conductance in [{lo:g}, {hi:g}] S reproduces m = {m_target:g} at "
            f"the reference stage; the chargeability is outside what this model produces."
        )
    return math.exp(brentq(f, a, b, xtol=1e-10))


def _verdict(residuals: List[Optional[float]]) -> str:
    known = [r for r in residuals if r is not None]
    if not known:
        return "undetermined"
    return "fluid_explains" if all(abs(r) <= _RESIDUAL_LIMIT for r in known) else "surface_change_indicated"


def fluid_only_chargeability(
    labels: Annotated[List[str], "Stage labels, in time order."],
    fluid_conductivity_sm: Annotated[List[float], "Pore-fluid conductivity per stage (S/m)."],
    ionic_strength_mol_l: Annotated[List[float], "Ionic strength per stage (mol/L)."],
    observed_chargeability: Annotated[List[float], "Seigel chargeability per stage."],
    observed_chargeability_std: Annotated[
        List[Optional[float]], "1-sigma per stage; between-run scatter where available."
    ],
    mean_pore_radius_m: Annotated[
        float,
        "Pore radius (m), e.g. from modeling_column_calibration or a forward fit. The "
        "prediction depends on it only weakly, because the reference stage fixes "
        "Sigma_s/r.",
    ],
    pore_radius_std_fraction: Annotated[float, "Pore-size spread as a fraction of r."] = 0.3,
    reference_index: Annotated[int, "Which stage anchors the surface; default the first."] = 0,
    porosity: float = 0.35,
    surface_salinity_exponent: Annotated[
        Optional[float],
        "b in Sigma_s ~ I^b from modeling_fit_surface_salinity_exponent. When given, the "
        "verdict uses it instead of the two fixed readings (b = 0 and b = 0.5).",
    ] = None,
    surface_salinity_exponent_std: Annotated[float, "Its 1-sigma, carried into every prediction."] = 0.0,
    exponent_calibration_labels: Annotated[
        Optional[List[str]], "Stages used to fit b; they are marked and do not count as tests."
    ] = None,
    fluid_conductivity_std_sm: Annotated[
        Optional[List[Optional[float]]],
        "1-sigma of each stage's fluid conductivity (S/m), e.g. the effluent window's spread "
        "or a measurement error. Carried into every prediction, the reference stage's "
        "included. Omit only when the fluid is known exactly; a precise chargeability "
        "against an unstated fluid error reads ordinary fluid scatter as a surface change.",
    ] = None,
) -> FluidOnlyPrediction:
    """Predict each stage's chargeability from the fluid change alone.

    The surface conductance is set so the reference stage is reproduced exactly;
    every other stage is then predicted with the surface unchanged, under two
    readings of "unchanged": Sigma_s constant, and Sigma_s following salinity as
    sqrt(I). A stage that departs from both by more than 2 sigma needs a change
    in the solid; one that fits either is explained by the water. When the two
    readings disagree, the verdict depends on how the surface conductance scales
    with salinity, and this says so rather than picking one -- unless a fitted
    exponent is supplied, in which case that data-calibrated reading decides.
    """
    n = len(labels)
    for name, seq in (("fluid_conductivity_sm", fluid_conductivity_sm),
                      ("ionic_strength_mol_l", ionic_strength_mol_l),
                      ("observed_chargeability", observed_chargeability),
                      ("observed_chargeability_std", observed_chargeability_std)):
        if len(seq) != n:
            raise ValueError(f"{name} has {len(seq)} entries for {n} stages.")
    if n < 2:
        raise ValueError("Need at least two stages: a reference and one to predict.")
    if not 0 <= reference_index < n:
        raise ValueError(f"reference_index {reference_index} is outside 0..{n - 1}.")
    if any(v is None or v <= 0 for v in list(fluid_conductivity_sm) + list(ionic_strength_mol_l)):
        raise ValueError("Every stage needs a positive fluid conductivity and ionic strength.")
    if any(m is None or not 0 < m < 1 for m in observed_chargeability):
        raise ValueError("Chargeability must lie in (0, 1) at every stage.")
    fstd = list(fluid_conductivity_std_sm) if fluid_conductivity_std_sm is not None else [None] * n
    if len(fstd) != n:
        raise ValueError(f"fluid_conductivity_std_sm has {len(fstd)} entries for {n} stages.")
    if any(v is not None and (v < 0 or v >= fluid_conductivity_sm[i]) for i, v in enumerate(fstd)):
        raise ValueError("A fluid error must be non-negative and smaller than the fluid conductivity.")

    k = reference_index
    r, spread = mean_pore_radius_m, pore_radius_std_fraction
    m_ref, m_ref_std = observed_chargeability[k], observed_chargeability_std[k]
    s_ref = _sigma_s_matching(m_ref, r, spread, fluid_conductivity_sm[k], ionic_strength_mol_l[k], porosity)

    # The reference is itself uncertain; carry that into every prediction.
    bracket = []
    if m_ref_std:
        for m_edge in (max(m_ref - m_ref_std, 1e-6), min(m_ref + m_ref_std, 0.999)):
            bracket.append(_sigma_s_matching(m_edge, r, spread, fluid_conductivity_sm[k],
                                             ionic_strength_mol_l[k], porosity))

    # The reference stage's fluid error moves the fitted surface conductance, and with it
    # every prediction. Ionic strength is shifted in proportion (NaCl-equivalent, I ~ sigma_w).
    ref_edges = []
    if fstd[k]:
        for sgn in (-1.0, 1.0):
            f = 1.0 + sgn * fstd[k] / fluid_conductivity_sm[k]
            ref_edges.append((_sigma_s_matching(m_ref, r, spread, fluid_conductivity_sm[k] * f,
                                                ionic_strength_mol_l[k] * f, porosity),
                              ionic_strength_mol_l[k] * f))

    def fluid_spread(i, reading):
        """1-sigma of stage i's prediction from the fluid errors (its own and the reference's)."""
        sw, ionic, ik = fluid_conductivity_sm[i], ionic_strength_mol_l[i], ionic_strength_mol_l[k]

        def pred(sw_, ionic_, s_, ik_):
            ratio = ionic_ / ik_
            factor = {"c": 1.0, "s": math.sqrt(ratio),
                      "f": ratio ** (surface_salinity_exponent or 0.0)}[reading]
            return _m(r, spread, sw_, ionic_, s_ * factor, porosity)
        own = ref = 0.0
        if fstd[i] and i != k:
            f = fstd[i] / sw
            e = [pred(sw * (1 + d), ionic * (1 + d), s_ref, ik) for d in (-f, f)]
            own = abs(e[1] - e[0]) / 2.0
        if ref_edges and i != k:
            e = [pred(sw, ionic, s_e, ik_e) for s_e, ik_e in ref_edges]
            ref = abs(e[1] - e[0]) / 2.0
        return math.hypot(own, ref)

    points: List[FluidOnlyPoint] = []
    for i in range(n):
        sw, ionic = fluid_conductivity_sm[i], ionic_strength_mol_l[i]
        scale = math.sqrt(ionic / ionic_strength_mol_l[k])
        pred_c = _m(r, spread, sw, ionic, s_ref, porosity)
        pred_s = _m(r, spread, sw, ionic, s_ref * scale, porosity)
        spread_pred = 0.0
        if bracket:
            edges = [_m(r, spread, sw, ionic, s, porosity) for s in bracket]
            edges_s = [_m(r, spread, sw, ionic, s * scale, porosity) for s in bracket]
            spread_pred = max(abs(edges[1] - edges[0]), abs(edges_s[1] - edges_s[0])) / 2.0
        spread_pred = math.hypot(spread_pred, max(fluid_spread(i, "c"), fluid_spread(i, "s")))
        obs, obs_std = observed_chargeability[i], observed_chargeability_std[i]
        calibrating = labels[i] in (exponent_calibration_labels or [])
        pred_f = res_f = spread_f = None
        if surface_salinity_exponent is not None:
            ratio = ionic / ionic_strength_mol_l[k]
            pred_f = _m(r, spread, sw, ionic, s_ref * ratio ** surface_salinity_exponent, porosity)
            spread_f = 0.0
            if bracket:
                e = [_m(r, spread, sw, ionic, s * ratio ** surface_salinity_exponent, porosity)
                     for s in bracket]
                spread_f = abs(e[1] - e[0]) / 2.0
            if surface_salinity_exponent_std:
                e = [_m(r, spread, sw, ionic, s_ref * ratio ** (surface_salinity_exponent + d), porosity)
                     for d in (-surface_salinity_exponent_std, surface_salinity_exponent_std)]
                spread_f = math.hypot(spread_f, abs(e[1] - e[0]) / 2.0)
            spread_f = math.hypot(spread_f, fluid_spread(i, "f"))
            if i != k and obs_std and not calibrating:
                res_f = (obs - pred_f) / math.sqrt(obs_std ** 2 + spread_f ** 2)
        res_c = res_s = None
        if i != k and obs_std:
            sigma = math.sqrt(obs_std ** 2 + spread_pred ** 2)
            res_c, res_s = (obs - pred_c) / sigma, (obs - pred_s) / sigma
        points.append(FluidOnlyPoint(
            label=labels[i], fluid_conductivity_s_m=sw, ionic_strength_mol_l=ionic,
            observed_chargeability=obs, observed_chargeability_std=obs_std,
            predicted_constant_surface=pred_c, predicted_scaled_surface=pred_s,
            prediction_std=spread_pred,
            residual_sigma_constant=None if res_c is None else round(res_c, 3),
            residual_sigma_scaled=None if res_s is None else round(res_s, 3),
            predicted_fitted_exponent=pred_f,
            predicted_fitted_exponent_std=spread_f,
            residual_sigma_fitted=None if res_f is None else round(res_f, 3),
            used_for_exponent_fit=calibrating,
        ))

    v_c = _verdict([p.residual_sigma_constant for p in points])
    v_s = _verdict([p.residual_sigma_scaled for p in points])
    if v_c == v_s:
        verdict = v_c
    elif "undetermined" in (v_c, v_s):
        verdict = "undetermined"
    else:
        verdict = "depends_on_surface_scaling"
    v_f = None
    if surface_salinity_exponent is not None:
        v_f = _verdict([p.residual_sigma_fitted for p in points])
        verdict = v_f

    worst = max((p for p in points if p.residual_sigma_scaled is not None),
                key=lambda p: min(abs(p.residual_sigma_constant), abs(p.residual_sigma_scaled)),
                default=None)
    if v_f is not None:
        tested = [p for p in points if p.residual_sigma_fitted is not None]
        off = [p for p in tested if abs(p.residual_sigma_fitted) > _RESIDUAL_LIMIT]
        head = (f"With Sigma_s ~ I^{surface_salinity_exponent:.2f} (+/- {surface_salinity_exponent_std:.2f}), "
                f"fitted where the surface is assumed unchanged, ")
        if not tested:
            text = head + "no stage outside the calibration has an uncertainty, so nothing was tested."
        elif not off:
            text = head + (f"the fluid alone reproduces all {len(tested)} tested stage(s) within "
                           f"{_RESIDUAL_LIMIT:g} sigma. No change in the solid is required.")
        else:
            text = head + "the fluid alone cannot reproduce " + ", ".join(
                f"{p.label} (m {'higher' if p.residual_sigma_fitted > 0 else 'lower'} by "
                f"{abs(p.residual_sigma_fitted):.1f} sigma)" for p in off
            ) + ". The surface there differs from what salinity alone would make it."
    elif verdict == "fluid_explains":
        text = (f"The fluid change alone reproduces every stage within {_RESIDUAL_LIMIT:g} "
                f"sigma, whether or not the surface conductance follows salinity. No change "
                f"in the solid is required -- which is not evidence that none occurred.")
    elif verdict == "surface_change_indicated":
        direction = "lower" if worst and worst.observed_chargeability < worst.predicted_scaled_surface else "higher"
        text = (f"With the surface unchanged under either reading, the fluid cannot reproduce "
                f"{worst.label}: observed m is {direction} than predicted by "
                f"{min(abs(worst.residual_sigma_constant), abs(worst.residual_sigma_scaled)):.1f} "
                f"sigma at best. Something about the solid surface changed, or the "
                f"chargeability there is not what it seems.")
    elif verdict == "depends_on_surface_scaling":
        text = (f"The answer depends on how surface conductance scales with salinity: with "
                f"Sigma_s constant the verdict is {v_c}, with Sigma_s ~ sqrt(I) it is {v_s}. "
                f"These data cannot choose; a stage at the same salinity before and after, "
                f"or a measured Sigma_s(I), would.")
    else:
        text = "No stage other than the reference has an uncertainty, so nothing was tested."

    return FluidOnlyPrediction(
        reference_label=labels[k],
        surface_conductance_at_reference_s=s_ref,
        points=points,
        verdict_constant_surface=v_c,
        verdict_scaled_surface=v_s,
        surface_salinity_exponent=surface_salinity_exponent,
        surface_salinity_exponent_std=surface_salinity_exponent_std if surface_salinity_exponent is not None else None,
        verdict_fitted_exponent=v_f,
        verdict=verdict,
        interpretation=text,
        limitations=([] if fluid_conductivity_std_sm is not None else [
            "No fluid error was supplied, so every fluid conductivity is taken as exact. A stage "
            "whose fluid is off by its normal measurement error can then read as a surface "
            "change; pass fluid_conductivity_std_sm."]) + [
            "The reference stage is reproduced by construction, so it tests nothing; "
            "its own uncertainty is carried into every other prediction.",
            "Only chargeability is tested. Relaxation time does not move with the fluid "
            "in this model, so a tau change is not explained by any fluid change.",
            "Fluid conductivity and ionic strength are the timeline's, usually a "
            "NaCl-equivalent from effluent conductivity; a Ca/phosphate water has a "
            "higher ionic strength at the same conductance.",
        ],
    )


def fit_surface_salinity_exponent(
    labels: Annotated[List[str], "Stage labels."],
    fluid_conductivity_sm: Annotated[List[float], "Pore-fluid conductivity per stage (S/m)."],
    ionic_strength_mol_l: Annotated[List[float], "Ionic strength per stage (mol/L)."],
    observed_chargeability: Annotated[List[float], "Seigel chargeability per stage."],
    observed_chargeability_std: Annotated[List[Optional[float]], "1-sigma per stage."],
    calibration_labels: Annotated[
        List[str],
        "Stages over which the surface is assumed unchanged while the salinity differs -- "
        "typically the last stage before an injection and the first after it. At least two, "
        "at different ionic strengths.",
    ],
    mean_pore_radius_m: Annotated[float, "Pore radius (m); the fit depends on it only weakly."],
    pore_radius_std_fraction: float = 0.3,
    porosity: float = 0.35,
) -> SurfaceSalinityExponent:
    """Fit how surface conductance scales with salinity, Sigma_s ~ I^b.

    fluid_only_chargeability otherwise brackets the answer with two fixed
    readings, b = 0 (salinity-independent) and b = 0.5 (Revil's sqrt(I)), and
    when the data fall between them it can only say the verdict depends on the
    scaling. An injection is a natural calibration: the salinity changes by an
    order of magnitude within days, before a precipitate has had time to form.
    Fitting b there turns "depends on the scaling" into a tested prediction for
    every later stage -- conditional on the surface really being unchanged across
    the calibration stages, which this cannot check.
    """
    import numpy as np
    from scipy.optimize import least_squares

    n = len(labels)
    for name, seq in (("fluid_conductivity_sm", fluid_conductivity_sm),
                      ("ionic_strength_mol_l", ionic_strength_mol_l),
                      ("observed_chargeability", observed_chargeability),
                      ("observed_chargeability_std", observed_chargeability_std)):
        if len(seq) != n:
            raise ValueError(f"{name} has {len(seq)} entries for {n} stages.")
    idx = []
    for label in calibration_labels:
        if label not in labels:
            raise ValueError(f"Calibration label {label!r} is not a stage.")
        idx.append(labels.index(label))
    if len(idx) < 2:
        raise ValueError("Need at least two calibration stages to fit an exponent.")
    for i in idx:
        if not observed_chargeability_std[i]:
            raise ValueError(f"Calibration stage {labels[i]} has no chargeability uncertainty.")
    ionic = [ionic_strength_mol_l[i] for i in idx]
    if max(ionic) / min(ionic) < 2.0:
        raise ValueError(
            "The calibration stages differ in ionic strength by less than 2x, so they "
            "cannot constrain how the surface conductance scales with it."
        )

    r, spread = mean_pore_radius_m, pore_radius_std_fraction
    i0 = idx[0]
    s0 = _sigma_s_matching(observed_chargeability[i0], r, spread, fluid_conductivity_sm[i0],
                           ionic_strength_mol_l[i0], porosity)

    def residuals(x):
        log_s, b = x
        out = []
        for i in idx:
            sigma_s = math.exp(log_s) * (ionic_strength_mol_l[i] / ionic_strength_mol_l[i0]) ** b
            m = _m(r, spread, fluid_conductivity_sm[i], ionic_strength_mol_l[i], sigma_s, porosity)
            out.append((m - observed_chargeability[i]) / observed_chargeability_std[i])
        return np.asarray(out)

    fit = least_squares(residuals, x0=[math.log(s0), 0.5], diff_step=1e-5,
                        bounds=([math.log(_SIGMA_S_BOUNDS[0]), -1.0], [math.log(_SIGMA_S_BOUNDS[1]), 2.0]))
    chi2 = float(fit.fun @ fit.fun)
    b = float(fit.x[1])
    b_std = None
    try:
        cov = np.linalg.inv(fit.jac.T @ fit.jac)
        dof = len(idx) - 2
        scale = max(1.0, chi2 / dof) if dof > 0 else 1.0
        b_std = float(math.sqrt(cov[1, 1] * scale))
    except np.linalg.LinAlgError:
        pass

    z0 = (b - 0.0) / b_std if b_std else None
    z5 = (b - 0.5) / b_std if b_std else None
    at_bound = b <= -0.99 or b >= 1.99
    if at_bound:
        text = (f"The exponent ran to its bound (b = {b:.2f}): the calibration stages cannot be "
                f"reconciled by salinity alone. The surface probably did change across them.")
    elif b_std is None:
        text = f"b = {b:.2f}, but its uncertainty could not be estimated."
    else:
        text = (f"Sigma_s ~ I^{b:.2f} +/- {b_std:.2f} over {', '.join(calibration_labels)}. "
                f"That is {z0:+.1f} sigma from a salinity-independent surface (b = 0) and "
                f"{z5:+.1f} sigma from sqrt(I) (b = 0.5).")
        if abs(z0) > 2 and abs(z5) > 2:
            text += " Both fixed readings are rejected; pass b to modeling_fluid_only_chargeability."
        elif abs(z5) <= 2 and abs(z0) > 2:
            text += " Consistent with sqrt(I)."
        elif abs(z0) <= 2 and abs(z5) > 2:
            text += " Consistent with a salinity-independent surface."
        else:
            text += " Too uncertain to choose between the fixed readings."

    # Double-layer theory bounds b: 0 (Sigma_s independent of salinity) to 0.5 (Sigma_s ~
    # sqrt(I)). A b clearly outside that range is not a property of the surface; on the
    # synthetic column it was the signature of chargeabilities biased by an unresolved
    # second relaxation (b = 0.65-0.92 against a true 0.35).
    lo_b, hi_b = _PLAUSIBLE_B
    plausible = at_bound is False and (b_std is None or (b + 2 * b_std >= lo_b and b - 2 * b_std <= hi_b))
    if not plausible and not at_bound:
        text += (f" But b lies outside the {lo_b:g}-{hi_b:g} that double-layer theory allows by more "
                 f"than 2 sigma. Treat it as a sign that the chargeabilities carry a salinity-dependent "
                 f"bias (an unresolved second relaxation, or a fluid that is not what was assumed) "
                 f"rather than as the surface's scaling, and do not base a verdict on it.")

    return SurfaceSalinityExponent(
        physically_plausible=plausible,
        exponent=b, exponent_std=b_std, surface_conductance_at_first_stage_s=math.exp(float(fit.x[0])),
        calibration_labels=list(calibration_labels), chi_square=round(chi2, 6), n_residuals=len(idx),
        sigma_from_constant=None if z0 is None else round(z0, 2),
        sigma_from_sqrt=None if z5 is None else round(z5, 2),
        interpretation=text,
        limitations=[
            "Assumes the surface itself did not change across the calibration stages. If a "
            "precipitate formed between them, b absorbs it and later predictions inherit the error.",
            "With two calibration stages the fit is exactly determined: b's error comes from the "
            "two chargeability errors alone, and nothing checks the power-law form.",
            "Ionic strength is usually the NaCl equivalent of a measured conductance.",
        ],
    )


_POOL_MAX_STD = 0.2
_PLAUSIBLE_B = (0.0, 0.5)
_POOL_CONSISTENT_CHI2_PER_DOF = 2.0


def pool_surface_salinity_exponent(
    labels: Annotated[List[str], "One label per fit, e.g. the electrode pair."],
    exponents: Annotated[List[float], "b from each modeling_fit_surface_salinity_exponent call."],
    exponent_std: Annotated[List[Optional[float]], "Each fit's 1-sigma (exponent_std); None if it had none."],
    max_exponent_std: Annotated[
        float,
        "Fits less certain than this are left out, and named. 0.2 keeps fits that can tell "
        "b = 0 from b = 0.5 at better than about 1.25 sigma.",
    ] = _POOL_MAX_STD,
) -> PooledSurfaceSalinityExponent:
    """Combine exponent fits that share a sediment into one b.

    Pairs in one column, or columns packed with one sediment, share its Sigma_s(I).
    A pair whose own baseline is too uncertain to fit b can still be tested with
    the b its neighbours determine -- which is what this is for. The pooled value
    is the inverse-variance weighted mean; when the fits disagree beyond their
    errors (chi2/dof > 1) its error is inflated by sqrt(chi2/dof), never shrunk.
    """
    n = len(labels)
    if len(exponents) != n or len(exponent_std) != n:
        raise ValueError(f"labels, exponents and exponent_std must match; got {n}, "
                         f"{len(exponents)}, {len(exponent_std)}.")
    if max_exponent_std <= 0:
        raise ValueError("max_exponent_std must be positive.")
    used, excluded = [], []
    for lbl, b, s in zip(labels, exponents, exponent_std):
        if s is None or not math.isfinite(s) or s <= 0 or s > max_exponent_std:
            excluded.append(str(lbl))
        else:
            used.append((str(lbl), float(b), float(s)))
    if not used:
        raise ValueError(
            f"No fit has an exponent error at or below {max_exponent_std:g} (excluded: "
            f"{', '.join(excluded)}); there is nothing to pool.")
    w = [1.0 / s ** 2 for _, _, s in used]
    mean = sum(wi * b for wi, (_, b, _) in zip(w, used)) / sum(w)
    std = 1.0 / math.sqrt(sum(w))
    chi2 = sum(((b - mean) / s) ** 2 for _, b, s in used)
    dof = len(used) - 1
    if dof > 0 and chi2 / dof > 1.0:
        std *= math.sqrt(chi2 / dof)
    consistent = dof == 0 or chi2 / dof <= _POOL_CONSISTENT_CHI2_PER_DOF
    residuals = {lbl: round((b - mean) / s, 3) for lbl, b, s in used}

    reading = (f"Pooled over {len(used)} fit(s) ({', '.join(l for l, _, _ in used)}): b = {mean:.3f} "
               f"+/- {std:.3f}.")
    if excluded:
        reading += f" Left out as too uncertain: {', '.join(excluded)}."
    if not consistent:
        reading += (f" The fits disagree (chi2/dof = {chi2 / dof:.1f}), so one b may not describe "
                    f"them all; the error has been inflated, but report the spread too.")
    limitations = ["Pooling assumes the fits share one sediment and one Sigma_s(I). It cannot check "
                   "that, and a column packed with different material is a different b."]
    if len(used) == 1:
        limitations.append("Only one fit qualified, so this is that fit, not a pooled value.")
    return PooledSurfaceSalinityExponent(
        exponent=mean, exponent_std=std, used_labels=[l for l, _, _ in used], excluded_labels=excluded,
        chi_square=round(chi2, 4), degrees_of_freedom=dof, consistent=consistent,
        residual_sigma=residuals, interpretation=reading, limitations=limitations)
