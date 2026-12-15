"""The loader this pipeline replaces, vendored as the parity reference.

Copied verbatim from Legacy-code/DRT/dataload.py (plotting helpers and their
matplotlib import removed so it runs headless). It is deliberately frozen: the
point of these tests is that clean data reproduces what this code produced, so
this file must not be "kept in sync" with anything.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Union

import numpy as np


PathLike = Union[str, Path]


def _safe_float(value):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def _clean_row(row: List[str]) -> List[str]:
    return [item.strip() for item in row]


def _row_to_dict(row: List[str]) -> Dict[str, object]:
    if not row:
        return {}
    key = row[0]
    values = [item for item in row[1:] if item != ""]
    if not values:
        return {key: None}
    if len(values) == 1:
        return {key: _safe_float(values[0])}
    return {key: [_safe_float(item) for item in values]}


def _find_header_markers(rows: List[List[str]]) -> List[int]:
    markers = []
    for i, row in enumerate(rows):
        if row and row[0] == "***End_Of_Header***":
            markers.append(i)
    return markers


def _complex_from_mag_phase(magnitude, phase_rad):
    return np.asarray(magnitude, dtype=float) * np.exp(1j * np.asarray(phase_rad, dtype=float))


def _admittance_from_impedance(z):
    z = np.asarray(z, dtype=complex)
    with np.errstate(divide="ignore", invalid="ignore"):
        y = np.where(z != 0, 1.0 / z, np.nan + 1j * np.nan)
    return y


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


def parse_oe_psip_csv(path: PathLike) -> Dict[str, object]:
    """Parse an O&E PSIP CSV file into headers and raw table rows."""
    path = Path(path)
    with path.open("r", newline="", encoding="utf-8-sig") as handle:
        rows = [_clean_row(row) for row in csv.reader(handle)]

    marker_indices = _find_header_markers(rows)
    if len(marker_indices) < 2:
        raise ValueError(f"{path} does not look like a valid O&E PSIP export")

    meta_rows = [row for row in rows[:marker_indices[0]] if any(row)]
    acquisition_rows = [row for row in rows[marker_indices[0] + 1:marker_indices[1]] if any(row)]
    data_rows = rows[marker_indices[1] + 1:]

    # Skip the channel label row and locate the actual column row.
    header_row_index = None
    for i, row in enumerate(data_rows):
        if "Frequency[Hz]" in row and "Impedance[Ohms]" in row:
            header_row_index = i
            break
    if header_row_index is None:
        raise ValueError(f"Could not find measurement columns in {path}")

    columns = data_rows[header_row_index]
    records = [row for row in data_rows[header_row_index + 1:] if any(row)]

    metadata = {}
    for row in meta_rows:
        metadata.update(_row_to_dict(row))

    acquisition = {}
    for row in acquisition_rows:
        acquisition.update(_row_to_dict(row))

    return {
        "source_path": path,
        "metadata": metadata,
        "acquisition": acquisition,
        "columns": columns,
        "records": records,
    }


def _records_to_arrays(columns: List[str], records: List[List[str]]) -> Dict[str, np.ndarray]:
    index = {name: i for i, name in enumerate(columns)}

    def col(name, dtype=float):
        values = [row[index[name]] if index[name] < len(row) else "" for row in records]
        return np.asarray(values, dtype=dtype)

    magnitude = col("Magnitude[ratio]")
    phase_rad_raw = col("Phase_Shift[rad]")
    impedance_mag = col("Impedance[Ohms]")
    z = _complex_from_mag_phase(impedance_mag, phase_rad_raw)
    y = _admittance_from_impedance(z)
    phase_rad = -phase_rad_raw

    return {
        "frequency_hz": col("Frequency[Hz]"),
        "magnitude_ratio": magnitude,
        "phase_rad": phase_rad,
        "phase_deg": np.degrees(phase_rad),
        "phase_mrad": phase_rad * 1e3,
        "impedance_ohm": z,
        "admittance_siemens": y,
        "conductance_siemens": y.real,
        "susceptance_siemens": y.imag,
        "timestamp_sec": col("TimeStamp[Sec]"),
        "loop": col("Loop", dtype=int),
    }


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


def _apply_geometric_factor_to_loop(loop: SipLoopData, geometric_factor_cm_inv: float) -> SipLoopData:
    conductivity_s_cm = geometric_factor_cm_inv * loop.admittance_siemens
    loop.conductivity_s_cm = conductivity_s_cm
    loop.conductivity_s_m = 100.0 * conductivity_s_cm
    loop.conductivity_real_us_cm = np.real(conductivity_s_cm) * 1e6
    loop.conductivity_imag_us_cm = np.imag(conductivity_s_cm) * 1e6
    return loop


def _aggregate_loops(arrays: Dict[str, np.ndarray], loop_ids: np.ndarray, loop_mode) -> Dict[str, np.ndarray]:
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
            raise ValueError(f"Requested loop {loop_mode} not present; available loops: {unique_loops.tolist()}")
        selected = loop_mode
    elif loop_mode == "mean":
        first_mask = loop_ids == unique_loops[0]
        freq_ref = arrays["frequency_hz"][first_mask]
        z_stack = []
        mag_stack = []
        phase_stack = []
        ts_stack = []
        for loop_id in unique_loops:
            mask = loop_ids == loop_id
            if not np.allclose(arrays["frequency_hz"][mask], freq_ref):
                raise ValueError("Frequency grids differ across loops; cannot compute a simple mean spectrum")
            z_stack.append(arrays["impedance_ohm"][mask])
            mag_stack.append(arrays["magnitude_ratio"][mask])
            phase_stack.append(arrays["phase_rad"][mask])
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
        raise ValueError("loop_mode must be one of: 'first', 'last', 'mean', 'all', or an integer loop id")

    mask = loop_ids == selected
    return {k: v[mask] for k, v in arrays.items() if k != "loop"}


def load_oe_psip_dataset(
    path: PathLike,
    *,
    loop_mode: Union[str, int] = "mean",
    geometric_factor_cm_inv: Optional[float] = None,
) -> SipDataset:
    """Load an O&E PSIP CSV into a general SIP dataset structure.

    Parameters
    ----------
    path
        Path to an O&E PSIP CSV export.
    loop_mode
        How to handle repeated sweeps: ``'first'``, ``'last'``, ``'mean'``,
        ``'all'``, or a specific integer loop id.
    geometric_factor_cm_inv
        Optional geometric factor in cm^-1. If provided, conductivity is
        calculated as ``geometric_factor_cm_inv * conductance`` in S/cm.
    """
    parsed = parse_oe_psip_csv(path)
    arrays = _records_to_arrays(parsed["columns"], parsed["records"])
    loop_ids = arrays["loop"]
    unique_loops = np.unique(loop_ids)
    loops = {
        int(loop_id): _build_loop(int(loop_id), loop_ids == loop_id, arrays)
        for loop_id in unique_loops
    }
    if geometric_factor_cm_inv is not None:
        loops = {
            loop_id: _apply_geometric_factor_to_loop(loop, geometric_factor_cm_inv)
            for loop_id, loop in loops.items()
        }
    selected = _aggregate_loops(arrays, loop_ids, loop_mode)

    conductivity_s_cm = None
    conductivity_s_m = None
    conductivity_real_us_cm = None
    conductivity_imag_us_cm = None
    if geometric_factor_cm_inv is not None:
        conductivity_s_cm = geometric_factor_cm_inv * selected["admittance_siemens"]
        conductivity_s_m = 100.0 * conductivity_s_cm
        conductivity_real_us_cm = np.real(conductivity_s_cm) * 1e6
        conductivity_imag_us_cm = np.imag(conductivity_s_cm) * 1e6

    return SipDataset(
        source_path=parsed["source_path"],
        metadata=parsed["metadata"],
        acquisition=parsed["acquisition"],
        columns=parsed["columns"],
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


def load_many_oe_psip(
    paths: Iterable[PathLike],
    *,
    loop_mode: Union[str, int] = "mean",
    geometric_factor_cm_inv: Optional[float] = None,
) -> List[SipDataset]:
    """Load multiple O&E PSIP files with one call."""
    return [
        load_oe_psip_dataset(
            path,
            loop_mode=loop_mode,
            geometric_factor_cm_inv=geometric_factor_cm_inv,
        )
        for path in paths
    ]
