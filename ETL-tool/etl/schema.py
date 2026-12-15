"""Contracts for the SIP ingest pipeline — sidecar in, catalogued rows out.

Storage is append-only and flat. Each uploaded file becomes two immutable
objects under date-partitioned prefixes:

    sip_sweeps/dt=2024-08-28/part-<sha8>.parquet   the measurements
    sip_runs/dt=2024-08-28/run-<sha8>.parquet      one row describing the run

Nothing is ever read-modified-written, so concurrent uploads cannot race, and a
series is simply the set of runs sharing a ``series`` value — which is why a
time series of ten sweeps costs twenty objects in two prefixes rather than
thirty objects across ten folders.

``series`` is deliberately a column, not a partition key. Partition projection
over an unbounded string requires Athena's ``injected`` type, which forces every
query to filter on it and makes "list everything" impossible to express.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

ETL_VERSION = "0.2.0"

DatasetKind = Literal["sip_sweep", "monitoring", "sip_spectrum", "digitized_series"]
SourceFormat = Literal[
    "oe_psip_csv", "table_csv", "table_xlsx",
    # Digitized from a published figure rather than exported by an instrument.
    # Kept as its own format so nothing downstream can mistake a curve read off
    # a plot for a measurement the instrument wrote.
    "digitized_sip_csv", "digitized_series_csv",
]

# Prefixes, one per Glue table.
SWEEPS_PREFIX = "sip_sweeps"
RUNS_PREFIX = "sip_runs"
MONITORING_PREFIX = "monitoring"
SPECTRA_PREFIX = "sip_spectra"
DIGITIZED_SERIES_PREFIX = "digitized_series"

# Exclusion detail is kept inline on the run row; a pathological file must not
# be able to bloat the metadata table.
MAX_EXCLUSIONS_RECORDED = 200


class Sidecar(BaseModel):
    """Metadata the user confirmed in the upload form, uploaded next to the data file.

    Everything here overrides what the parser infers, except the acquisition
    timestamp of an instrument export: the header records that to the second,
    while the form pre-fills a date from the filename.
    """

    measured_at: Optional[datetime] = None
    instrument: Optional[str] = None
    operator: Optional[str] = None
    column_id: Optional[str] = None
    condition: Optional[str] = None
    replicate: Optional[int] = None
    series: Optional[str] = None
    user_comment: Optional[str] = None
    # The cell constant k in ρ = k·R, in cm (2.85 cm for the PNNL columns).
    # The instrument writes it nowhere in the export — it is entered in the
    # PSIP UI — so without it here nothing downstream can convert impedance to
    # conductivity, and σ′/σ″ simply cannot be computed for the run.
    geometric_factor_cm: Optional[float] = None
    kind: Optional[DatasetKind] = None
    # Monitoring sheets only.
    time_column: Optional[str] = None
    units: Dict[str, str] = Field(default_factory=dict)
    uploaded_by: Optional[str] = None


class RunRecord(BaseModel):
    """One row of the sip_runs table: everything known about one uploaded file.

    Flat by design — this is written as Parquet and read by Athena as well as
    by the characterization tools, so nested structures are carried as JSON
    strings rather than as struct columns.
    """

    run_id: str
    series: str
    kind: DatasetKind
    format: SourceFormat
    etl_version: str = ETL_VERSION
    ingested_at: datetime

    # Where this run's measurements live. The reader follows this key rather
    # than reconstructing a path, so the layout can change without breaking it.
    part_key: str

    # Provenance of the file itself.
    original_filename: str
    raw_uri: str
    sha256: str

    # Provenance of the measurement.
    measured_at: Optional[datetime] = None
    instrument_name: str = ""
    instrument_version: str = ""
    instrument_instance: str = ""
    operator: str = ""
    column_id: str = ""
    condition: str = ""
    # Which repeat of this condition the file is, read from the filename's
    # trailing _<n>. None when the name carries no replicate index.
    replicate: Optional[int] = None
    user_comment: str = ""

    # Cell constant k (cm) for this column, from the upload form. None means it
    # was never supplied: readers must then report impedance only, rather than
    # assuming a value.
    geometric_factor_cm: Optional[float] = None

    # Values derived from the filename or column names rather than read from
    # the file or confirmed by the user. A reader must be able to tell a
    # measured fact from an assumed one.
    inferred_fields: str = "[]"  # JSON array

    # Coverage.
    n_rows: int = 0
    loop_ids: str = "[]"  # JSON array
    n_frequencies: int = 0
    freq_min_hz: float = 0.0
    freq_max_hz: float = 0.0

    # Acquisition settings, JSON. Not assumed constant across a series: a
    # change mid-series is exactly the kind of thing that explains a drift.
    conditions: str = "{}"

    # Monitoring only.
    variables: str = "[]"  # JSON array of {name, unit, n_points, min, max}
    time_column: str = ""
    time_basis: str = ""

    # QC, inline rather than in a separate object per run.
    n_input_rows: int = 0
    n_excluded_rows: int = 0
    exclusions: str = "[]"  # JSON array, capped at MAX_EXCLUSIONS_RECORDED
    exclusions_truncated: bool = False
    warnings: str = "[]"  # JSON array


class IngestError(RuntimeError):
    """Raised when a file cannot be ingested. The message reaches the DLQ."""
