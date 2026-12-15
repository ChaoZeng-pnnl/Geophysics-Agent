"""Rank candidate measurements by how much each would shrink the parameter errors.

The forward fit already says which parameters the SIP data cannot separate. This
asks the next question: which measurement would separate them? It linearises the
same residuals the fit uses around a parameter estimate, adds the rows each
candidate measurement would contribute, and compares the resulting Fisher
information. No data is simulated beyond the forward model at that estimate, so
the ranking is only as good as the estimate is near the truth.
"""
from __future__ import annotations

import math
from typing import Annotated, Dict, List, Optional

import numpy as np

from src.schema import CandidateMeasurement, MeasurementDesign
from tools.inverse import build_observation_timeline, fluid_state_from_conductivity
from tools.openpnm_tools import estimate_sip_parameters

_NAMES = ["pore_radius_m", "surface_diffusivity_m2_s", "surface_conductance_s"]
_IDENTIFIABLE = 0.5
_STEP = 1e-4


def _predict(params_log, sigma_w, ionic, spread, porosity):
    r, d, s = np.exp(params_log)
    est = estimate_sip_parameters(
        mean_pore_radius_m=r, std_pore_radius_m=r * spread,
        fluid_conductivity_sm=sigma_w, ionic_strength_mol_l=ionic,
        surface_conductance_s=s, porosity=porosity, surface_diffusivity_m2_s=d,
    )
    return math.log10(est.tau_peak_s), est.chargeability_mean


def _rows(points, x, spread, porosity, scale=1.0):
    """Jacobian rows (in log parameters) for each observation, weighted by 1/sigma."""
    rows = []
    for sigma_w, ionic, tau_sig_log, m_sig in points:
        base = _predict(x, sigma_w, ionic, spread, porosity)
        grads = []
        for j in range(3):
            step = np.array(x, dtype=float)
            step[j] += _STEP
            grads.append(np.subtract(_predict(step, sigma_w, ionic, spread, porosity), base) / _STEP)
        grads = np.array(grads).T          # [tau, m] x params
        if tau_sig_log:
            rows.append(grads[0] / tau_sig_log * scale)
        if m_sig:
            rows.append(grads[1] / m_sig * scale)
    return rows


# Beyond +/-1000% a parameter is not estimated in any useful sense.
_UNDETERMINED_LOG_VARIANCE = math.log(1.0 + 10.0 ** 2)


def _relative_std(fisher: np.ndarray) -> Dict[str, Optional[float]]:
    """1-sigma / value per parameter, None where the data leaves it undetermined."""
    w, v = np.linalg.eigh(fisher)
    floor = max(float(w.max()), 1e-300) * 1e-14
    out: Dict[str, Optional[float]] = {}
    for j, n in enumerate(_NAMES):
        var = float(sum(v[j, k] ** 2 / max(w[k], floor) for k in range(len(w))))
        out[n] = None if var > _UNDETERMINED_LOG_VARIANCE else round(math.sqrt(math.expm1(var)), 4)
    return out


def _logdet(fisher: np.ndarray) -> float:
    w = np.linalg.eigvalsh(fisher)
    return float(np.sum(np.log(np.maximum(w, w.max() * 1e-12))))


