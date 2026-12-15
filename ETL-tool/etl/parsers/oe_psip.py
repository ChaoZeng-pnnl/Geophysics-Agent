"""Parse O&E PSIP CSV exports into a canonical measurement table.

Moved here from Characterization-tool/src/drt/dataload.py: instrument parsing
belongs to the ingest pipeline, and the characterization service now reads the
clean table this produces. The header splitting and array derivation are
unchanged from that module — analysis results must not shift because data
changed hands.

The file has three sections separated by ``***End_Of_Header***`` markers:
metadata (instrument, operator, date, time), acquisition settings (sweep,
amplitude, timings), and the measurement table.
"""
from __future__ import annotations

import csv
from datetime import datetime
from typing import Any, Dict, List, Optional

import numpy as np

from etl.schema import IngestError

# Columns the measurement table must carry for the derivation below to work.
REQUIRED_COLUMNS = (
    "Frequency[Hz]",
    "Magnitude[ratio]",
    "Phase_Shift[rad]",
    "Impedance[Ohms]",
    "TimeStamp[Sec]",
    "Loop",
)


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


def _complex_from_mag_phase(magnitude, phase_rad):
    return np.asarray(magnitude, dtype=float) * np.exp(1j * np.asarray(phase_rad, dtype=float))


def _admittance_from_impedance(z):
    z = np.asarray(z, dtype=complex)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(z != 0, 1.0 / z, np.nan + 1j * np.nan)


def parse_psip_csv(text: str) -> Dict[str, Any]:
    """Split a PSIP export into metadata, acquisition settings and table rows."""
    rows = [_clean_row(row) for row in csv.reader(text.splitlines())]
    marker_indices = [i for i, row in enumerate(rows) if row and row[0] == "***End_Of_Header***"]
    if len(marker_indices) < 2:
        raise IngestError(
            "Not a valid O&E PSIP export: expected two '***End_Of_Header***' markers, "
            f"found {len(marker_indices)}."
        )

    meta_rows = [row for row in rows[: marker_indices[0]] if any(row)]
    acquisition_rows = [
        row for row in rows[marker_indices[0] + 1 : marker_indices[1]] if any(row)
    ]
    data_rows = rows[marker_indices[1] + 1 :]

    header_row_index = None
    for i, row in enumerate(data_rows):
        if "Frequency[Hz]" in row and "Impedance[Ohms]" in row:
            header_row_index = i
            break
    if header_row_index is None:
        raise IngestError(
            "Could not find the measurement header row (needs 'Frequency[Hz]' and "
            "'Impedance[Ohms]')."
        )

    columns = data_rows[header_row_index]
    records = [row for row in data_rows[header_row_index + 1 :] if any(row)]
    if not records:
        raise IngestError("The measurement table is empty.")

    missing = [c for c in REQUIRED_COLUMNS if c not in columns]
    if missing:
        raise IngestError(f"Measurement table is missing required column(s): {', '.join(missing)}")

    metadata: Dict[str, object] = {}
    for row in meta_rows:
        metadata.update(_row_to_dict(row))

    acquisition: Dict[str, object] = {}
    for row in acquisition_rows:
        acquisition.update(_row_to_dict(row))

    return {
        "metadata": metadata,
        "acquisition": acquisition,
        "columns": columns,
        "records": records,
    }


def records_to_arrays(columns: List[str], records: List[List[str]]) -> Dict[str, np.ndarray]:
    """Derive the physical quantities from the raw table.

    Note the sign convention: phase is the *negated* ``Phase_Shift[rad]``
    column. Every downstream fit and QC check assumes it, so it is preserved
    exactly as the original loader had it.
    """
    index = {name: i for i, name in enumerate(columns)}

    def col(name, dtype=float):
        values = [row[index[name]] if index[name] < len(row) else "" for row in records]
        try:
            return np.asarray(values, dtype=dtype)
        except ValueError as exc:
            raise IngestError(f"Column {name!r} contains a value that is not numeric: {exc}") from exc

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
        "timestamp_sec": col("TimeStamp[Sec]"),
        "loop": col("Loop", dtype=int),
    }


def parse_measured_at(metadata: Dict[str, Any]) -> Optional[datetime]:
    """Combine the header Date and Time fields into a timestamp.

    The instrument writes DD/MM/YYYY. Read as a US date, 28/08/2024 either
    throws or — worse for dates like 03/04/2024 — silently becomes March 4th,
    so the order is pinned explicitly here.
    """
    raw_date = metadata.get("Date")
    raw_time = metadata.get("Time")
    if not raw_date:
        return None

    text = f"{raw_date} {raw_time}".strip() if raw_time else str(raw_date).strip()
    fmt = "%d/%m/%Y %H:%M:%S" if raw_time else "%d/%m/%Y"
    try:
        return datetime.strptime(text, fmt)
    except ValueError as exc:
        raise IngestError(
            f"Could not read the acquisition date/time {text!r} as DD/MM/YYYY: {exc}"
        ) from exc


def instrument_block(metadata: Dict[str, Any]) -> Dict[str, Any]:
    """The instrument's self-description, as three stable fields."""
    # "Instance,02" reaches us as the float 2.0, because the header reader
    # coerces anything numeric. Restore the zero-padded form the instrument
    # wrote, so the manifest matches what an operator sees on the machine.
    instance = metadata.get("Instance", "")
    if isinstance(instance, float) and instance.is_integer():
        instance = f"{int(instance):02d}"

    return {
        "name": next(
            (k for k in metadata if str(k).upper().startswith("OE PSIP")),
            "OE PSIP Measurement",
        ),
        "version": str(metadata.get("PSIP_Version", "")),
        "instance": str(instance),
    }
