"""Compare a forward-model SIP prediction against a fitted measurement.

This is the join the system was missing. `couple_phreeqc_to_sip` predicts a
relaxation time and a chargeability; the characterization service fits the same
two quantities to a measured spectrum and reports a 1-sigma standard error for
each (`tau_s_std`, `chargeability_std`, from the Jacobian, returned as None when
the fit cannot support an interval). Nothing brought the two together, so
"does the model agree with the data" was answered either by a fixed threshold
that ignored the measurement's precision, or in prose by the agent.

What this adds is a residual expressed in units of that standard error, which
is the only form in which the question has an answer: a 0.004 difference in
chargeability is decisive when sigma is 0.0005 and invisible when sigma is 0.01.

It also covers chargeability, which had no comparison path at all even though
it is the parameter that carries the chemistry -- tau is set by pore geometry
and ion diffusivity and does not move with pore-fluid conductivity, while
chargeability moves by a factor of three across the electrolytes used here.

Deterministic; no LLM calls, and no fitting -- it consumes results the fitting
tools have already produced.
"""
from __future__ import annotations

import math
from typing import List, Optional

from src.schema import SipParameterMisfit, SipPredictionMisfit

# Two standard errors: the conventional line between "inside the measurement's
# own scatter" and "a difference the measurement can actually see".
_DEFAULT_TOLERANCE_SIGMA = 2.0


def _one(
    parameter: str,
    predicted: Optional[float],
    observed: Optional[float],
    observed_std: Optional[float],
    reproducibility: Optional[float],
    tolerance_sigma: float,
) -> Optional[SipParameterMisfit]:
    if predicted is None or observed is None:
        return None

    predicted = float(predicted)
    observed = float(observed)
    for name, value in (("predicted", predicted), ("observed", observed)):
        if not math.isfinite(value):
            raise ValueError(f"{parameter}: {name} must be finite, got {value!r}.")

    residual = predicted - observed

    # Prefer the between-run scatter. A model that predicts one value for a
    # whole series must be judged against how much that value moves between
    # runs, and the between-run figure already contains each run's own fitting
    # error, so combining the two in quadrature would count it twice.
    sigma: Optional[float] = None
    source = "none"
    for candidate, label in ((reproducibility, "between_run"), (observed_std, "within_fit")):
        if candidate is None:
            continue
        value = float(candidate)
        if not math.isfinite(value) or value <= 0:
            raise ValueError(
                f"{parameter}: the {label} uncertainty must be a positive, finite "
                f"number; got {candidate!r}. The fitting tools return None -- not zero "
                f"and not a negative number -- when an interval is not supportable, so "
                f"pass None."
            )
        sigma, source = value, label
        break

    in_sigma = residual / sigma if sigma else None
    agrees = abs(in_sigma) <= tolerance_sigma if in_sigma is not None else None

    return SipParameterMisfit(
        parameter=parameter,
        predicted=predicted,
        observed=observed,
        observed_std=sigma,
        uncertainty_source=source,
        residual=residual,
        residual_in_sigma=round(in_sigma, 4) if in_sigma is not None else None,
        agrees_within_uncertainty=agrees,
    )


