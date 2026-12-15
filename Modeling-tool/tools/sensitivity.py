"""Propagate what was not measured into the fluid-versus-surface verdicts.

Three things sit between the SIP stages and the fluid state attached to them,
and none is a measurement: the day-to-pore-volume mapping (inferred from curve
shapes, +/-22% on the apatite column), which effluent sample a stage is matched
to (nearest sample in a record that jumps 3x between neighbours), and the
digitized effluent values themselves. Each verdict is re-derived across a
bootstrap of the mapping, both matching rules and, optionally, perturbed
effluent values; the answer is how often each verdict survives.

This is sampling, not Bayesian calibration: no prior over the forward model,
no posterior. It asks only whether the stated verdict depends on choices the
data does not make.
"""
from __future__ import annotations

from collections import Counter
from typing import Annotated, Dict, List, Optional

import numpy as np

from src.schema import TimelineSensitivity, VerdictStability
from tools.fluid_correction import fluid_only_chargeability
from tools.inverse import build_observation_timeline, confounder_budget, reconcile_time_axis

_MAX_SAMPLES = 200
_ROBUST_FRACTION = 0.9


def _fractions(values: List[str]) -> Dict[str, float]:
    if not values:
        return {}
    counts = Counter(values)
    return {k: round(v / len(values), 3) for k, v in sorted(counts.items())}


def _pct(values: List[float]) -> List[float]:
    if not values:
        return []
    return [round(float(v), 4) for v in np.percentile(values, [5, 50, 95])]


