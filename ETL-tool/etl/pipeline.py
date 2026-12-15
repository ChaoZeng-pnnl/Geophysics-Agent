"""The ETL engine: raw upload in, catalogued run out.

One file becomes one run. Extraction pulls the instrument's own account of the
measurement out of the header; the filename supplies what the header does not
know (which column, which solution); the sidecar overrides both, because the
user has seen and confirmed those values — except the acquisition timestamp,
where the header is precise to the second and the form only knows a date.

Three invariants hold throughout:

* Nothing is invented. Values that came from inference rather than from the
  file are named in ``inferred_fields``.
* Nothing is dropped silently. Every excluded row is recorded on the run row
  with its reason.
* Nothing is rewritten. Both objects a run produces are new and uniquely
  named, so concurrent uploads never race and a re-delivered event is a no-op.

Runs that share a ``series`` are a time series; assembling them is the
reader's job, and needs no coordination at write time.
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from etl.naming import parse_filename
from etl.parsers import monitoring as monitoring_parser
from etl.parsers import oe_psip
from etl.parsers.registry import detect
from etl.schema import (
    ETL_VERSION,
    MAX_EXCLUSIONS_RECORDED,
    DIGITIZED_SERIES_PREFIX,
    MONITORING_PREFIX,
    RUNS_PREFIX,
    SPECTRA_PREFIX,
    SWEEPS_PREFIX,
    IngestError,
    RunRecord,
    Sidecar,
)
from etl.storage import Storage

logger = logging.getLogger(__name__)

_UNDATED_PARTITION = "1970-01-01"


def _sha8(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()[:8]


def _slug(text: str) -> str:
    """Make a value safe for an S3 key and for a Hive partition value."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text)).strip("-")
    return cleaned or "unknown"


def run_id_for(measured_at: Optional[datetime], raw: bytes) -> str:
    """Identify a run by when it was measured and what it contains.

    The hash makes ingest idempotent — the same file always lands on the same
    key — and disambiguates two sweeps recorded in the same second.
    """
    stamp = measured_at.strftime("%Y%m%dT%H%M%S") if measured_at else "undated"
    return f"{stamp}_{_sha8(raw)}"


def find_ingested(processed: Storage, raw: bytes) -> Optional[str]:
    """Return the runs-table key of a run already made from these exact bytes.

    Searches every date partition, not only the one this upload would land in:
    a file without an instrument timestamp (a digitized figure, a monitoring
    sheet) takes its date from the upload form, so the same bytes uploaded on
    another day resolved to another partition and were ingested a second time.
    The key's 8-character hash narrows the search; the full sha256 stored in
    the run row decides.
    """
    digest = hashlib.sha256(raw).hexdigest()
    suffix = f"_{digest[:8]}.parquet"
    for key in processed.list_keys(f"{RUNS_PREFIX}/"):
        if not key.endswith(suffix):
            continue
        body = processed.get_bytes(key)
        if body is None:
            continue
        row = pd.read_parquet(io.BytesIO(body))
        if not row.empty and row.iloc[0].get("sha256") == digest:
            return key
    return None


def _partition(measured_at: Optional[datetime]) -> str:
    return measured_at.strftime("%Y-%m-%d") if measured_at else _UNDATED_PARTITION


