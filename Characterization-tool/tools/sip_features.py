"""Tool: extract scalar spectral features from a SIP spectrum."""
from __future__ import annotations

from typing import Annotated, Optional

import numpy as np

from src.drt.sip_analysis import phase_shift_mrad, conductivity_components_us_cm
from src.schema import SipFeatures
from tools._metadata import save_metadata
from tools.sip_qc import _load_single_spectrum


def extract_sip_features(
    series: Annotated[str, "Series to analyse, e.g. 'col32_1mMNaCl' (see characterization__list_datasets)"],
    loop_id: Annotated[
        Optional[int],
        "Loop (sweep) number to analyse. Omit to use the mean spectrum.",
    ] = None,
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
) -> SipFeatures:
    """Extract scalar spectral features from a SIP measurement.

    Returns frequency-domain observables (phase peak, conductivity range) that
    are suitable for hypothesis generation, coupling rules, or trend monitoring.
    Does not run KK validation or Cole-Cole fitting — call those tools separately.

    When output_dir (or SIP_OUTPUT_DIR) is set, a JSON file with frequency,
    phase, and conductivity arrays (plus all scalar features) is written for
    use by a plotting sandbox.
    """
    freq, z, used_loop_id, run, geometry = _load_single_spectrum(
        series, run_id, loop_id, geometric_factor_cm_inv, geometric_factor_cm
    )

    phase = phase_shift_mrad(z)

    positive_idx = np.where(phase > 0)[0]
    if positive_idx.size > 0:
        pk = positive_idx[np.argmax(phase[positive_idx])]
        phase_peak_mrad = float(phase[pk])
        phase_peak_freq_hz = float(freq[pk])
    else:
        phase_peak_mrad = phase_peak_freq_hz = None

    phase_at_1hz = _interp_at(freq, phase, 1.0)

    sigma_real_low = sigma_real_high = sigma_imag_peak = sigma_imag_peak_freq = None
    sigma_real_arr = sigma_imag_arr = None
    k_inv = geometry["geometric_factor_cm_inv"]
    if k_inv is not None:
        sigma_real_arr, sigma_imag_arr = conductivity_components_us_cm(z, k_inv)
        sigma_real_low = float(sigma_real_arr[np.argmin(freq)])
        sigma_real_high = float(sigma_real_arr[np.argmax(freq)])
        pos_imag_idx = np.where(sigma_imag_arr > 0)[0]
        if pos_imag_idx.size > 0:
            pk_idx = pos_imag_idx[np.argmax(sigma_imag_arr[pos_imag_idx])]
            sigma_imag_peak = float(sigma_imag_arr[pk_idx])
            sigma_imag_peak_freq = float(freq[pk_idx])

    meta_data: dict = {
        "series": series,
            "run_id": run["run_id"],
        "loop_id_used": used_loop_id,
        "freq_hz": freq,
        "phase_mrad": phase,
        "phase_peak_mrad": phase_peak_mrad,
        "phase_peak_freq_hz": phase_peak_freq_hz,
        "phase_at_1hz_mrad": phase_at_1hz,
        "has_conductivity": k_inv is not None,
        "geometric_factor_cm": geometry["geometric_factor_cm"],
        "geometric_factor_source": geometry["source"],
        "geometric_factor_warnings": geometry["warnings"],
    }
    if sigma_real_arr is not None:
        meta_data["sigma_real_us_cm"] = sigma_real_arr
        meta_data["sigma_imag_us_cm"] = sigma_imag_arr
        meta_data["sigma_real_low_hz_uS_cm"] = sigma_real_low
        meta_data["sigma_real_high_hz_uS_cm"] = sigma_real_high
        meta_data["sigma_imag_peak_uS_cm"] = sigma_imag_peak
        meta_data["sigma_imag_peak_freq_hz"] = sigma_imag_peak_freq

    meta_path = save_metadata(
        data=meta_data,
        source_path=f"{series}_{run['run_id']}",
        suffix=f"features_loop{used_loop_id}",
        output_dir=output_dir,
    )

    return SipFeatures(
        loop_id_used=used_loop_id,
        n_frequencies=int(len(freq)),
        freq_min_hz=float(np.min(freq)),
        freq_max_hz=float(np.max(freq)),
        phase_peak_mrad=phase_peak_mrad,
        phase_peak_freq_hz=phase_peak_freq_hz,
        phase_at_1hz_mrad=phase_at_1hz,
        sigma_real_low_hz_uS_cm=sigma_real_low,
        sigma_real_high_hz_uS_cm=sigma_real_high,
        sigma_imag_peak_uS_cm=sigma_imag_peak,
        sigma_imag_peak_freq_hz=sigma_imag_peak_freq,
        has_conductivity=k_inv is not None,
        geometric_factor_cm=geometry["geometric_factor_cm"],
        geometric_factor_source=geometry["source"],
        geometric_factor_warnings=geometry["warnings"],
        metadata_path=meta_path,
    )


def _interp_at(freq: np.ndarray, values: np.ndarray, target_hz: float) -> Optional[float]:
    """Log-linear interpolation of ``values`` at ``target_hz``."""
    if target_hz < freq.min() or target_hz > freq.max():
        return None
    return float(np.interp(np.log10(target_hz), np.log10(freq), values))
