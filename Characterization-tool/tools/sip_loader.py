"""Tools for browsing ingested datasets and exporting their arrays.

Loading and parsing used to live here. The ingest pipeline now does that once,
on upload, so these tools read the clean store instead: what was
``load_sip_dataset`` is served by the manifest, and ``export_sip_spectrum``
slices the stored table rather than re-reading a CSV.
"""
from __future__ import annotations

from typing import Annotated, Any, Dict, List, Optional

import numpy as np

from src.schema import SipSpectrumExport
from tools._geometry import resolve_geometric_factor
from tools._metadata import save_metadata
from tools.dataset_registry import (
    get_run,
    list_datasets,
    list_runs,
    load_clean_dataset,
    load_digitized_series,
    load_monitoring_table,
)


def list_sip_datasets(
    series: Annotated[
        Optional[str],
        "Return only this series, e.g. 'col32_1mMNaCl'. Omit for all of them.",
    ] = None,
    kind: Annotated[
        Optional[str],
        "Filter by kind: 'sip_sweep' for measured spectra, 'monitoring' for geochemical "
        "series, 'sip_spectrum' for digitized sigma'' stages, 'digitized_series' for "
        "digitized x-y curves such as an effluent record.",
    ] = None,
) -> List[Dict[str, Any]]:
    """List the available datasets — one entry per series.

    A series is a column measured repeatedly under one condition, so each entry
    reports how many runs it holds and the period they span. Pass the ``series``
    to an analysis tool, plus a ``run_id`` when a specific measurement matters.
    """
    return list_datasets(series=series, kind=kind)


def list_sip_runs(
    series: Annotated[str, "Series whose measurements to list, e.g. 'col32_1mMNaCl'"],
) -> List[Dict[str, Any]]:
    """List the individual measurements in a series, oldest first.

    Each entry carries the run's own acquisition conditions and coverage:
    settings can change between sessions, and a change mid-series is often what
    explains a drift in the data.
    """
    return list_runs(series=series)


def get_run_metadata(
    series: Annotated[str, "Series the measurement belongs to"],
    run_id: Annotated[
        Optional[str], "Which measurement. Omit for the most recent in the series."
    ] = None,
) -> Dict[str, Any]:
    """Return everything recorded about one measurement.

    Covers the instrument and its version, the operator, the acquisition
    timestamp, the measurement conditions (sweep range, amplitude, timings),
    coverage, and the QC exclusions. ``inferred_fields`` lists values derived
    from the filename or column names rather than read from the file itself —
    treat those as assumptions, not measurements.
    """
    return get_run(series, run_id)


def get_monitoring_series(
    series: Annotated[str, "Monitoring series to read (kind='monitoring')"],
    run_id: Annotated[
        Optional[str], "Which sheet in the series. Omit for the most recent."
    ] = None,
    variables: Annotated[
        Optional[List[str]],
        "Variable names to return, e.g. ['pH', 'Fe2_mg_L']. Omit for all of them.",
    ] = None,
    output_dir: Annotated[
        Optional[str],
        "Local development only: a directory to also write the arrays to. Leave unset — the deployed service reaches a sandbox through load_tool_result_into_sandbox, not through files.",
    ] = None,
) -> Dict[str, Any]:
    """Return a geochemical monitoring series: values against time, with units.

    Rows carry an absolute ``timestamp`` only when the sheet had real dates or
    a start date was supplied at upload; otherwise ``time_value`` holds the
    relative time as recorded.
    """
    table, run = load_monitoring_table(series, run_id, variables)

    series_out: Dict[str, Any] = {}
    for name, group in table.groupby("variable"):
        undated = group["timestamp"].isna().all()
        ordered = group.sort_values("time_value" if undated else "timestamp")
        series_out[str(name)] = {
            "unit": str(ordered["unit"].iloc[0]),
            "timestamps": [None if t is None or t != t else str(t) for t in ordered["timestamp"]],
            "time_values": [None if v != v else float(v) for v in ordered["time_value"]],
            "sample_ids": [str(s) for s in ordered["sample_id"]],
            "values": [float(v) for v in ordered["value"]],
        }

    data = {
        "series": series,
        "run_id": run["run_id"],
        "time_basis": run.get("time_basis", ""),
        "time_column": run.get("time_column", ""),
        "variables": series_out,
    }
    meta_path = save_metadata(data, f"{series}_{run['run_id']}", "monitoring", output_dir)
    return {**data, "metadata_path": meta_path}