def compare_sip_prediction_to_observation(
    predicted_tau_s: Optional[float] = None,
    observed_tau_s: Optional[float] = None,
    observed_tau_s_std: Optional[float] = None,
    observed_tau_s_reproducibility: Optional[float] = None,
    predicted_chargeability: Optional[float] = None,
    observed_chargeability: Optional[float] = None,
    observed_chargeability_std: Optional[float] = None,
    observed_chargeability_reproducibility: Optional[float] = None,
    tolerance_sigma: float = _DEFAULT_TOLERANCE_SIGMA,
) -> SipPredictionMisfit:
    """Residuals between a predicted SIP response and a fitted one, in units of sigma.

    Parameters
    ----------
    predicted_tau_s, predicted_chargeability : from the forward model, e.g.
        couple_phreeqc_to_sip's predicted_tau_s / predicted_chargeability, or
        estimate_sip_parameters' tau_peak_s / chargeability_mean. Use tau_peak_s,
        not tau_mean_s: tau_mean_s averages over the pore population and runs 31%
        long at spread 0.3, and far more for wider populations, against the
        Cole-Cole tau that a fit to the measured spectrum reports.
    observed_tau_s, observed_chargeability : fitted to the measured spectrum,
        e.g. a Pelton element's tau_s / chargeability.
    observed_tau_s_std, observed_chargeability_std : the 1-sigma standard errors
        reported alongside those fits (tau_s_std / chargeability_std). Pass None
        when the fitting tool reported none -- it returns None whenever the
        Jacobian is rank-deficient or there are no degrees of freedom left, and
        a missing interval must not be read as a small one.
    observed_tau_s_reproducibility, observed_chargeability_reproducibility :
        between-run scatter from characterization__series_reproducibility.
        Supply these whenever the prediction describes the series rather than
        one spectrum, which is the usual case -- they are preferred over the
        standard errors above. On real columns here the within-fit error is 3
        to 24 times smaller than the run-to-run scatter, so using it turns
        ordinary variation into apparent disagreement.
    tolerance_sigma : how many standard errors count as agreement (default 2).

    Raises
    ------
    ValueError
        If no parameter could be compared, if a standard error is non-positive,
        or if tolerance_sigma is non-positive. A comparison with nothing in it
        is a caller error, not an empty result.
    """
    if not math.isfinite(tolerance_sigma) or tolerance_sigma <= 0:
        raise ValueError(f"tolerance_sigma must be positive and finite, got {tolerance_sigma!r}.")

    entries: List[SipParameterMisfit] = []
    for parameter, pred, obs, std, repro in (
        ("tau_s", predicted_tau_s, observed_tau_s, observed_tau_s_std,
         observed_tau_s_reproducibility),
        ("chargeability", predicted_chargeability, observed_chargeability,
         observed_chargeability_std, observed_chargeability_reproducibility),
    ):
        entry = _one(parameter, pred, obs, std, repro, tolerance_sigma)
        if entry is not None:
            entries.append(entry)

    if not entries:
        raise ValueError(
            "Nothing to compare: supply at least one predicted/observed pair "
            "(tau_s or chargeability). Both halves of a pair are required."
        )

    with_sigma = [e for e in entries if e.residual_in_sigma is not None]
    within_only = [e for e in with_sigma if e.uncertainty_source == "within_fit"]
    chi_square = (
        round(sum(e.residual_in_sigma ** 2 for e in with_sigma), 6) if with_sigma else None
    )

    if not with_sigma:
        verdict = "undetermined"
    elif all(e.agrees_within_uncertainty for e in with_sigma):
        verdict = "consistent"
    else:
        verdict = "inconsistent"

    named = ", ".join(
        f"{e.parameter}: predicted {e.predicted:.6g} vs observed {e.observed:.6g}"
        + (f" ({e.residual_in_sigma:+.2f}σ)" if e.residual_in_sigma is not None else " (no σ)")
        for e in entries
    )
    if verdict == "undetermined":
        interpretation = (
            f"{named}. No standard error was supplied for any comparison, so whether these "
            f"differences are real cannot be decided. This is not agreement."
        )
    elif verdict == "consistent":
        interpretation = (
            f"{named}. Every compared parameter sits within {tolerance_sigma:g}σ of the "
            f"measurement, so the data cannot distinguish this prediction from what was "
            f"measured. That is weaker than confirmation: a prediction can agree because "
            f"the measurement is imprecise."
        )
    else:
        off = [e for e in with_sigma if not e.agrees_within_uncertainty]
        interpretation = (
            f"{named}. "
            + ", ".join(f"{e.parameter} is {abs(e.residual_in_sigma):.1f}σ away" for e in off)
            + f", beyond the {tolerance_sigma:g}σ tolerance, so the measurement can tell "
            f"this prediction apart from what was observed."
        )

    limitations = []
    if within_only:
        limitations.append(
            "Measured against a single fit's standard error for "
            + ", ".join(e.parameter for e in within_only)
            + ", which describes how well a curve matched one spectrum rather than how "
            "repeatable the measurement is. On the columns in this project the "
            "run-to-run scatter is 3 to 24 times larger, so these residuals are "
            "probably overstated by about that factor and a verdict of 'inconsistent' "
            "may be ordinary variation. Pass the between-run figures from "
            "characterization__series_reproducibility instead."
        )
    limitations += [
        "A residual in sigma uses only the stated observation uncertainty. It does not include "
        "error in the forward model's calibration (D_eff and the surface-conductance "
        "scaling), in the pore geometry, or in the fluid chemistry supplied to it, so the "
        "true uncertainty on the prediction is wider than this comparison represents.",
        "Agreement on tau and chargeability does not identify a mineral. Several "
        "mechanisms produce the same pair of numbers, and solid-phase confirmation is "
        "required before naming a phase.",
    ]
    if len(entries) == 1:
        limitations.append(
            f"Only {entries[0].parameter} was compared. tau and chargeability respond to "
            "different things -- tau to pore geometry and ion diffusivity, chargeability "
            "to surface conduction and the pore fluid -- so one of them agreeing says "
            "little about the other."
        )
    if len(with_sigma) < len(entries):
        missing = [e.parameter for e in entries if e.residual_in_sigma is None]
        limitations.append(
            f"No standard error was supplied for {', '.join(missing)}, so those residuals "
            "carry no verdict and are excluded from chi_square."
        )

    return SipPredictionMisfit(
        parameters=entries,
        tolerance_sigma=tolerance_sigma,
        n_compared=len(entries),
        n_with_uncertainty=len(with_sigma),
        chi_square=chi_square,
        n_from_within_fit_only=len(within_only),
        verdict=verdict,
        interpretation=interpretation,
        limitations=limitations,
    )
