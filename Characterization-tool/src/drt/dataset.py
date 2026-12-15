"""In-memory SIP dataset structures, built from clean ingested data.

The dataclasses are the contract every analysis module in this service expects
(``sip_kk``, ``sip_models``, ``sip_analysis`` all take a ``SipDataset`` or its
arrays). What changed is where they come from: the ETL pipeline parses the
instrument export once and stores a canonical table, and this module assembles
that table into the same objects the old CSV loader produced.

Loop aggregation and the geometric factor stay here rather than in the ETL:
both depend on how the caller wants to analyse the data, not on what the
instrument recorded.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Union

import numpy as np
import pandas as pd


@dataclass
class SipLoopData:
    loop_id: int
    frequency_hz: np.ndarray
    impedance_ohm: np.ndarray
    admittance_siemens: np.ndarray
    conductance_siemens: np.ndarray
    susceptance_siemens: np.ndarray
    magnitude_ratio: np.ndarray
    phase_rad: np.ndarray
    phase_deg: np.ndarray
    phase_mrad: np.ndarray
    timestamp_sec: np.ndarray
    conductivity_s_cm: Optional[np.ndarray] = None
    conductivity_s_m: Optional[np.ndarray] = None
    conductivity_real_us_cm: Optional[np.ndarray] = None
    conductivity_imag_us_cm: Optional[np.ndarray] = None


@dataclass
class SipDataset:
    source_path: Path
    metadata: Dict[str, object]
    acquisition: Dict[str, object]
    columns: List[str]
    loop_ids: np.ndarray
    loops: Dict[int, SipLoopData]
    frequency_hz: np.ndarray
    impedance_ohm: np.ndarray
    admittance_siemens: np.ndarray
    conductance_siemens: np.ndarray
    susceptance_siemens: np.ndarray
    magnitude_ratio: np.ndarray
    phase_rad: np.ndarray
    phase_deg: np.ndarray
    phase_mrad: np.ndarray
    timestamp_sec: np.ndarray
    conductivity_s_cm: Optional[np.ndarray] = None
    conductivity_s_m: Optional[np.ndarray] = None
    conductivity_real_us_cm: Optional[np.ndarray] = None
    conductivity_imag_us_cm: Optional[np.ndarray] = None


def _admittance_from_impedance(z):
    z = np.asarray(z, dtype=complex)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(z != 0, 1.0 / z, np.nan + 1j * np.nan)


def _build_loop(loop_id: int, mask: np.ndarray, arrays: Dict[str, np.ndarray]) -> SipLoopData:
    return SipLoopData(
        loop_id=loop_id,
        frequency_hz=arrays["frequency_hz"][mask],
        impedance_ohm=arrays["impedance_ohm"][mask],
        admittance_siemens=arrays["admittance_siemens"][mask],
        conductance_siemens=arrays["conductance_siemens"][mask],
        susceptance_siemens=arrays["susceptance_siemens"][mask],
        magnitude_ratio=arrays["magnitude_ratio"][mask],
        phase_rad=arrays["phase_rad"][mask],
        phase_deg=arrays["phase_deg"][mask],
        phase_mrad=arrays["phase_mrad"][mask],
        timestamp_sec=arrays["timestamp_sec"][mask],
    )


def _apply_geometric_factor_to_loop(
    loop: SipLoopData, geometric_factor_cm_inv: float
) -> SipLoopData:
    conductivity_s_cm = geometric_factor_cm_inv * loop.admittance_siemens
    loop.conductivity_s_cm = conductivity_s_cm
    loop.conductivity_s_m = 100.0 * conductivity_s_cm
    loop.conductivity_real_us_cm = np.real(conductivity_s_cm) * 1e6
    loop.conductivity_imag_us_cm = np.imag(conductivity_s_cm) * 1e6
    return loop


def _aggregate_loops(
    arrays: Dict[str, np.ndarray], loop_ids: np.ndarray, loop_mode
) -> Dict[str, np.ndarray]:
    if loop_mode == "all":
        return {k: v.copy() for k, v in arrays.items() if k != "loop"}

    unique_loops = np.unique(loop_ids)
    if len(unique_loops) == 1:
        selected = unique_loops[0]
    elif loop_mode == "first":
        selected = unique_loops[0]
    elif loop_mode == "last":
        selected = unique_loops[-1]
    elif isinstance(loop_mode, int):
        if loop_mode not in unique_loops:
            raise ValueError(
                f"Requested loop {loop_mode} not present; available: {unique_loops.tolist()}"
            )
        selected = loop_mode
    elif loop_mode == "mean":
        first_mask = loop_ids == unique_loops[0]
        freq_ref = arrays["frequency_hz"][first_mask]
        z_stack, mag_stack, ts_stack = [], [], []
        for lid in unique_loops:
            mask = loop_ids == lid
            if not np.allclose(arrays["frequency_hz"][mask], freq_ref):
                raise ValueError(
                    "Frequency grids differ across loops; cannot compute a simple mean spectrum"
                )
            z_stack.append(arrays["impedance_ohm"][mask])
            mag_stack.append(arrays["magnitude_ratio"][mask])
            ts_stack.append(arrays["timestamp_sec"][mask])

        z_mean = np.mean(np.vstack(z_stack), axis=0)
        y_mean = _admittance_from_impedance(z_mean)
        return {
            "frequency_hz": freq_ref,
            "magnitude_ratio": np.mean(np.vstack(mag_stack), axis=0),
            "phase_rad": -np.angle(z_mean),
            "phase_deg": np.degrees(-np.angle(z_mean)),
            "phase_mrad": -np.angle(z_mean) * 1e3,
            "impedance_ohm": z_mean,
            "admittance_siemens": y_mean,
            "conductance_siemens": y_mean.real,
            "susceptance_siemens": y_mean.imag,
            "timestamp_sec": np.mean(np.vstack(ts_stack), axis=0),
        }
    else:
        raise ValueError(
            "loop_mode must be one of: 'first', 'last', 'mean', 'all', or an integer loop id"
        )

    mask = loop_ids == selected
    return {k: v[mask] for k, v in arrays.items() if k != "loop"}


def arrays_from_table(table: pd.DataFrame) -> Dict[str, np.ndarray]:
    """Rebuild the complex arrays from the stored real/imag column pairs."""
    z = table["impedance_real_ohm"].to_numpy() + 1j * table["impedance_imag_ohm"].to_numpy()
    y = table["admittance_real_s"].to_numpy() + 1j * table["admittance_imag_s"].to_numpy()
    return {
        "frequency_hz": table["frequency_hz"].to_numpy(dtype=float),
        "magnitude_ratio": table["magnitude_ratio"].to_numpy(dtype=float),
        "phase_rad": table["phase_rad"].to_numpy(dtype=float),
        "phase_deg": table["phase_deg"].to_numpy(dtype=float),
        "phase_mrad": table["phase_mrad"].to_numpy(dtype=float),
        "impedance_ohm": z,
        "admittance_siemens": y,
        "conductance_siemens": y.real,
        "susceptance_siemens": y.imag,
        "timestamp_sec": table["timestamp_sec"].to_numpy(dtype=float),
        "loop": table["loop"].to_numpy(dtype=int),
    }


def dataset_from_table(
    table: pd.DataFrame,
    run: Dict[str, object],
    *,
    loop_mode: Union[str, int] = "mean",
    geometric_factor_cm_inv: Optional[float] = None,
) -> SipDataset:
    """Assemble a SipDataset from an ingested measurement table and its run record."""
    arrays = arrays_from_table(table)
    loop_ids = arrays["loop"]
    unique_loops = np.unique(loop_ids)

    loops = {int(lid): _build_loop(int(lid), loop_ids == lid, arrays) for lid in unique_loops}
    if geometric_factor_cm_inv is not None:
        loops = {
            lid: _apply_geometric_factor_to_loop(loop, geometric_factor_cm_inv)
            for lid, loop in loops.items()
        }

    selected = _aggregate_loops(arrays, loop_ids, loop_mode)

    conductivity_s_cm = conductivity_s_m = None
    conductivity_real_us_cm = conductivity_imag_us_cm = None
    if geometric_factor_cm_inv is not None:
        conductivity_s_cm = geometric_factor_cm_inv * selected["admittance_siemens"]
        conductivity_s_m = 100.0 * conductivity_s_cm
        conductivity_real_us_cm = np.real(conductivity_s_cm) * 1e6
        conductivity_imag_us_cm = np.imag(conductivity_s_cm) * 1e6

    return SipDataset(
        source_path=Path(str(run.get("raw_uri", run.get("run_id", "")))),
        metadata={
            "series": run.get("series"),
            "run_id": run.get("run_id"),
            "instrument": {
                "name": run.get("instrument_name", ""),
                "version": run.get("instrument_version", ""),
                "instance": run.get("instrument_instance", ""),
            },
            "operator": run.get("operator", ""),
            "measured_at": run.get("measured_at"),
            "column_id": run.get("column_id", ""),
            "condition": run.get("condition", ""),
        },
        acquisition=dict(run.get("conditions", {}) or {}),
        columns=list(table.columns),
        loop_ids=unique_loops,
        loops=loops,
        frequency_hz=selected["frequency_hz"],
        impedance_ohm=selected["impedance_ohm"],
        admittance_siemens=selected["admittance_siemens"],
        conductance_siemens=selected["conductance_siemens"],
        susceptance_siemens=selected["susceptance_siemens"],
        magnitude_ratio=selected["magnitude_ratio"],
        phase_rad=selected["phase_rad"],
        phase_deg=selected["phase_deg"],
        phase_mrad=selected["phase_mrad"],
        timestamp_sec=selected["timestamp_sec"],
        conductivity_s_cm=conductivity_s_cm,
        conductivity_s_m=conductivity_s_m,
        conductivity_real_us_cm=conductivity_real_us_cm,
        conductivity_imag_us_cm=conductivity_imag_us_cm,
    )