def get_digitized_series(
    series: Annotated[
        str,
        "Digitized x-y series to read (kind='digitized_series'), e.g. 'apatite_effluent'.",
    ],
    curves: Annotated[
        Optional[List[str]],
        "Curve names to return, e.g. ['solution_conductivity_uScm']. Omit for all of them.",
    ] = None,
    run_id: Annotated[
        Optional[str], "Which upload in the series. Omit for the most recent."
    ] = None,
) -> Dict[str, Any]:
    """Return the curves of a series digitized from a figure: values against x.

    This is how an effluent record reaches the inverse loop. Pass a curve's
    ``x_values`` and ``values`` straight to modeling_reconcile_time_axis and
    modeling_build_observation_timeline as ``effluent_pore_volumes`` and
    ``effluent_conductivity_us_cm`` when the x axis is pore volumes and the curve
    is conductivity in uS/cm.

    The x axis keeps the figure's own name (``pore_volumes`` for an effluent
    curve) and is never converted to time: that needs a flow rate the figure does
    not carry. Units are whatever the curve name states; nothing is converted.
    Every point keeps its digitization method, and points read by hand from an
    occluded or merged marker are counted so the reader can weigh them.
    """
    table, run = load_digitized_series(series, run_id)
    available = sorted(str(k) for k in table["series_key"].unique())
    if curves:
        unknown = sorted(set(curves) - set(available))
        if unknown:
            raise ValueError(
                f"Series {series!r} has no curve(s) {unknown}. Available: {available}."
            )
        table = table[table["series_key"].isin(curves)]

    out: Dict[str, Any] = {}
    for name, group in table.groupby("series_key"):
        ordered = group.sort_values("x_value")
        methods = [str(m) for m in ordered["digitization_method"]]
        out[str(name)] = {
            "x_name": str(ordered["x_name"].iloc[0]),
            "x_values": [float(v) for v in ordered["x_value"]],
            "values": [float(v) for v in ordered["value"]],
            "digitization_methods": methods,
            "n_points": len(methods),
            "n_manual": sum(m.startswith("manual") for m in methods),
        }

    return {
        "series": series,
        "run_id": run["run_id"],
        "available_curves": available,
        "curves": out,
        "limitations": [
            "Digitized from a published figure: point-reading error is not in any "
            "value here, so intervals computed from these points are optimistic.",
            "The x axis is as the figure drew it. Joining it to dated SIP stages "
            "needs a recorded flow rate, or modeling_reconcile_time_axis, which "
            "infers one and says so.",
        ],
    }


