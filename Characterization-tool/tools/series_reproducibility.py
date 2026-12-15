"""Measure how much a fitted SIP parameter actually moves between runs.

The fitting tools return a standard error from the Jacobian. It describes how
well a Cole-Cole curve matched one spectrum, and it is the right number for
"is this fit well determined". It is the wrong number for "does the model agree
with this column", because a model that predicts one value for the series has to
be judged against how much the series itself moves.

On the columns in this project the difference is large: the between-run scatter
in chargeability is 7x the stated error for one series and 22x for another. A
residual divided by the smaller number is overstated by that factor, which is
how ordinary run-to-run variation came to look like a 91-sigma disagreement.

Runs whose fit did not converge are excluded before anything is averaged, on the
same grounds used elsewhere: a tau with a standard error larger than half its
value is not a measurement, and including it would widen the scatter with noise
rather than with reproducibility.
"""
from __future__ import annotations

import statistics
from typing import Annotated, Any, Dict, List, Optional

from src.schema import ParameterReproducibility, SeriesReproducibility

# Same gate the spectrum fitting applies to tau.
_MAX_RELATIVE_TAU_ERROR = 0.5


def series_reproducibility(
    series: Annotated[str, "Series to measure, e.g. 'col11_10mMNaCl'"],
    n_elements: Annotated[int, "Cole-Cole terms per run (1-4)"] = 1,
    geometric_factor_cm: Annotated[
        Optional[float], "Cell constant k in cm. Omit to use each run's recorded value."
    ] = None,
) -> SeriesReproducibility:
    """Fit every run of a series and report how much tau and m move between them.

    Feed `between_run_std` to the modelling tools as the observation uncertainty
    whenever the prediction is a property of the series rather than of a single
    spectrum. `inflation_factor` says how far wrong the within-fit error would
    have been.

    Raises
    ------
    ValueError
        When fewer than two runs survive, since a single value has no scatter and
        reporting zero would read as perfect reproducibility.
    """
    from tools.sip_series import fit_series

    fitted = fit_series(
        series=series, n_elements=n_elements, geometric_factor_cm=geometric_factor_cm
    )
    entries = fitted.get("runs") or []

    kept: List[Dict[str, Any]] = []
    excluded: List[str] = []
    reasons: Dict[str, str] = {}

    for entry in entries:
        run_id = str(entry.get("run_id"))
        result = entry.get("result")
        if not entry.get("ok") or not result:
            excluded.append(run_id)
            reasons[run_id] = "the fit failed"
            continue
        elements = result.get("elements") or []
        if not elements:
            excluded.append(run_id)
            reasons[run_id] = "the fit returned no Cole-Cole elements"
            continue
        element = elements[0]
        tau, tau_std = element.get("tau_s"), element.get("tau_s_std")
        if not tau or tau <= 0:
            excluded.append(run_id)
            reasons[run_id] = "tau is missing or non-positive"
            continue
        if tau_std is None:
            excluded.append(run_id)
            reasons[run_id] = "the fit could not support a standard error on tau"
            continue
        if tau_std / tau > _MAX_RELATIVE_TAU_ERROR:
            excluded.append(run_id)
            reasons[run_id] = (
                f"tau = {tau:.4g} s carries a standard error of {tau_std:.3g} s "
                f"({tau_std / tau * 100:.0f}% of the value), so the fit did not converge"
            )
            continue
        if result.get("is_physical") is False:
            excluded.append(run_id)
            reasons[run_id] = "the fit was flagged unphysical"
            continue
        if result.get("parameters_at_bound"):
            excluded.append(run_id)
            reasons[run_id] = "a fitted parameter rested on its bound"
            continue
        kept.append(element)

    if len(kept) < 2:
        raise ValueError(
            f"Only {len(kept)} run(s) of {series!r} produced a converged fit, so there is "
            f"no run-to-run scatter to measure. Excluded: "
            f"{'; '.join(f'{k}: {v}' for k, v in reasons.items()) or 'none'}"
        )

    parameters: List[ParameterReproducibility] = []
    for name, value_key, std_key in (
        ("tau_s", "tau_s", "tau_s_std"),
        ("chargeability", "chargeability", "chargeability_std"),
        # The Cole-Cole width. Its scatter is what lets the forward fit
        # constrain the pore-size spread (fit_distribution_width).
        ("c", "c", "c_std"),
    ):
        values = [e[value_key] for e in kept if e.get(value_key) is not None]
        if len(values) < 2:
            continue
        stds = [e[std_key] for e in kept if e.get(std_key) is not None]
        between = statistics.stdev(values)        # sample sd: n-1, not population
        within = statistics.median(stds) if stds else None
        parameters.append(ParameterReproducibility(
            parameter=name,
            n_runs_used=len(values),
            median=statistics.median(values),
            between_run_std=between,
            median_within_fit_std=within,
            inflation_factor=round(between / within, 3) if within else None,
            values=[round(v, 10) for v in values],
        ))

    worst = max(
        (p.inflation_factor for p in parameters if p.inflation_factor is not None),
        default=None,
    )
    interpretation = (
        f"{len(kept)} of {len(entries)} runs of {series!r} produced a converged fit. "
        + (
            f"Between-run scatter exceeds the median within-fit standard error by up to "
            f"{worst:.1f}x, so a residual computed from the within-fit error would be "
            f"overstated by about that factor."
            if worst and worst > 1.5
            else "Between-run scatter is comparable to the within-fit standard error."
        )
    )

    limitations = [
        "Between-run scatter mixes measurement repeatability with real change in the "
        "column between runs. For a column that is genuinely evolving it is an upper "
        "bound on repeatability, not a measurement of it.",
        "It is a property of the runs that converged. Runs excluded here were excluded "
        "because their fits failed, which is itself information about the series.",
    ]
    if len(kept) < 4:
        limitations.append(
            f"Only {len(kept)} runs contribute, so the scatter itself is poorly "
            f"determined and should be treated as indicative."
        )

    return SeriesReproducibility(
        series=series,
        n_runs_total=len(entries),
        n_runs_used=len(kept),
        excluded_run_ids=excluded,
        exclusion_reasons=reasons,
        parameters=parameters,
        interpretation=interpretation,
        limitations=limitations,
    )
