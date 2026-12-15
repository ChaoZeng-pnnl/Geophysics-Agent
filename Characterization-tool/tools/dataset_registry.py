"""Read clean data produced by the ingest pipeline.

The store is append-only and flat, under SIP_PROCESSED_URI:

    sip_runs/dt=<date>/run-<series>-<run_id>.parquet    one row per uploaded file
    sip_sweeps/dt=<date>/part-<series>-<run_id>.parquet the measurements
    monitoring/dt=<date>/part-<series>-<run_id>.parquet monitoring series

A *series* is the set of runs sharing a ``series`` value — that is what a SIP
time series is, and it needs no folder of its own. Discovery reads the runs
table; a fit then reads exactly one measurement part, by the key that run
recorded. Both prefixes are also registered as Glue tables, so the same data
answers Athena SQL without a second copy.
"""
from __future__ import annotations

import io
import json
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import pandas as pd

from src.drt.dataset import SipDataset, dataset_from_table

logger = logging.getLogger(__name__)

RUNS_PREFIX = "sip_runs"
SWEEPS_PREFIX = "sip_sweeps"
MONITORING_PREFIX = "monitoring"
SPECTRA_PREFIX = "sip_spectra"
DIGITIZED_SERIES_PREFIX = "digitized_series"

# JSON-encoded columns on the runs table, expanded on read.
_JSON_COLUMNS = ("inferred_fields", "loop_ids", "conditions", "variables", "exclusions", "warnings")


def _processed_root() -> str:
    root = os.getenv("SIP_PROCESSED_URI", "")
    if not root:
        raise RuntimeError(
            "SIP_PROCESSED_URI is not set. It must point at the processed-data root "
            "(a local directory, or s3://<bucket>[/<prefix>])."
        )
    return root.rstrip("/")


def _is_s3(root: str) -> bool:
    return root.startswith("s3://")


def _split_s3(root: str) -> tuple[str, str]:
    without_scheme = root[len("s3://") :]
    bucket, _, prefix = without_scheme.partition("/")
    return bucket, prefix.strip("/")


def _s3_client():
    import boto3

    return boto3.client("s3")


def _list_keys(prefix: str) -> List[str]:
    root = _processed_root()
    if not _is_s3(root):
        base = Path(root) / prefix
        if not base.is_dir():
            return []
        return sorted(str(p.relative_to(root)) for p in base.rglob("*.parquet"))

    bucket, root_prefix = _split_s3(root)
    full = f"{root_prefix}/{prefix}" if root_prefix else prefix
    paginator = _s3_client().get_paginator("list_objects_v2")
    keys: List[str] = []
    for page in paginator.paginate(Bucket=bucket, Prefix=full):
        for item in page.get("Contents", []):
            key = item["Key"]
            if key.endswith(".parquet"):
                keys.append(key[len(root_prefix) + 1 :] if root_prefix else key)
    return sorted(keys)


def _read_object(key: str) -> Optional[bytes]:
    root = _processed_root()
    if not _is_s3(root):
        path = Path(root) / key
        return path.read_bytes() if path.exists() else None

    from botocore.exceptions import ClientError

    bucket, root_prefix = _split_s3(root)
    full = f"{root_prefix}/{key}" if root_prefix else key
    try:
        return _s3_client().get_object(Bucket=bucket, Key=full)["Body"].read()
    except ClientError as exc:
        if exc.response["Error"]["Code"] in ("404", "NoSuchKey"):
            return None
        raise


def _read_parquet(key: str) -> pd.DataFrame:
    raw = _read_object(key)
    if raw is None:
        raise FileNotFoundError(f"No object at {key!r} under the processed store.")
    return pd.read_parquet(io.BytesIO(raw))


