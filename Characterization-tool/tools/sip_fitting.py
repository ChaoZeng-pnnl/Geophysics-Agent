"""Tools: Cole-Cole model fitting and automatic order selection."""
from __future__ import annotations

import logging
from typing import Annotated, List, Optional

import numpy as np

from src.drt.sip_kk import run_kk_test
from src.drt.sip_models import fit_series_cole_cole, fit_pelton_cole_cole, fit_series_hn
from src.drt.sip_analysis import (
    generate_initial_guess_sets,
    physical_bounds,
    evaluate_model_fit,
    assess_physical_admissibility,
    select_direct_cole_cole_model,
    extract_rq_parameters,
    generate_pelton_guess_sets,
    pelton_physical_bounds,
    assess_pelton_admissibility,
    extract_pelton_parameters,
    generate_hn_guess_sets,
    hn_physical_bounds,
    assess_hn_admissibility,
    extract_hn_parameters,
    assess_series_bound_proximity,
    assess_pelton_bound_proximity,
    assess_hn_bound_proximity,
    pelton_parameter_uncertainties,
    series_parameter_uncertainties,
    hn_parameter_uncertainties,
)
from src.schema import (
    CandidateSummary,
    FrequencyExclusion,
    ColeColeElement,
    ColeColeResult,
    FitMetrics,
    ModelSelectionResult,
    PeltonElement,
    PeltonColeColeResult,
    HavriliakNegamiElement,
    HavriliakNegamiResult,
)
from tools._metadata import save_metadata
from tools.sip_qc import _load_single_spectrum

logger = logging.getLogger(__name__)