def export_sip_spectrum(
    series: Annotated[str, "Series to export, e.g. 'col32_1mMNaCl'"],
    run_id: Annotated[
        Optional[str], "Which measurement. Omit for the most recent in the series."
    ] = None,
    loop_id: Annotated[
        Optional[int],
        "Specific loop number to export. Omit to use the mean of all loops.",
    ] = None,
    geometric_factor_cm: Annotated[
        Optional[float],
        "Cell constant k in cm, the instrument's own convention (ρ = k·R); 2.85 cm "
        "for the PNNL columns. Omit to use the value recorded for the run at upload. "
        "Without either, only impedance arrays are exported.",
    ] = None,
    geometric_factor_cm_inv: Annotated[
        Optional[float],
        "The reciprocal form, K = 1/k in cm⁻¹, for callers that hold it that way. "
        "Prefer geometric_factor_cm; passing k here is wrong by a factor of k².",
    ] = None,
    output_dir: Annotated[
        Optional[str],
        "Local development only: a directory to also write the JSON to. Leave unset. "
        "The arrays are returned in the result, and a sandbox reads them via "
        "load_tool_result_into_sandbox — a written file is not needed and is not "
        "visible to the sandbox anyway.",
    ] = None,
) -> SipSpectrumExport:
    """Return the measured SIP spectrum arrays for one run.

    Frequency, impedance (real/imag), phase and — when a cell constant is known —
    complex conductivity, sorted by ascending frequency. The arrays come back in
    the result itself; to plot them, hand this tool's name to
    ``load_tool_result_into_sandbox`` and read the file it writes there.
    """
    # Same resolution as the fitting and feature tools: an explicit k wins, else
    # the one recorded for the run at upload, else conductivity is not exported.
    run_record = get_run(series, run_id)
    k_inv, geometry = resolve_geometric_factor(
        run_record,
        geometric_factor_cm=geometric_factor_cm,
        geometric_factor_cm_inv=geometric_factor_cm_inv,
    )

    mode = loop_id if loop_id is not None else "mean"
    ds, run = load_clean_dataset(
        series, run_id, loop_mode=mode, geometric_factor_cm_inv=k_inv
    )
    used_loop_id = loop_id if loop_id is not None else -1

    freq = np.asarray(ds.frequency_hz, dtype=float)
    sort_idx = np.argsort(freq)
    freq = freq[sort_idx]

    data: dict = {
        "series": series,
        "run_id": run["run_id"],
        "loop_id_used": used_loop_id,
        "freq_hz": freq,
        "impedance_ohm": np.asarray(ds.impedance_ohm, dtype=complex)[sort_idx],
        "phase_mrad": np.asarray(ds.phase_mrad)[sort_idx],
        "phase_deg": np.asarray(ds.phase_deg)[sort_idx],
        "magnitude_ratio": np.asarray(ds.magnitude_ratio)[sort_idx],
        "geometric_factor_cm": geometry["geometric_factor_cm"],
        "geometric_factor_source": geometry["source"],
    }
    if ds.conductivity_real_us_cm is not None:
        data["conductivity_real_us_cm"] = np.asarray(ds.conductivity_real_us_cm)[sort_idx]
        data["conductivity_imag_us_cm"] = np.asarray(ds.conductivity_imag_us_cm)[sort_idx]

    # Writing a file is a local-development convenience, not the delivery
    # mechanism: in the deployed system the arrays travel in this result and
    # reach a plotting sandbox through load_tool_result_into_sandbox. A missing
    # output directory is therefore normal, not an error.
    suffix = f"spectrum_loop{used_loop_id}"
    meta_path = save_metadata(data, f"{series}_{run['run_id']}", suffix, output_dir)

    return SipSpectrumExport(
        series=series,
        run_id=run["run_id"],
        loop_id_used=used_loop_id,
        metadata_path=meta_path,
        n_frequencies=int(len(freq)),
        freq_min_hz=float(np.min(freq)),
        freq_max_hz=float(np.max(freq)),
        has_conductivity=ds.conductivity_real_us_cm is not None,
        geometric_factor_cm=geometry["geometric_factor_cm"],
        geometric_factor_source=geometry["source"],
        geometric_factor_warnings=geometry["warnings"],
        freq_hz=[float(v) for v in freq],
        impedance_real_ohm=[float(v) for v in np.real(data["impedance_ohm"])],
        impedance_imag_ohm=[float(v) for v in np.imag(data["impedance_ohm"])],
        phase_mrad=[float(v) for v in data["phase_mrad"]],
        conductivity_real_us_cm=(
            [float(v) for v in data["conductivity_real_us_cm"]]
            if "conductivity_real_us_cm" in data else None
        ),
        conductivity_imag_us_cm=(
            [float(v) for v in data["conductivity_imag_us_cm"]]
            if "conductivity_imag_us_cm" in data else None
        ),
    )
