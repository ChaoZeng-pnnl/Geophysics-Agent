"""Parse a monitoring sheet (pH, conductivity, Fe2+ … against time) into tidy rows.

These sheets have no instrument header, so everything about provenance comes
from the filename, the column names, or the user's confirmed sidecar. What the
sheet does carry is a time axis and a set of measured variables, and those
arrive in whichever shape the experimenter's spreadsheet happened to have.

Output is long form — one row per (time, variable) — so that two sheets with
different columns still share one schema and one Parquet layout.
"""
from __future__ import annotations

import io
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from etl.schema import IngestError

# Column names that carry the time axis, most explicit first.
_TIME_CANDIDATES = (
    "timestamp", "datetime", "date_time", "date", "time",
    "time_point", "time_days", "elapsed_days", "day", "days", "elapsed",
)
# Columns that label a sample rather than measure something.
_LABEL_CANDIDATES = ("sample_id", "sample", "id", "label", "name")

# Units are conventionally suffixed onto the column name: Fe2_mg_L, temp_C,
# fluid_conductivity_mS_cm. Longest patterns first so mS_cm beats cm.
_UNIT_PATTERNS: Tuple[Tuple[str, str], ...] = (
    (r"_mg_L_as_CaCO3$", "mg/L as CaCO3"),
    (r"_mg_L_CaCO3$", "mg/L as CaCO3"),
    (r"_mS_cm$", "mS/cm"),
    (r"_uS_cm$", "µS/cm"),
    (r"_S_m$", "S/m"),
    (r"_mg_L$", "mg/L"),
    (r"_mol_L$", "mol/L"),
    (r"_mrad$", "mrad"),
    (r"_ohm_m$", "Ω·m"),
    (r"_hz$", "Hz"),
    (r"_degC$", "°C"),
    (r"_C$", "°C"),
    (r"_K$", "K"),
    (r"_pct$", "%"),
)


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def read_table(raw: bytes, filename: str, sheet_name: Optional[str] = None) -> pd.DataFrame:
    """Read a CSV or Excel sheet into a DataFrame, failing loudly on either."""
    lowered = filename.lower()
    try:
        if lowered.endswith((".xlsx", ".xls")):
            return pd.read_excel(io.BytesIO(raw), sheet_name=sheet_name or 0)
        return pd.read_csv(io.BytesIO(raw))
    except (ValueError, pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
        raise IngestError(f"Could not read {filename!r} as a table: {exc}") from exc


def find_time_column(df: pd.DataFrame, declared: Optional[str] = None) -> str:
    """Return the column holding the time axis.

    A sheet with no recognisable time column is not a monitoring series, and
    saying so is more useful than picking the first numeric column and hoping.
    """
    if declared:
        if declared not in df.columns:
            raise IngestError(
                f"Declared time column {declared!r} is not in the sheet. "
                f"Columns are: {', '.join(map(str, df.columns))}"
            )
        return declared

    normalised = {_norm(c): c for c in df.columns}
    for candidate in _TIME_CANDIDATES:
        if candidate in normalised:
            return normalised[candidate]

    raise IngestError(
        "No time column found. Expected one of "
        f"{', '.join(_TIME_CANDIDATES)}; the sheet has: "
        f"{', '.join(map(str, df.columns))}. Set time_column in the upload form."
    )


def classify_time(series: pd.Series) -> str:
    """Say what the time column actually is: timestamps, elapsed days, or labels.

    An elapsed-time column carries no absolute date; the caller must take that
    from the sidecar rather than invent one.
    """
    if pd.api.types.is_datetime64_any_dtype(series):
        return "timestamp"
    if pd.api.types.is_numeric_dtype(series):
        return "elapsed_days"
    parsed = pd.to_datetime(series, errors="coerce")
    if parsed.notna().all():
        return "timestamp"
    return "sample_label"


def unit_for(column: str, declared: Dict[str, str]) -> Tuple[str, bool]:
    """Return (unit, inferred). A declared unit always wins over a guessed one."""
    if column in declared:
        return declared[column], False
    for pattern, unit in _UNIT_PATTERNS:
        if re.search(pattern, str(column)):
            return unit, True
    return "", False


def to_tidy(
    df: pd.DataFrame,
    time_column: str,
    declared_units: Dict[str, str],
    start_at: Optional[datetime] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Melt a wide monitoring sheet into (timestamp, sample_id, variable, value, unit).

    Rows whose value is not numeric are dropped and reported, never silently
    discarded. ``start_at`` anchors an elapsed-time axis to a real date.
    """
    if df.empty:
        raise IngestError("The sheet has no rows.")

    basis = classify_time(df[time_column])
    label_column = next(
        (c for c in df.columns if _norm(c) in _LABEL_CANDIDATES and c != time_column),
        None,
    )

    if basis == "timestamp":
        timestamps = pd.to_datetime(df[time_column], errors="coerce")
    elif basis == "elapsed_days" and start_at is not None:
        timestamps = pd.to_datetime(start_at) + pd.to_timedelta(
            pd.to_numeric(df[time_column], errors="coerce"), unit="D"
        )
    else:
        # Elapsed time with no anchor, or sample labels: there is no absolute
        # date to be had. The elapsed value is kept in `time_value` instead.
        timestamps = pd.Series([pd.NaT] * len(df), index=df.index)

    value_columns = [
        c
        for c in df.columns
        if c != time_column and c != label_column and pd.api.types.is_numeric_dtype(df[c])
    ]
    if not value_columns:
        raise IngestError(
            "No numeric measurement columns found beside the time column "
            f"{time_column!r}."
        )

    exclusions: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []
    units: Dict[str, str] = {}
    inferred_units: List[str] = []

    for column in value_columns:
        unit, inferred = unit_for(column, declared_units)
        units[str(column)] = unit
        if inferred:
            inferred_units.append(str(column))

        for row_index, raw_value in df[column].items():
            value = pd.to_numeric(raw_value, errors="coerce")
            if pd.isna(value):
                exclusions.append(
                    {
                        "row": int(row_index),
                        "variable": str(column),
                        "reason": "value is empty or not numeric",
                        "raw_value": None if pd.isna(raw_value) else str(raw_value),
                    }
                )
                continue
            records.append(
                {
                    "timestamp": timestamps.iloc[df.index.get_loc(row_index)],
                    "time_value": pd.to_numeric(
                        df[time_column].iloc[df.index.get_loc(row_index)], errors="coerce"
                    ),
                    "sample_id": str(df[label_column].iloc[df.index.get_loc(row_index)])
                    if label_column is not None
                    else "",
                    "variable": str(column),
                    "value": float(value),
                    "unit": unit,
                }
            )

    if not records:
        raise IngestError("Every measurement value in the sheet was empty or non-numeric.")

    tidy = pd.DataFrame.from_records(records)
    info = {
        "time_basis": basis,
        "time_column": str(time_column),
        "label_column": str(label_column) if label_column else "",
        "units": units,
        "inferred_units": inferred_units,
        "exclusions": exclusions,
        "n_input_rows": int(len(df) * len(value_columns)),
    }
    return tidy, info