def fit_cole_cole_model(
    series: Annotated[str, "Series to analyse, e.g. 'col32_1mMNaCl' (see characterization__list_datasets)"],
    n_elements: Annotated[int, "Number of Cole-Cole (RQ) elements to fit (1–6)"],
    loop_id: Annotated[
        Optional[int],
        "Loop number to fit. Omit to use the mean spectrum.",
    ] = None,
    apply_kk_first: Annotated[
        bool,
        "Trim the spectrum to the KK-valid frequency window before fitting.",
    ] = True,
    geometric_factor_cm: Annotated[
        Optional[float],
        "Cell constant k in cm, the instrument's own convention (ρ = k·R); 2.85 cm "
        "for the PNNL columns. Omit to use the value recorded for the run at upload. "
        "Without either, conductivity cannot be computed and only impedance is reported.",
    ] = None,
    geometric_factor_cm_inv: Annotated[
        Optional[float],
        "The reciprocal form, K = 1/k in cm⁻¹, for callers that hold it that way. "
        "Prefer geometric_factor_cm; passing k here is wrong by a factor of k².",
    ] = None,
    output_dir: Annotated[
        Optional[str],
        "Local development only: a directory to also write the arrays to. Leave unset — the deployed service reaches a sandbox through load_tool_result_into_sandbox, not through files.",
    ] = None,
    run_id: Annotated[
        Optional[str],
        "Which measurement in the series. Omit to use the most recent one; "
        "the result reports the run that was used.",
    ] = None,
) -> ColeColeResult:
    """Fit a fixed-order series Cole-Cole (ZARC / RQ) model to a SIP impedance spectrum.

    Model:  Z(ω) = R_inf + Σ_i  R_i / (1 + (jω τ_i)^c_i)

    Multiple initial guess sets are tried automatically; the best result
    (lowest RSS) is returned.  Use ``auto_select_cole_cole_model`` to let
    BIC choose the optimal element count.

    When output_dir (or SIP_OUTPUT_DIR) is set, a JSON file with the fitted
    and measured impedance arrays is written for plotting.
    """
    if not 1 <= n_elements <= 6:
        raise ValueError("n_elements must be between 1 and 6")

    freq, z, used_loop_id, run, geometry = _load_single_spectrum(
        series, run_id, loop_id, geometric_factor_cm_inv, geometric_factor_cm
    )
    freq_full, z_full = freq.copy(), z.copy()

    freq_exclusion = None
    if apply_kk_first:
        kk = run_kk_test(freq, z)
        freq_exclusion = _kk_exclusion(freq, kk.freq_valid)
        freq, z = kk.freq_valid, kk.z_valid
        if len(freq) < 4 * n_elements:
            raise RuntimeError(
                f"Only {len(freq)} KK-valid points remain; too few to fit {n_elements} "
                "elements. Try fewer elements or set apply_kk_first=False."
            )

    model, metrics, physics = _best_fit(freq, z, n_elements)
    bound_check = assess_series_bound_proximity(
        model, physical_bounds(freq, z, n_elements)
    )

    meta_path = save_metadata(
        data={
            "series": series,
            "run_id": run["run_id"],
            "loop_id_used": used_loop_id,
            "geometric_factor_cm": geometry["geometric_factor_cm"],
            "geometric_factor_source": geometry["source"],
            "kk_applied": apply_kk_first,
            "n_elements": n_elements,
            "freq_hz": freq,
            "z_measured": z,
            "z_fit": metrics["z_fit"],
            "freq_full_hz": freq_full,
            "z_full_measured": z_full,
            "r_inf_ohm": float(model.r_inf),
            "elements": _element_dicts_from_model(model),
            "uncertainties_reported": series_parameter_uncertainties(model) is not None,
            "metrics": {k: v for k, v in metrics.items() if k != "z_fit"},
            "is_physical": physics["is_physical"],
            "physical_issues": physics["issues"],
            "parameters_at_bound": bound_check["any_at_bound"],
            "fit_unconstrained": bound_check["any_shape_at_bound"],
            "frequency_exclusion": freq_exclusion.model_dump() if freq_exclusion else None,
            "bound_flags": bound_check["flags"],
        },
        source_path=f"{series}_{run['run_id']}",
        suffix=f"cole_cole_{n_elements}_loop{used_loop_id}",
        output_dir=output_dir,
    )

    return ColeColeResult(
        loop_id_used=used_loop_id,
        geometric_factor_cm=geometry["geometric_factor_cm"],
        geometric_factor_source=geometry["source"],
        geometric_factor_warnings=geometry["warnings"],
        kk_applied=apply_kk_first,
        n_elements=n_elements,
        r_inf_ohm=float(model.r_inf),
        elements=_elements_from_model(model),
        uncertainties_reported=series_parameter_uncertainties(model) is not None,
        metrics=FitMetrics(**{k: v for k, v in metrics.items() if k != "z_fit"}),
        is_physical=physics["is_physical"],
        physical_issues=physics["issues"],
        parameters_at_bound=bound_check["any_at_bound"],
        series=series,
        run_id=run["run_id"],
        fit_unconstrained=bound_check["any_shape_at_bound"],
        frequency_exclusion=freq_exclusion,
        bound_flags=bound_check["flags"],
        metadata_path=meta_path,
    )