# ---------------------------------------------------------------------------
# sip_sweep
# ---------------------------------------------------------------------------
def _build_sweep(raw: bytes) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Parse a PSIP export into the canonical measurement table plus its metadata."""
    parsed = oe_psip.parse_psip_csv(raw.decode("utf-8-sig", errors="replace"))
    arrays = oe_psip.records_to_arrays(parsed["columns"], parsed["records"])

    z = arrays["impedance_ohm"]
    y = arrays["admittance_siemens"]
    table = pd.DataFrame(
        {
            "loop": arrays["loop"].astype("int32"),
            "frequency_hz": arrays["frequency_hz"],
            "magnitude_ratio": arrays["magnitude_ratio"],
            "phase_rad": arrays["phase_rad"],
            "phase_deg": arrays["phase_deg"],
            "phase_mrad": arrays["phase_mrad"],
            # Parquet has no complex type; the characterization tool
            # recombines these two into the complex arrays it fits.
            "impedance_real_ohm": np.real(z),
            "impedance_imag_ohm": np.imag(z),
            "admittance_real_s": np.real(y),
            "admittance_imag_s": np.imag(y),
            "timestamp_sec": arrays["timestamp_sec"],
        }
    )

    n_input = len(table)
    exclusions: List[Dict[str, Any]] = []

    invalid = ~np.isfinite(table["frequency_hz"]) | (table["frequency_hz"] <= 0)
    for row in table.index[invalid]:
        exclusions.append(
            {"row": int(row), "reason": "frequency is not a positive finite number"}
        )
    table = table[~invalid]

    duplicated = table.duplicated(subset=["loop", "frequency_hz"], keep="first")
    for row in table.index[duplicated]:
        exclusions.append(
            {
                "row": int(row),
                "reason": "duplicate (loop, frequency) pair; first occurrence kept",
                "loop": int(table.at[row, "loop"]),
                "frequency_hz": float(table.at[row, "frequency_hz"]),
            }
        )
    table = table[~duplicated]

    if table.empty:
        raise IngestError("No valid measurement rows remained after validation.")

    table = table.sort_values(["loop", "frequency_hz"]).reset_index(drop=True)

    warnings: List[str] = []
    loop_sizes = table.groupby("loop").size()
    if loop_sizes.nunique() > 1:
        warnings.append(
            "Loops have different numbers of frequencies: "
            f"{loop_sizes.to_dict()}. Mean aggregation over loops will fail for this run."
        )

    metadata = parsed["metadata"]
    acquisition = parsed["acquisition"]
    instrument = oe_psip.instrument_block(metadata)
    first_loop = table["loop"].iloc[0]

    info = {
        "instrument": instrument,
        "operator": str(metadata.get("Operator", "") or ""),
        "measured_at": oe_psip.parse_measured_at(metadata),
        "user_comment": str(acquisition.get("User_Comment", "") or ""),
        "conditions": {k: v for k, v in acquisition.items() if k != "User_Comment"},
        "loop_ids": sorted(int(v) for v in table["loop"].unique()),
        "n_frequencies": int((table["loop"] == first_loop).sum()),
        "freq_min_hz": float(table["frequency_hz"].min()),
        "freq_max_hz": float(table["frequency_hz"].max()),
        "n_input_rows": n_input,
        "exclusions": exclusions,
        "warnings": warnings,
    }
    return table, info


# ---------------------------------------------------------------------------
# digitized from a figure
# ---------------------------------------------------------------------------
def _build_digitized_spectra(raw: bytes, filename: str) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Digitized sigma''(f) spectra, with per-point digitization provenance kept."""
    from etl.parsers import digitized

    table, info = digitized.parse_sip_spectra(digitized.read_table(raw, filename))
    info["measured_at"] = None       # a figure carries no acquisition timestamp
    return table, info


def _build_digitized_series(raw: bytes, filename: str) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Digitized x-y curves (effluent chemistry, recovery) on the figure's own axis."""
    from etl.parsers import digitized

    table, info = digitized.parse_xy_series(digitized.read_table(raw, filename))
    info["measured_at"] = None
    return table, info


