"""Tool: Kramers-Kronig consistency check on a SIP spectrum."""
from __future__ import annotations

from typing import Annotated, Optional, Tuple

import numpy as np

from src.drt.sip_kk import run_kk_test
from src.schema import KkCheckResult
from tools._metadata import save_metadata
from tools._geometry import resolve_geometric_factor
from tools.dataset_registry import get_run, load_clean_dataset


def run_kk_check(
    series: Annotated[str, "Series to analyse, e.g. 'col32_1mMNaCl' (see characterization__list_datasets)"],
    loop_id: Annotated[
        Optional[int],
        "Specific loop (sweep) number to validate. Omit to use the mean of all loops.",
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
) -> KkCheckResult:
    """Run a linear Kramers-Kronig consistency check on a SIP impedance spectrum.

    Fits an RC-ladder basis to the impedance data and reports the valid
    frequency range, detected outliers, and residual magnitudes.  A spectrum
    'passes' when there are no outliers and the valid window covers >90 % of
    the measured frequency decades.

    Call this before fitting Cole-Cole models to verify data quality.
    When output_dir (or SIP_OUTPUT_DIR) is set, a JSON file with freq,
    measured impedance, KK model fit, and residuals is written for plotting.
    """
    freq, z, used_loop_id, run, geometry = _load_single_spectrum(
        series, run_id, loop_id, geometric_factor_cm_inv, geometric_factor_cm
    )

    kk = run_kk_test(freq, z)

    outlier_freqs = freq[kk.outlier_index].tolist() if kk.outlier_index.size > 0 else []
    f_min, f_max = kk.f_lim
    n_valid = int(len(kk.freq_valid))
    n_total = int(len(freq))
    n_outliers = int(kk.outlier_index.size)

    rms_real = float(np.sqrt(np.mean(kk.residuals.real ** 2)))
    rms_imag = float(np.sqrt(np.mean(kk.residuals.imag ** 2)))

    valid_decades = np.log10(f_max) - np.log10(f_min) if f_max > f_min > 0 else 0.0
    total_decades = (
        np.log10(np.max(freq)) - np.log10(np.min(freq)) if np.min(freq) > 0 else 0.0
    )
    coverage_ok = (valid_decades / total_decades) > 0.9 if total_decades > 0 else False
    passed = n_outliers == 0 and coverage_ok

    meta_path = save_metadata(
        data={
            "series": series,
            "run_id": run["run_id"],
            "loop_id_used": used_loop_id,
            "freq_hz": kk.freq_fit,
            "z_measured": kk.z_fit,
            "z_kk_model": kk.z_model,
            "residuals_pct": kk.residuals,
            "outlier_index": kk.outlier_index,
            "outlier_freq_hz": outlier_freqs,
            "f_min_hz": f_min,
            "f_max_hz": f_max,
            "freq_valid_hz": kk.freq_valid,
            "z_valid": kk.z_valid,
            "passed": passed,
        },
        source_path=f"{series}_{run['run_id']}",
        suffix=f"kk_loop{used_loop_id}",
        output_dir=output_dir,
    )

    return KkCheckResult(
        loop_id_used=used_loop_id,
        geometric_factor_cm=geometry["geometric_factor_cm"],
        geometric_factor_source=geometry["source"],
        geometric_factor_warnings=geometry["warnings"],
        n_total_points=n_total,
        n_valid_points=n_valid,
        n_outliers=n_outliers,
        outlier_frequencies_hz=outlier_freqs,
        f_min_hz=float(f_min),
        f_max_hz=float(f_max),
        rms_residual_real_pct=rms_real,
        rms_residual_imag_pct=rms_imag,
        passed=passed,
        metadata_path=meta_path,
    )


# ---------------------------------------------------------------------------
# Shared spectrum loader used by sip_qc, sip_fitting, and sip_features
# ---------------------------------------------------------------------------

def _load_single_spectrum(
    series: str,
    run_id: Optional[str],
    loop_id: Optional[int],
    geometric_factor_cm_inv: Optional[float] = None,
    geometric_factor_cm: Optional[float] = None,
) -> Tuple[np.ndarray, np.ndarray, int, dict, dict]:
    """Return (freq, z, used_loop_id, run, geometry) for one measurement sweep.

    Reads the dataset the ingest pipeline already cleaned, so no tool in this
    service parses an instrument export. ``used_loop_id = -1`` signals that the
    mean across all loops was used.

    The cell constant is resolved once here — from the argument, else from what
    the run recorded at upload — so every tool converts impedance to
    conductivity the same way and reports where the constant came from.
    """
    # The cell constant may live on the run record, which is a metadata-table
    # read rather than a sweep read — so resolve it before touching the data.
    run_record = get_run(series, run_id)
    k_inv, geometry = resolve_geometric_factor(
        run_record,
        geometric_factor_cm=geometric_factor_cm,
        geometric_factor_cm_inv=geometric_factor_cm_inv,
    )

    mode = loop_id if loop_id is not None else "mean"
    ds, run = load_clean_dataset(
        series,
        run_id,
        loop_mode=mode,
        geometric_factor_cm_inv=k_inv,
    )
    used_loop_id = loop_id if loop_id is not None else -1

    freq = np.asarray(ds.frequency_hz, dtype=float)
    z = np.asarray(ds.impedance_ohm, dtype=complex)
    sort_idx = np.argsort(freq)
    return freq[sort_idx], z[sort_idx], used_loop_id, run, geometry