def rank_next_measurements(
    stage_labels: Annotated[List[str], "Same arguments as modeling_build_observation_timeline."],
    stage_time_days: List[float],
    observed_tau_s: List[Optional[float]],
    observed_tau_s_std: List[Optional[float]],
    tau_identifiable: List[bool],
    sigma_real_us_cm: List[Optional[float]],
    observed_chargeability: List[Optional[float]],
    observed_chargeability_std: List[Optional[float]],
    pore_radius_m: Annotated[float, "Current estimate, e.g. from modeling_fit_forward_to_stages."],
    surface_diffusivity_m2_s: float,
    surface_conductance_s: float,
    effluent_pore_volumes: Optional[List[float]] = None,
    effluent_conductivity_us_cm: Optional[List[float]] = None,
    pore_volumes_per_day: Optional[float] = None,
    pore_volumes_at_day_zero: float = 0.0,
    formation_factor: Annotated[
        Optional[float],
        "From modeling_reconcile_time_axis. Needed to evaluate measuring the fluid at "
        "stages the effluent record misses (sigma_w ~ F x bulk sigma').",
    ] = None,
    pore_radius_std_fraction: float = 0.3,
    porosity: float = 0.35,
    radius_measurement_relative_error: Annotated[
        float, "Assumed 1-sigma of an independent pore radius (XCT, MICP)."
    ] = 0.2,
    surface_conductance_measurement_relative_error: Annotated[
        float, "Assumed 1-sigma of an independent Sigma_s (from BET / CEC)."
    ] = 0.3,
    extra_replicates: Annotated[int, "Repeat runs per stage to evaluate."] = 3,
) -> MeasurementDesign:
    """Rank candidate measurements by how much they would shrink the parameter errors.

    Evaluated at the supplied parameter estimate, using the same residuals and
    weights the forward fit uses. Candidates: an independent pore radius, an
    independent surface conductance, replicate runs, spectra extended so the
    off-band tau values resolve, and the pore fluid measured at every stage. Each
    is scored by the gain in log det of the Fisher information and by which
    parameters become identifiable (relative error at most 50%).
    """
    n = len(stage_labels)
    timeline = build_observation_timeline(
        column="design", stage_labels=stage_labels, stage_time_days=stage_time_days,
        observed_tau_s=observed_tau_s, observed_tau_s_std=observed_tau_s_std,
        tau_identifiable=tau_identifiable, sigma_real_us_cm=sigma_real_us_cm,
        observed_chargeability=observed_chargeability,
        observed_chargeability_std=observed_chargeability_std,
        effluent_pore_volumes=effluent_pore_volumes,
        effluent_conductivity_us_cm=effluent_conductivity_us_cm,
        pore_volumes_per_day=pore_volumes_per_day,
        pore_volumes_at_day_zero=pore_volumes_at_day_zero,
    )
    x = np.log([pore_radius_m, surface_diffusivity_m2_s, surface_conductance_s])
    spread = pore_radius_std_fraction

    resolved = [p.observed_tau_s_std / p.observed_tau_s for p in timeline.points
                if p.tau_is_identifiable and p.observed_tau_s and p.observed_tau_s_std]
    tau_rel = float(np.median(resolved)) if resolved else 0.2

    def tau_sig(p, force=False):
        if p.tau_is_identifiable and p.observed_tau_s and p.observed_tau_s_std:
            return p.observed_tau_s_std / (p.observed_tau_s * math.log(10.0))
        return tau_rel / math.log(10.0) if force else None

    with_fluid = [p for p in timeline.points if p.fluid_conductivity_s_m]
    base_obs = [(p.fluid_conductivity_s_m, p.ionic_strength_mol_l, tau_sig(p),
                 p.observed_chargeability_std) for p in with_fluid]
    base = _rows(base_obs, x, spread, porosity)
    if not base:
        raise ValueError(
            "No stage has both a fluid state and an observation with an uncertainty, so "
            "there is no current information to improve on."
        )
    f0 = np.array(base).T @ np.array(base)
    now = _relative_std(f0)

    def score(name, description, extra_rows=None, prior=None, fisher=None):
        f = f0.copy() if fisher is None else fisher
        if extra_rows:
            a = np.array(extra_rows)
            f = f + a.T @ a
        if prior:
            j, rel = prior
            f = f.copy()
            f[j, j] += 1.0 / math.log(1.0 + rel ** 2)
        after = _relative_std(f)
        newly = [k for k in _NAMES
                 if (now[k] is None or now[k] > _IDENTIFIABLE)
                 and after[k] is not None and after[k] <= _IDENTIFIABLE]
        return CandidateMeasurement(
            name=name, description=description, relative_std_after=after,
            newly_identifiable=newly, information_gain=round(_logdet(f) - _logdet(f0), 3),
        )

    candidates = [
        score("independent_pore_radius",
              f"A pore radius from XCT or MICP at +/-{radius_measurement_relative_error:.0%}.",
              prior=(0, radius_measurement_relative_error)),
        score("independent_surface_conductance",
              f"Sigma_s from BET surface area or CEC at "
              f"+/-{surface_conductance_measurement_relative_error:.0%}.",
              prior=(2, surface_conductance_measurement_relative_error)),
        score("replicate_runs",
              f"{extra_replicates} more runs at each stage, shrinking every stage's error by "
              f"sqrt({extra_replicates + 1}).",
              fisher=f0 * (extra_replicates + 1)),
    ]
    off_band = [p for p in with_fluid if not p.tau_is_identifiable and p.observed_chargeability_std]
    if off_band:
        rows = _rows([(p.fluid_conductivity_s_m, p.ionic_strength_mol_l, tau_sig(p, True), None)
                      for p in off_band], x, spread, porosity)
        candidates.append(score(
            "extend_frequency_band",
            f"Spectra over a wider band so the {len(off_band)} stage(s) with an off-band or "
            f"unresolved peak give tau (assumed +/-{tau_rel:.0%}, the median of the resolved ones).",
            extra_rows=rows))
    missing = [p for p in timeline.points if not p.fluid_conductivity_s_m
               and p.sigma_real_us_cm and (p.observed_chargeability_std or p.tau_is_identifiable)]
    not_quantified = [
        "A recorded flow rate. It does not add information about pore parameters; it removes "
        "the uncertainty in which fluid belongs to which stage. modeling_timeline_sensitivity "
        "measures that directly.",
    ]
    if missing and formation_factor:
        rows = []
        for p in missing:
            # The same NaCl-equivalent conversion the timeline uses.
            state = fluid_state_from_conductivity(formation_factor * p.sigma_real_us_cm)
            rows += _rows([(state.fluid_conductivity_s_m, state.ionic_strength_mol_l,
                            tau_sig(p), p.observed_chargeability_std)], x, spread, porosity)
        candidates.append(score(
            "measure_fluid_at_every_stage",
            f"Effluent conductivity sampled at the {len(missing)} stage(s) the record misses "
            f"(evaluated with sigma_w ~ F x bulk sigma', F = {formation_factor:.3g}).",
            extra_rows=rows))
    elif missing:
        not_quantified.append(
            f"Measuring the fluid at the {len(missing)} stage(s) the effluent record misses: "
            f"pass formation_factor (from modeling_reconcile_time_axis) to evaluate it."
        )

    candidates.sort(key=lambda c: c.information_gain, reverse=True)
    best = candidates[0]
    text = (
        f"Most informative next measurement: {best.name} (log-det gain {best.information_gain:.2f})"
        + (f", which makes {', '.join(best.newly_identifiable)} identifiable." if best.newly_identifiable
           else ".")
        + " Now: " + ", ".join(f"{k} {'undetermined' if v is None else f'+/-{v:.0%}'}" for k, v in now.items())
        + "."
    )
    return MeasurementDesign(
        parameters_evaluated_at={"pore_radius_m": pore_radius_m,
                                 "surface_diffusivity_m2_s": surface_diffusivity_m2_s,
                                 "surface_conductance_s": surface_conductance_s},
        relative_std_now=now,
        candidates=candidates,
        not_quantified_here=not_quantified,
        interpretation=text,
        limitations=[
            "Linearised at the supplied estimate: if that estimate is far from the truth "
            "(reduced chi2 well above 1), the ranking is approximate.",
            "Assumed measurement errors drive the ranking of the independent measurements; "
            "rerun with your own if the instrument's are known.",
            "The model's own adequacy is not scored: if it cannot reproduce the spectral "
            "width (see fit_distribution_width), no measurement makes its parameters "
            "physical properties.",
        ],
    )