# ---------------------------------------------------------------------------
# monitoring
# ---------------------------------------------------------------------------
def _build_monitoring(
    raw: bytes, filename: str, sidecar: Sidecar
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Parse a monitoring sheet into tidy rows plus what could be learned about it."""
    df = monitoring_parser.read_table(raw, filename)
    time_column = monitoring_parser.find_time_column(df, sidecar.time_column)
    tidy, parse_info = monitoring_parser.to_tidy(
        df,
        time_column=time_column,
        declared_units=sidecar.units,
        start_at=sidecar.measured_at,
    )

    variables = [
        {
            "name": str(name),
            "unit": parse_info["units"].get(str(name), ""),
            "n_points": int(len(group)),
            "value_min": float(group["value"].min()),
            "value_max": float(group["value"].max()),
        }
        for name, group in tidy.groupby("variable")
    ]

    warnings: List[str] = []
    if parse_info["time_basis"] != "timestamp" and sidecar.measured_at is None:
        warnings.append(
            f"Time column {time_column!r} holds "
            f"{parse_info['time_basis'].replace('_', ' ')}, and no start date was given, "
            "so rows carry relative time only."
        )

    info = {
        "instrument": {},
        "operator": "",
        "measured_at": sidecar.measured_at,
        "user_comment": "",
        "variables": variables,
        "time_column": parse_info["time_column"],
        "time_basis": parse_info["time_basis"],
        "inferred_units": parse_info["inferred_units"],
        "n_input_rows": parse_info["n_input_rows"],
        "exclusions": parse_info["exclusions"],
        "warnings": warnings,
    }
    return tidy, info


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------
def _write_parquet(store: Storage, key: str, table: pd.DataFrame) -> str:
    buffer = io.BytesIO()
    pq.write_table(
        pa.Table.from_pandas(table, preserve_index=False), buffer, compression="snappy"
    )
    return store.put_bytes(key, buffer.getvalue(), "application/vnd.apache.parquet")


def process(
    raw: bytes,
    filename: str,
    sidecar: Sidecar,
    processed: Storage,
    raw_uri: str,
) -> Optional[RunRecord]:
    """Run one uploaded file through the pipeline and append it to the store.

    Returns the run record, or None when this exact file has already been
    ingested — S3 delivers events at least once, and a duplicate must not
    produce a second copy.
    """
    # Idempotency is on content, not on the key or the date: the same bytes are
    # ingested once, whatever series, date or notes a later upload carries.
    already = find_ingested(processed, raw)
    if already:
        logger.info(
            "these bytes were already ingested as %s; nothing to do",
            already.rsplit("/", 1)[-1],
        )
        return None

    kind, source_format = detect(filename, raw)
    logger.info("detected kind=%s format=%s for %s", kind, source_format, filename)

    if kind == "sip_sweep":
        table, info = _build_sweep(raw)
    elif kind == "sip_spectrum":
        table, info = _build_digitized_spectra(raw, filename)
    elif kind == "digitized_series":
        table, info = _build_digitized_series(raw, filename)
    else:
        table, info = _build_monitoring(raw, filename, sidecar)

    name = parse_filename(filename)
    inferred: List[str] = []

    # The instrument's header wins for acquisition time: it is a recorded fact,
    # precise to the second, while the form's value is pre-filled from a
    # filename that carries only a date.
    measured_at = info.get("measured_at") or sidecar.measured_at
    if measured_at is None and name.measured_on is not None:
        measured_at = datetime.combine(name.measured_on, datetime.min.time())
        inferred.append("measured_at")

    column_id = sidecar.column_id or name.column_id
    if not sidecar.column_id and name.column_id:
        inferred.append("column_id")
    condition = sidecar.condition or name.condition
    if not sidecar.condition and name.condition:
        inferred.append("condition")
    replicate = sidecar.replicate if sidecar.replicate is not None else name.replicate
    if sidecar.replicate is None and name.replicate is not None:
        inferred.append("replicate")

    # The series is what makes a set of uploads one time series. Prefer the
    # value the user confirmed; otherwise build it from the resolved column and
    # condition — which already merge sidecar over filename — so a file with a
    # malformed name but a complete sidecar joins the right series instead of
    # spawning one of its own. The replicate index is deliberately excluded,
    # matching ParsedName.series_key: repeats of one condition are one series.
    # The filename stem is only a last resort, when even column and condition
    # are unknown.
    if sidecar.series:
        series = sidecar.series
    elif column_id and condition:
        series = f"{column_id}_{condition}"
        inferred.append("series")
    else:
        series = _slug(filename.rsplit("/", 1)[-1].rsplit(".", 1)[0])
        inferred.append("series")
    inferred.extend(f"unit:{c}" for c in info.get("inferred_units", []))

    run_id = run_id_for(measured_at, raw)
    partition = _partition(measured_at)
    data_prefix = {
        "sip_sweep": SWEEPS_PREFIX,
        "sip_spectrum": SPECTRA_PREFIX,
        "digitized_series": DIGITIZED_SERIES_PREFIX,
        "monitoring": MONITORING_PREFIX,
    }[kind]
    part_key = f"{data_prefix}/dt={partition}/part-{_slug(series)}-{run_id}.parquet"
    run_key = f"{RUNS_PREFIX}/dt={partition}/run-{_slug(series)}-{run_id}.parquet"

    instrument = info.get("instrument") or {}
    if sidecar.instrument:
        instrument = {**instrument, "name": sidecar.instrument}

    exclusions = info.get("exclusions", [])
    record = RunRecord(
        run_id=run_id,
        series=series,
        kind=kind,
        format=source_format,
        etl_version=ETL_VERSION,
        ingested_at=datetime.now(timezone.utc),
        part_key=part_key,
        original_filename=filename.rsplit("/", 1)[-1],
        raw_uri=raw_uri,
        sha256=hashlib.sha256(raw).hexdigest(),
        measured_at=measured_at,
        instrument_name=str(instrument.get("name", "")),
        instrument_version=str(instrument.get("version", "")),
        instrument_instance=str(instrument.get("instance", "")),
        operator=sidecar.operator or info.get("operator", ""),
        column_id=column_id,
        condition=condition,
        replicate=replicate,
        user_comment=sidecar.user_comment or info.get("user_comment", ""),
        geometric_factor_cm=sidecar.geometric_factor_cm,
        inferred_fields=json.dumps(inferred),
        n_rows=int(len(table)),
        loop_ids=json.dumps(info.get("loop_ids", [])),
        n_frequencies=int(info.get("n_frequencies", 0)),
        freq_min_hz=float(info.get("freq_min_hz", 0.0)),
        freq_max_hz=float(info.get("freq_max_hz", 0.0)),
        conditions=json.dumps(info.get("conditions", {}), default=str),
        variables=json.dumps(info.get("variables", []), default=str),
        time_column=info.get("time_column", ""),
        time_basis=info.get("time_basis", ""),
        n_input_rows=int(info.get("n_input_rows", len(table))),
        n_excluded_rows=len(exclusions),
        exclusions=json.dumps(exclusions[:MAX_EXCLUSIONS_RECORDED], default=str),
        exclusions_truncated=len(exclusions) > MAX_EXCLUSIONS_RECORDED,
        warnings=json.dumps(info.get("warnings", [])),
    )

    # Measurements first, then the run row: the run row is what readers list,
    # so its presence must mean the data behind it is already there.
    _write_parquet(processed, part_key, table)
    _write_parquet(processed, run_key, pd.DataFrame([record.model_dump()]))

    logger.info(
        "ingested run %s into series %s: kind=%s rows=%d excluded=%d",
        run_id, series, kind, len(table), len(exclusions),
    )
    return record