# ---------------------------------------------------------------------------
# The runs table
# ---------------------------------------------------------------------------
def read_runs() -> pd.DataFrame:
    """Every ingested run, oldest measurement first.

    Each run is a single-row Parquet file, so this is a concat of small reads.
    At the scale these experiments produce — tens to hundreds of runs — that
    stays well under a second, and it avoids any shared mutable index that
    concurrent uploads would have to coordinate on.
    """
    keys = _list_keys(RUNS_PREFIX)
    if not keys:
        return pd.DataFrame()

    frames = []
    for key in keys:
        try:
            frames.append(_read_parquet(key))
        except (FileNotFoundError, ValueError) as exc:
            # A part being written right now, or a truncated object: skip it
            # rather than failing the whole listing, and say so.
            logger.warning("skipping unreadable run row %s: %s", key, exc)

    if not frames:
        return pd.DataFrame()
    runs = pd.concat(frames, ignore_index=True)
    return runs.sort_values("measured_at", na_position="first").reset_index(drop=True)


def _expand(row: pd.Series) -> Dict[str, Any]:
    """Turn one runs-table row into a plain dict, decoding its JSON columns."""
    record = {k: (None if pd.isna(v) else v) for k, v in row.items() if not isinstance(v, (list, dict))}
    for column in _JSON_COLUMNS:
        raw = row.get(column)
        if isinstance(raw, str):
            try:
                record[column] = json.loads(raw)
            except json.JSONDecodeError:
                logger.warning("run %s has unparseable %s", row.get("run_id"), column)
                record[column] = None
    for key, value in record.items():
        if hasattr(value, "isoformat"):
            record[key] = value.isoformat()
    return record