def timeline_sensitivity(
    stage_labels: Annotated[List[str], "One electrode pair's stage labels, in time order."],
    stage_time_days: Annotated[List[float], "That pair's stage times (days)."],
    observed_chargeability: Annotated[List[Optional[float]], "That pair's Seigel chargeability."],
    observed_chargeability_std: Annotated[List[Optional[float]], "Its 1-sigma per stage."],
    effluent_pore_volumes: Annotated[List[float], "Effluent record x (pore volumes)."],
    effluent_conductivity_us_cm: Annotated[List[float], "Effluent conductivity (uS/cm)."],
    reconcile_stage_time_days: Annotated[
        List[float],
        "The stage times passed to modeling_reconcile_time_axis -- every pair's, pooled.",
    ],
    reconcile_stage_bulk_conductivity_us_cm: Annotated[
        List[float], "The bulk sigma' passed to modeling_reconcile_time_axis, same order."
    ],
    effluent_relative_error: Annotated[
        float,
        "Relative 1-sigma error of each digitized effluent value; 0 to leave them exact. "
        "0.05 suits colour-centroid points, more for hand-placed ones.",
    ] = 0.0,
    mean_pore_radius_m: Annotated[
        Optional[float],
        "Give a radius to also test fluid_only_chargeability; it matters only weakly.",
    ] = None,
    n_samples: Annotated[
        int, "Bootstrap samples; at most 200. About 1.2 s each, so 40 takes ~50 s."
    ] = 40,
    seed: Annotated[int, "Random seed, so a run can be repeated exactly."] = 0,
) -> TimelineSensitivity:
    """Re-derive the fluid-versus-surface verdict across what was not measured.

    Each sample resamples the stages used to reconcile the time axis (a
    bootstrap), optionally perturbs the effluent values, rebuilds this pair's
    timeline under both effluent-matching rules, and reruns the confounder
    budget (and, given a radius, the fluid-only prediction). The result is the
    fraction of samples giving each verdict. A verdict that holds in 90% under
    both rules is robust to these choices; anything less is a statement about
    the mapping as much as about the column.
    """
    if not 2 <= n_samples <= _MAX_SAMPLES:
        raise ValueError(f"n_samples must be between 2 and {_MAX_SAMPLES}.")
    if len(reconcile_stage_time_days) != len(reconcile_stage_bulk_conductivity_us_cm):
        raise ValueError("The two reconcile arrays must be the same length.")
    if effluent_relative_error < 0:
        raise ValueError("effluent_relative_error cannot be negative.")
    n = len(stage_labels)
    for name, seq in (("stage_time_days", stage_time_days),
                      ("observed_chargeability", observed_chargeability),
                      ("observed_chargeability_std", observed_chargeability_std)):
        if len(seq) != n:
            raise ValueError(f"{name} has {len(seq)} entries for {n} stages.")

    rng = np.random.default_rng(seed)
    days = np.asarray(reconcile_stage_time_days, dtype=float)
    bulk = np.asarray(reconcile_stage_bulk_conductivity_us_cm, dtype=float)
    eff_ec = np.asarray(effluent_conductivity_us_cm, dtype=float)

    rates: List[float] = []
    factors: List[float] = []
    results = {m: {"budget": [], "fluid": [], "fold": [], "usable": 0}
               for m in ("nearest", "interpolate")}

    for _ in range(n_samples):
        pick = rng.integers(0, days.size, days.size)
        try:
            mapping = reconcile_time_axis(
                stage_time_days=days[pick].tolist(),
                stage_bulk_conductivity_us_cm=bulk[pick].tolist(),
                effluent_pore_volumes=effluent_pore_volumes,
                effluent_conductivity_us_cm=eff_ec.tolist(),
            )
        except ValueError:
            continue  # a resample with too few distinct stages to reconcile
        rates.append(mapping.pore_volumes_per_day)
        factors.append(mapping.formation_factor)
        ec = eff_ec
        if effluent_relative_error > 0:
            ec = eff_ec * np.exp(rng.normal(0.0, effluent_relative_error, eff_ec.size))

        for matching, bucket in results.items():
            timeline = build_observation_timeline(
                column="sensitivity", stage_labels=stage_labels, stage_time_days=stage_time_days,
                observed_tau_s=[None] * n, observed_tau_s_std=[None] * n,
                tau_identifiable=[False] * n, sigma_real_us_cm=[None] * n,
                observed_chargeability=observed_chargeability,
                observed_chargeability_std=observed_chargeability_std,
                effluent_pore_volumes=effluent_pore_volumes,
                effluent_conductivity_us_cm=ec.tolist(),
                pore_volumes_per_day=mapping.pore_volumes_per_day,
                pore_volumes_at_day_zero=mapping.pore_volumes_at_day_zero,
                effluent_matching=matching,
            )
            usable = [p for p in timeline.points
                      if p.fluid_conductivity_s_m and p.observed_chargeability]
            if len(usable) < 2:
                continue
            bucket["usable"] += 1
            budget = confounder_budget(
                labels=[p.label for p in usable],
                fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in usable],
                observed_chargeability=[p.observed_chargeability for p in usable],
                observed_chargeability_std=[p.observed_chargeability_std for p in usable],
            )
            bucket["budget"].append(budget.verdict)
            # An "undetermined" budget has no fold-change; its verdict is still counted.
            if budget.surface_term_fold_change is not None:
                bucket["fold"].append(budget.surface_term_fold_change)
            if mean_pore_radius_m:
                fluid = fluid_only_chargeability(
                    labels=[p.label for p in usable],
                    fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in usable],
                    ionic_strength_mol_l=[p.ionic_strength_mol_l for p in usable],
                    observed_chargeability=[p.observed_chargeability for p in usable],
                    observed_chargeability_std=[p.observed_chargeability_std for p in usable],
                    mean_pore_radius_m=mean_pore_radius_m,
                )
                bucket["fluid"].append(fluid.verdict)

    stability = [
        VerdictStability(
            matching=m, n_samples_usable=b["usable"],
            budget_verdicts=_fractions(b["budget"]),
            fluid_only_verdicts=_fractions(b["fluid"]),
            surface_term_fold_change_p5_p50_p95=_pct(b["fold"]),
        )
        for m, b in results.items()
    ]

    def top(fractions: Dict[str, float]):
        return max(fractions.items(), key=lambda kv: kv[1]) if fractions else (None, 0.0)

    leaders = [top(s.budget_verdicts) for s in stability]
    robust = (all(frac >= _ROBUST_FRACTION for _, frac in leaders)
              and len({v for v, _ in leaders}) == 1)
    if mean_pore_radius_m:
        f_leaders = [top(s.fluid_only_verdicts) for s in stability]
        robust = robust and all(frac >= _ROBUST_FRACTION for _, frac in f_leaders) \
            and len({v for v, _ in f_leaders}) == 1

    if not rates or not any(s.n_samples_usable for s in stability):
        text = ("No sample attached a fluid state to two or more stages, so no verdict "
                "could be formed under any mapping.")
    elif robust:
        text = (f"The verdict ({leaders[0][0]}) holds in at least {_ROBUST_FRACTION:.0%} of "
                f"samples under both matching rules: it does not depend on the inferred "
                f"time axis, the matching choice or the effluent error tested.")
    else:
        parts = [f"{s.matching}: {s.budget_verdicts}" for s in stability]
        text = ("The verdict is not robust: it changes with the inferred time axis or the "
                "effluent-matching rule (" + "; ".join(parts) + "). Report it as dependent "
                "on the mapping; a recorded flow rate would remove most of this.")

    return TimelineSensitivity(
        n_samples=n_samples,
        pore_volumes_per_day_p5_p50_p95=_pct(rates),
        formation_factor_p5_p50_p95=_pct(factors),
        effluent_relative_error=effluent_relative_error,
        by_matching=stability,
        robust=robust,
        interpretation=text,
        limitations=[
            "The bootstrap resamples the stages used for the time-axis fit; it does not "
            "explore mappings that no resample of these stages would produce.",
            "Stage chargeabilities are held at their fitted values; their own error enters "
            "only through each verdict's uncertainty, not by resampling.",
            f"Seed {seed}: rerunning with the same inputs and seed reproduces this exactly.",
        ],
    )