def auto_select_cole_cole_model(
    series: Annotated[str, "Series to analyse, e.g. 'col32_1mMNaCl' (see characterization__list_datasets)"],
    max_elements: Annotated[
        int, "Maximum number of Cole-Cole elements to consider (default 4)"
    ] = 4,
    loop_id: Annotated[
        Optional[int], "Loop number to use. Omit for the mean spectrum."
    ] = None,
    apply_kk_first: Annotated[
        bool,
        "Trim to the KK-valid frequency window before fitting.",
    ] = True,
    geometric_factor_cm: Annotated[
        Optional[float],
        "Cell constant k in cm, the instrument's own convention (ρ = k·R); 2.85 cm "
        "for the PNNL columns. Omit to use the value recorded for the run at upload. "
        "Without either, conductivity cannot be computed and only impedance is reported.",
    ] = None,
    geometric_factor_cm_inv: Annotated[
        Optional[float],
        "The reciprocal form, K = 1/k in cm⁻¹, for callers that hold it that way. "
        "Prefer geometric_factor_cm; passing k here is wrong by a factor of k².",
    ] = None,
    output_dir: Annotated[
        Optional[str],
        "Local development only: a directory to also write the arrays to. Leave unset — the deployed service reaches a sandbox through load_tool_result_into_sandbox, not through files.",
    ] = None,
    run_id: Annotated[
        Optional[str],
        "Which measurement in the series. Omit to use the most recent one; "
        "the result reports the run that was used.",
    ] = None,
) -> ModelSelectionResult:
    """Fit Cole-Cole models with 1…max_elements elements; select the simplest
    model whose BIC is within 2 units of the global minimum.

    Returns the selected model parameters and a summary of all candidate fits.
    Note: this tool is compute-intensive — it tries many initial guesses per order.

    When output_dir (or SIP_OUTPUT_DIR) is set, a JSON file with the selected
    model's fitted and measured impedance arrays is written for plotting.
    """
    if not 1 <= max_elements <= 6:
        raise ValueError("max_elements must be between 1 and 6")

    freq, z, used_loop_id, run, geometry = _load_single_spectrum(
        series, run_id, loop_id, geometric_factor_cm_inv, geometric_factor_cm
    )
    freq_full, z_full = freq.copy(), z.copy()

    freq_exclusion = None
    if apply_kk_first:
        kk = run_kk_test(freq, z)
        freq_exclusion = _kk_exclusion(freq, kk.freq_valid)
        freq, z = kk.freq_valid, kk.z_valid

    # The three single-order tools refuse to fit an order the surviving points
    # cannot support (fit_cole_cole_model uses the same 4 points per element).
    # This one did not: it asked for orders 1..max_elements regardless, and a
    # narrow KK window left the high orders fitting noise with more parameters
    # than data. Those candidates then competed on BIC against the honest ones,
    # and a selection could be returned over a candidate set the data never
    # supported — with nothing in the result saying which orders were viable.
    max_elements_considered = min(max_elements, len(freq) // 4)
    if max_elements_considered < 1:
        raise RuntimeError(
            f"Only {len(freq)} usable points"
            + (" after the KK window" if apply_kk_first else "")
            + "; too few to fit even one Cole-Cole element (4 points per element). "
            + ("Set apply_kk_first=False to fit the full measured spectrum."
               if apply_kk_first else "Check the data quality with characterization__run_kk_check.")
        )
    if max_elements_considered < max_elements:
        logger.warning(
            "%s run %s: %d usable points support at most %d Cole-Cole element(s); "
            "orders %d-%d were not fitted (max_elements=%d was requested).",
            series, run["run_id"], len(freq), max_elements_considered,
            max_elements_considered + 1, max_elements, max_elements,
        )

    selected, candidates = select_direct_cole_cole_model(
        freq, z, max_elements=max_elements_considered, seed=42
    )

    model = selected["model"]
    metrics = selected["metrics"]
    physics = selected["physics"]
    bound_check = assess_series_bound_proximity(
        model, physical_bounds(freq, z, selected["n_elements"])
    )

    candidate_summaries: List[CandidateSummary] = []
    for c in candidates:
        m = c.get("metrics")
        p = c.get("physics", {"is_physical": False, "issues": ["fit failed"]})
        candidate_summaries.append(
            CandidateSummary(
                n_elements=c["n_elements"],
                bic=float(m["bic"]) if m else None,
                rss_per_point=float(m["rss_per_point"]) if m else None,
                is_physical=p["is_physical"],
                physical_issues=p["issues"],
                fit_failed=m is None,
            )
        )

    meta_path = save_metadata(
        data={
            "series": series,
            "run_id": run["run_id"],
            "loop_id_used": used_loop_id,
            "geometric_factor_cm": geometry["geometric_factor_cm"],
            "geometric_factor_source": geometry["source"],
            "kk_applied": apply_kk_first,
            "max_elements_requested": max_elements,
            "max_elements_considered": max_elements_considered,
            "selected_n_elements": selected["n_elements"],
            "freq_hz": freq,
            "z_measured": z,
            "z_fit": metrics["z_fit"],
            "freq_full_hz": freq_full,
            "z_full_measured": z_full,
            "r_inf_ohm": float(model.r_inf),
            "elements": _element_dicts_from_model(model),
            "uncertainties_reported": series_parameter_uncertainties(model) is not None,
            "metrics": {k: v for k, v in metrics.items() if k != "z_fit"},
            "is_physical": physics["is_physical"],
            "physical_issues": physics["issues"],
            "parameters_at_bound": bound_check["any_at_bound"],
            "fit_unconstrained": bound_check["any_shape_at_bound"],
            "frequency_exclusion": freq_exclusion.model_dump() if freq_exclusion else None,
            "bound_flags": bound_check["flags"],
            "candidates": [
                {
                    "n_elements": c["n_elements"],
                    "bic": float(c["metrics"]["bic"]) if c.get("metrics") else None,
                    "rss_per_point": float(c["metrics"]["rss_per_point"]) if c.get("metrics") else None,
                    "is_physical": c.get("physics", {}).get("is_physical", False),
                    "fit_failed": c.get("metrics") is None,
                }
                for c in candidates
            ],
        },
        source_path=f"{series}_{run['run_id']}",
        suffix=f"cole_cole_auto_loop{used_loop_id}",
        output_dir=output_dir,
    )

    return ModelSelectionResult(
        loop_id_used=used_loop_id,
        geometric_factor_cm=geometry["geometric_factor_cm"],
        geometric_factor_source=geometry["source"],
        geometric_factor_warnings=geometry["warnings"],
        kk_applied=apply_kk_first,
        max_elements_requested=max_elements,
        max_elements_considered=max_elements_considered,
        selected_n_elements=selected["n_elements"],
        r_inf_ohm=float(model.r_inf),
        elements=_elements_from_model(model),
        uncertainties_reported=series_parameter_uncertainties(model) is not None,
        metrics=FitMetrics(**{k: v for k, v in metrics.items() if k != "z_fit"}),
        is_physical=physics["is_physical"],
        physical_issues=physics["issues"],
        parameters_at_bound=bound_check["any_at_bound"],
        series=series,
        run_id=run["run_id"],
        fit_unconstrained=bound_check["any_shape_at_bound"],
        frequency_exclusion=freq_exclusion,
        bound_flags=bound_check["flags"],
        all_candidates=candidate_summaries,
        metadata_path=meta_path,
    )


def fit_pelton_cole_cole_model(
    series: Annotated[str, "Series to analyse, e.g. 'col32_1mMNaCl' (see characterization__list_datasets)"],
    n_elements: Annotated[int, "Number of Cole-Cole terms (1–4); 1 is most common in geophysics"] = 1,
    loop_id: Annotated[Optional[int], "Loop number to fit. Omit for the mean spectrum."] = None,
    apply_kk_first: Annotated[bool, "Trim to the KK-valid frequency window before fitting."] = True,
    geometric_factor_cm: Annotated[
        Optional[float],
        "Cell constant k in cm, the instrument's own convention (ρ = k·R); 2.85 cm "
        "for the PNNL columns. Omit to use the value recorded for the run at upload. "
        "Without either, conductivity cannot be computed and only impedance is reported.",
    ] = None,
    geometric_factor_cm_inv: Annotated[
        Optional[float],
        "The reciprocal form, K = 1/k in cm⁻¹, for callers that hold it that way. "
        "Prefer geometric_factor_cm; passing k here is wrong by a factor of k².",
    ] = None,
    output_dir: Annotated[
        Optional[str],
        "Local development only: a directory to also write the arrays to. Leave unset — the deployed service reaches a sandbox through load_tool_result_into_sandbox, not through files.",
    ] = None,
    run_id: Annotated[
        Optional[str],
        "Which measurement in the series. Omit to use the most recent one; "
        "the result reports the run that was used.",
    ] = None,
) -> PeltonColeColeResult:
    """Fit a Pelton Cole-Cole model to SIP impedance data.

    Uses the geophysical resistivity parameterization:
      Z(ω) = Z_dc · [1 − Σᵢ mᵢ · (1 − 1/(1+(jωτᵢ)^cᵢ))]

    where Z_dc is the DC impedance, mᵢ is the chargeability of term i (0–1),
    τᵢ is the relaxation time, and cᵢ is the Cole-Cole exponent.

    If a geometric factor is provided, DC resistivity ρ₀ = Z_dc / K is also
    reported.  Use n_elements=1 (default) for the classic Pelton 4-parameter
    model; n_elements=2 adds a second polarization mechanism.
    """
    if not 1 <= n_elements <= 4:
        raise ValueError("n_elements must be between 1 and 4")

    freq, z, used_loop_id, run, geometry = _load_single_spectrum(
        series, run_id, loop_id, geometric_factor_cm_inv, geometric_factor_cm
    )
    freq_full, z_full = freq.copy(), z.copy()

    freq_exclusion = None
    if apply_kk_first:
        kk = run_kk_test(freq, z)
        freq_exclusion = _kk_exclusion(freq, kk.freq_valid)
        freq, z = kk.freq_valid, kk.z_valid
        if len(freq) < 3 * n_elements + 1:
            raise RuntimeError(
                f"Only {len(freq)} KK-valid points remain; too few to fit {n_elements} "
                "Pelton terms. Try fewer elements or set apply_kk_first=False."
            )

    model, metrics, physics = _best_pelton_fit(freq, z, n_elements)
    bound_check = assess_pelton_bound_proximity(
        model, pelton_physical_bounds(freq, z, n_elements)
    )

    rho_dc = None
    if geometry["geometric_factor_cm"] is not None:
        # The instrument's convention: ρ = k·R with k in cm → Ω·cm, ×0.01 → Ω·m.
        rho_dc = float(model.z_dc * geometry["geometric_factor_cm"] * 0.01)

    # Standard errors come from the Jacobian at the solution; they are None
    # when the fit cannot support them (see parameter_standard_errors), and a
    # None must be reported as "not available" rather than as an interval.
    stds = pelton_parameter_uncertainties(model)
    element_dicts = []
    for i, (m, tau, c) in enumerate(extract_pelton_parameters(model), start=1):
        m_std, tau_std, c_std = stds[i - 1] if stds else (None, None, None)
        element_dicts.append(
            {
                "name": f"CC{i}",
                "chargeability": float(m),
                "tau_s": float(tau),
                "c": float(c),
                "chargeability_std": m_std,
                "tau_s_std": tau_std,
                "c_std": c_std,
            }
        )

    meta_path = save_metadata(
        data={
            "series": series,
            "run_id": run["run_id"],
            "loop_id_used": used_loop_id,
            "geometric_factor_cm": geometry["geometric_factor_cm"],
            "geometric_factor_source": geometry["source"],
            "kk_applied": apply_kk_first,
            "n_elements": n_elements,
            "freq_hz": freq,
            "z_measured": z,
            "z_fit": metrics["z_fit"],
            "freq_full_hz": freq_full,
            "z_full_measured": z_full,
            "z_dc_ohm": float(model.z_dc),
            "rho_dc_ohm_m": rho_dc,
            "total_chargeability": float(model.total_chargeability),
            "elements": element_dicts,
            "uncertainties_reported": stds is not None,
            "metrics": {k: v for k, v in metrics.items() if k != "z_fit"},
            "is_physical": physics["is_physical"],
            "physical_issues": physics["issues"],
            "parameters_at_bound": bound_check["any_at_bound"],
            "fit_unconstrained": bound_check["any_shape_at_bound"],
            "frequency_exclusion": freq_exclusion.model_dump() if freq_exclusion else None,
            "bound_flags": bound_check["flags"],
        },
        source_path=f"{series}_{run['run_id']}",
        suffix=f"pelton_{n_elements}_loop{used_loop_id}",
        output_dir=output_dir,
    )

    return PeltonColeColeResult(
        loop_id_used=used_loop_id,
        geometric_factor_warnings=geometry["warnings"],
        kk_applied=apply_kk_first,
        n_elements=n_elements,
        z_dc_ohm=float(model.z_dc),
        rho_dc_ohm_m=rho_dc,
        geometric_factor_cm=geometry["geometric_factor_cm"],
        geometric_factor_source=geometry["source"],
        total_chargeability=float(model.total_chargeability),
        elements=[PeltonElement(**d) for d in element_dicts],
        uncertainties_reported=stds is not None,
        metrics=FitMetrics(**{k: v for k, v in metrics.items() if k != "z_fit"}),
        is_physical=physics["is_physical"],
        physical_issues=physics["issues"],
        parameters_at_bound=bound_check["any_at_bound"],
        series=series,
        run_id=run["run_id"],
        fit_unconstrained=bound_check["any_shape_at_bound"],
        frequency_exclusion=freq_exclusion,
        bound_flags=bound_check["flags"],
        metadata_path=meta_path,
    )


def fit_havriliak_negami_model(
    series: Annotated[str, "Series to analyse, e.g. 'col32_1mMNaCl' (see characterization__list_datasets)"],
    n_elements: Annotated[int, "Number of HN elements to fit (1–4)"] = 1,
    loop_id: Annotated[Optional[int], "Loop number to fit. Omit for the mean spectrum."] = None,
    apply_kk_first: Annotated[bool, "Trim to the KK-valid frequency window before fitting."] = True,
    geometric_factor_cm: Annotated[
        Optional[float],
        "Cell constant k in cm, the instrument's own convention (ρ = k·R); 2.85 cm "
        "for the PNNL columns. Omit to use the value recorded for the run at upload. "
        "Without either, conductivity cannot be computed and only impedance is reported.",
    ] = None,
    geometric_factor_cm_inv: Annotated[
        Optional[float],
        "The reciprocal form, K = 1/k in cm⁻¹, for callers that hold it that way. "
        "Prefer geometric_factor_cm; passing k here is wrong by a factor of k².",
    ] = None,
    output_dir: Annotated[
        Optional[str],
        "Local development only: a directory to also write the arrays to. Leave unset — the deployed service reaches a sandbox through load_tool_result_into_sandbox, not through files.",
    ] = None,
    run_id: Annotated[
        Optional[str],
        "Which measurement in the series. Omit to use the most recent one; "
        "the result reports the run that was used.",
    ] = None,
) -> HavriliakNegamiResult:
    """Fit a series Havriliak-Negami (HN) model to SIP impedance data.

    Model:  Z(ω) = R_inf + Σᵢ Rᵢ / (1 + (jωτᵢ)^αᵢ)^βᵢ

    The HN model generalizes Cole-Cole (β=1) and Cole-Davidson (α=1).
    Use it when Cole-Cole fits show systematic residuals that suggest
    asymmetric dispersion — common in clay-rich or heterogeneous samples.
    Each HN element has one more free parameter than a Cole-Cole (RQ) element,
    so BIC will penalize over-fitting; verify that α or β deviate meaningfully
    from 1 before preferring HN over Cole-Cole.
    """
    if not 1 <= n_elements <= 4:
        raise ValueError("n_elements must be between 1 and 4")

    freq, z, used_loop_id, run, geometry = _load_single_spectrum(
        series, run_id, loop_id, geometric_factor_cm_inv, geometric_factor_cm
    )
    freq_full, z_full = freq.copy(), z.copy()

    freq_exclusion = None
    if apply_kk_first:
        kk = run_kk_test(freq, z)
        freq_exclusion = _kk_exclusion(freq, kk.freq_valid)
        freq, z = kk.freq_valid, kk.z_valid
        if len(freq) < 4 * n_elements + 1:
            raise RuntimeError(
                f"Only {len(freq)} KK-valid points remain; too few to fit {n_elements} "
                "HN elements. Try fewer elements or set apply_kk_first=False."
            )

    model, metrics, physics = _best_hn_fit(freq, z, n_elements)
    bound_check = assess_hn_bound_proximity(
        model, hn_physical_bounds(freq, z, n_elements)
    )

    hn_stds = hn_parameter_uncertainties(model)
    element_dicts = []
    for i, (r, tau, a, b) in enumerate(extract_hn_parameters(model), start=1):
        r_std, tau_std, alpha_std, beta_std = hn_stds[i - 1] if hn_stds else (None, None, None, None)
        element_dicts.append(
            {
                "name": f"HN{i}",
                "r_ohm": float(r),
                "tau_s": float(tau),
                "alpha": float(a),
                "beta": float(b),
                "r_ohm_std": r_std,
                "tau_s_std": tau_std,
                "alpha_std": alpha_std,
                "beta_std": beta_std,
            }
        )

    meta_path = save_metadata(
        data={
            "series": series,
            "run_id": run["run_id"],
            "loop_id_used": used_loop_id,
            "geometric_factor_cm": geometry["geometric_factor_cm"],
            "geometric_factor_source": geometry["source"],
            "kk_applied": apply_kk_first,
            "n_elements": n_elements,
            "freq_hz": freq,
            "z_measured": z,
            "z_fit": metrics["z_fit"],
            "freq_full_hz": freq_full,
            "z_full_measured": z_full,
            "r_inf_ohm": float(model.r_inf),
            "elements": element_dicts,
            "uncertainties_reported": hn_stds is not None,
            "metrics": {k: v for k, v in metrics.items() if k != "z_fit"},
            "is_physical": physics["is_physical"],
            "physical_issues": physics["issues"],
            "parameters_at_bound": bound_check["any_at_bound"],
            "fit_unconstrained": bound_check["any_shape_at_bound"],
            "frequency_exclusion": freq_exclusion.model_dump() if freq_exclusion else None,
            "bound_flags": bound_check["flags"],
        },
        source_path=f"{series}_{run['run_id']}",
        suffix=f"hn_{n_elements}_loop{used_loop_id}",
        output_dir=output_dir,
    )

    return HavriliakNegamiResult(
        loop_id_used=used_loop_id,
        geometric_factor_cm=geometry["geometric_factor_cm"],
        geometric_factor_source=geometry["source"],
        geometric_factor_warnings=geometry["warnings"],
        kk_applied=apply_kk_first,
        n_elements=n_elements,
        r_inf_ohm=float(model.r_inf),
        elements=[HavriliakNegamiElement(**d) for d in element_dicts],
        uncertainties_reported=hn_stds is not None,
        metrics=FitMetrics(**{k: v for k, v in metrics.items() if k != "z_fit"}),
        is_physical=physics["is_physical"],
        physical_issues=physics["issues"],
        parameters_at_bound=bound_check["any_at_bound"],
        series=series,
        run_id=run["run_id"],
        fit_unconstrained=bound_check["any_shape_at_bound"],
        frequency_exclusion=freq_exclusion,
        bound_flags=bound_check["flags"],
        metadata_path=meta_path,
    )


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _kk_exclusion(freq_before, freq_after) -> Optional[FrequencyExclusion]:
    """Record which frequencies the KK window dropped.

    Called wherever apply_kk_first replaces the spectrum with its KK-valid
    subset. That substitution is a data exclusion and is invisible downstream --
    the fitted parameters look identical whether the fit saw 31 points or 22.
    Returning None when nothing was dropped keeps the field meaningful: a
    populated frequency_exclusion always means points were actually removed.
    """
    before = np.asarray(freq_before, dtype=float)
    after = np.asarray(freq_after, dtype=float)
    kept = set(after.tolist())
    excluded = sorted(f for f in before.tolist() if f not in kept)
    if not excluded:
        return None
    return FrequencyExclusion(
        reason="kramers_kronig_window",
        n_total=int(before.size),
        n_excluded=len(excluded),
        excluded_hz=excluded,
        kept_min_hz=float(np.min(after)),
        kept_max_hz=float(np.max(after)),
    )


def _best_fit(freq, z, n_elements):
    """Try all initial-guess sets; return the (model, metrics, physics) with lowest RSS."""
    guess_sets = generate_initial_guess_sets(freq, z, n_elements)
    bounds = physical_bounds(freq, z, n_elements)

    best_model = best_metrics = best_physics = None
    for guess in guess_sets:
        try:
            model = fit_series_cole_cole(freq, z, n_elements, guess, bounds)
            metrics = evaluate_model_fit(freq, z, model)
            physics = assess_physical_admissibility(model)
            if best_metrics is None or metrics["rss"] < best_metrics["rss"]:
                best_model, best_metrics, best_physics = model, metrics, physics
        except Exception:
            continue

    if best_model is None:
        raise RuntimeError(
            f"All initial-guess sets failed for n_elements={n_elements}. "
            "Try fewer elements or check the data quality with characterization__run_kk_check."
        )
    return best_model, best_metrics, best_physics


def _element_dicts_from_model(model) -> List[dict]:
    """RQ elements with their standard errors, sorted by tau.

    ``series_parameter_uncertainties`` returns None when the fit cannot support
    an interval; the *_std fields then stay None so a report says "not
    available" instead of quoting a number that was never estimated.
    """
    stds = series_parameter_uncertainties(model)
    out = []
    for i, (r, tau, c) in enumerate(extract_rq_parameters(model), start=1):
        r_std, tau_std, c_std = stds[i - 1] if stds else (None, None, None)
        out.append(
            {
                "name": f"RQ{i}",
                "r_ohm": float(r),
                "tau_s": float(tau),
                "c": float(c),
                "r_ohm_std": r_std,
                "tau_s_std": tau_std,
                "c_std": c_std,
            }
        )
    return out


def _elements_from_model(model) -> List[ColeColeElement]:
    return [ColeColeElement(**d) for d in _element_dicts_from_model(model)]


def _best_pelton_fit(freq, z, n_elements):
    """Try all Pelton initial-guess sets; return (model, metrics, physics) with lowest RSS."""
    guess_sets = generate_pelton_guess_sets(freq, z, n_elements)
    bounds = pelton_physical_bounds(freq, z, n_elements)

    best_model = best_metrics = best_physics = None
    for guess in guess_sets:
        try:
            model = fit_pelton_cole_cole(freq, z, n_elements, guess, bounds)
            metrics = evaluate_model_fit(freq, z, model)
            physics = assess_pelton_admissibility(model)
            if best_metrics is None or metrics["rss"] < best_metrics["rss"]:
                best_model, best_metrics, best_physics = model, metrics, physics
        except Exception:
            continue

    if best_model is None:
        raise RuntimeError(
            f"All Pelton initial-guess sets failed for n_elements={n_elements}. "
            "Try fewer elements or check data quality with characterization__run_kk_check."
        )
    return best_model, best_metrics, best_physics


def _best_hn_fit(freq, z, n_elements):
    """Try all HN initial-guess sets; return (model, metrics, physics) with lowest RSS."""
    guess_sets = generate_hn_guess_sets(freq, z, n_elements)
    bounds = hn_physical_bounds(freq, z, n_elements)

    best_model = best_metrics = best_physics = None
    for guess in guess_sets:
        try:
            model = fit_series_hn(freq, z, n_elements, guess, bounds)
            metrics = evaluate_model_fit(freq, z, model)
            physics = assess_hn_admissibility(model)
            if best_metrics is None or metrics["rss"] < best_metrics["rss"]:
                best_model, best_metrics, best_physics = model, metrics, physics
        except Exception:
            continue

    if best_model is None:
        raise RuntimeError(
            f"All HN initial-guess sets failed for n_elements={n_elements}. "
            "Try fewer elements or check data quality with characterization__run_kk_check."
        )
    return best_model, best_metrics, best_physics