def list_runs(series: Optional[str] = None, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    """Runs, optionally narrowed to one series or one kind, oldest first."""
    runs = read_runs()
    if runs.empty:
        return []
    if series:
        runs = runs[runs["series"] == series]
    if kind:
        runs = runs[runs["kind"] == kind]
    return [_expand(row) for _, row in runs.iterrows()]


def list_datasets(series: Optional[str] = None, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    """One entry per series: what it is, how many runs, and when they span."""
    runs = read_runs()
    if runs.empty:
        return []
    if series:
        runs = runs[runs["series"] == series]
    if kind:
        runs = runs[runs["kind"] == kind]
    if runs.empty:
        return []

    summaries: List[Dict[str, Any]] = []
    for name, group in runs.groupby("series"):
        stamps = group["measured_at"].dropna()
        latest = group.sort_values("measured_at").iloc[-1]
        summaries.append(
            {
                "series": str(name),
                "kind": str(latest["kind"]),
                "n_runs": int(len(group)),
                "first_measured_at": str(stamps.min()) if len(stamps) else None,
                "last_measured_at": str(stamps.max()) if len(stamps) else None,
                "column_id": str(latest.get("column_id", "") or ""),
                "condition": str(latest.get("condition", "") or ""),
                "operator": str(latest.get("operator", "") or ""),
                "instrument": str(latest.get("instrument_name", "") or ""),
                "run_ids": [str(r) for r in group.sort_values("measured_at")["run_id"]],
            }
        )
    return sorted(summaries, key=lambda s: s["series"])


def get_run(series: str, run_id: Optional[str] = None) -> Dict[str, Any]:
    """Return one run of a series — the latest by default.

    Defaulting to the latest keeps single-sweep questions simple, but the
    caller is always told which run it got: analysing "the data" when ten
    sweeps exist would otherwise hide a choice that changes the answer.
    """
    runs = list_runs(series=series)
    if not runs:
        available = sorted({s["series"] for s in list_datasets()})
        raise FileNotFoundError(
            f"No series {series!r} in the processed store. Available: "
            f"{', '.join(available) if available else 'none'}"
        )

    if run_id is None:
        return runs[-1]

    for run in runs:
        if run["run_id"] == run_id:
            return run
    raise FileNotFoundError(
        f"Series {series!r} has no run {run_id!r}. Runs: "
        f"{', '.join(r['run_id'] for r in runs)}"
    )


# ---------------------------------------------------------------------------
# Measurements
# ---------------------------------------------------------------------------
@lru_cache(maxsize=32)
def _read_part(part_key: str) -> pd.DataFrame:
    """Read and cache one run's measurements. Parts are immutable, so this is safe."""
    return _read_parquet(part_key)


def load_clean_dataset(
    series: str,
    run_id: Optional[str] = None,
    *,
    loop_mode: Union[str, int] = "mean",
    geometric_factor_cm_inv: Optional[float] = None,
) -> tuple[SipDataset, Dict[str, Any]]:
    """Load one sweep as the SipDataset every analysis tool expects.

    Returns the dataset and the run it came from, so callers can report which
    measurement was analysed.
    """
    run = get_run(series, run_id)
    if run["kind"] != "sip_sweep":
        raise ValueError(
            f"Series {series!r} holds {run['kind']!r} data; SIP analysis needs sip_sweep runs."
        )
    table = _read_part(run["part_key"])
    dataset = dataset_from_table(
        table,
        run,
        loop_mode=loop_mode,
        geometric_factor_cm_inv=geometric_factor_cm_inv,
    )
    return dataset, run


# Where to go instead, so a wrong-kind call is a redirect rather than a dead end.
# A live agent stopped at the bare rejection and concluded the effluent record
# was unreadable.
_READER_HINT = {
    "digitized_series": " Read it with characterization__get_digitized_series.",
    "sip_spectrum": " Fit it with characterization__fit_sigma_imag_series.",
}


def load_monitoring_table(
    series: str, run_id: Optional[str] = None, variables: Optional[List[str]] = None
) -> tuple[pd.DataFrame, Dict[str, Any]]:
    """Load a monitoring run's tidy table, optionally filtered to some variables."""
    run = get_run(series, run_id)
    if run["kind"] != "monitoring":
        raise ValueError(
            f"Series {series!r} holds {run['kind']!r} data; this reads monitoring series."
            + _READER_HINT.get(run["kind"], "")
        )
    table = _read_part(run["part_key"])
    if variables:
        known = set(table["variable"].unique())
        unknown = [v for v in variables if v not in known]
        if unknown:
            raise ValueError(
                f"Variable(s) {', '.join(unknown)} are not in series {series!r}. "
                f"Available: {', '.join(sorted(known))}"
            )
        table = table[table["variable"].isin(variables)]
    return table, run


def load_digitized_spectra(
    series: str, run_id: Optional[str] = None
) -> tuple[pd.DataFrame, Dict[str, Any]]:
    """Load digitized sigma''(f) spectra: one row per (series_key, stage, frequency).

    These came off a published figure, not an instrument, so every row carries
    `digitization_method` and `marker_pixels`. Keep them with the data: a point
    placed by hand over an occluded marker is not the same measurement as one
    read from a clean colour centroid, and a fit that cannot tell them apart
    understates its own uncertainty.
    """
    run = get_run(series, run_id)
    if run["kind"] != "sip_spectrum":
        raise ValueError(
            f"Series {series!r} holds {run['kind']!r} data; this reads digitized "
            f"sigma'' spectra (kind 'sip_spectrum')."
        )
    return _read_part(run["part_key"]), run


def load_digitized_series(
    series: str, run_id: Optional[str] = None
) -> tuple[pd.DataFrame, Dict[str, Any]]:
    """Load a digitized x-y curve: one row per (series_key, x_value).

    The x axis keeps the name the figure used -- `pore_volumes` for an effluent
    curve -- rather than being converted to a timestamp, because the conversion
    needs a flow rate the figure does not carry.
    """
    run = get_run(series, run_id)
    if run["kind"] != "digitized_series":
        raise ValueError(
            f"Series {series!r} holds {run['kind']!r} data; this reads digitized "
            f"x-y series (kind 'digitized_series')."
        )
    return _read_part(run["part_key"]), run
