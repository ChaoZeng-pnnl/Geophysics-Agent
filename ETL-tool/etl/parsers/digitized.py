"""Parsers for data digitized from published figures.

A digitized dataset is not an instrument export and must not be stored as one.
Two things make it different, and both are kept rather than flattened away:

  - Every point carries how it was recovered.  A marker read by colour centroid
    from 130 clean pixels and one placed by hand over an occluded, merged marker
    are not the same measurement, and the file says which is which.  Dropping
    that column would make the uncertain points indistinguishable from the good
    ones at exactly the moment someone fits them.
  - The axis is whatever the figure used.  An effluent curve plotted against
    pore volumes has no timestamps, and inventing them requires a flow rate the
    figure does not carry.  The x axis is stored under its own name instead.

Two shapes are recognised:

  SIP spectra   series/pair, stage, frequency, imaginary conductivity, and the
                real-conductivity level the figure labelled the stage with.
  x-y series    series, an x column, and a value: effluent chemistry, recovery
                curves, anything plotted against one axis.
"""
from __future__ import annotations

import io
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd

from etl.schema import IngestError

# Header spellings accepted for each role, normalised (lowercase, no separators).
_SERIES_KEYS = ("series", "pair", "column", "column_id", "sample")
_STAGE_KEYS = ("stage", "timepoint", "time_point", "label", "step")
_FREQ_KEYS = ("frequencyhz", "freqhz", "frequency", "freq")
_SIGMA_IMAG_KEYS = ("sigmaimaguscm", "sigmaimag", "sigmaimaginary", "sigma2", "imagconductivity")
_SIGMA_REAL_KEYS = ("sigmarealleveluscm", "sigmareallevelsm", "sigmareallevel",
                    "sigmarealuscm", "sigmareal", "sigma1")
_X_KEYS = ("porevolumes", "porevolume", "pv", "x", "time", "timedays", "days", "depth")
_VALUE_KEYS = ("value", "y", "measurement", "concentration")
_METHOD_KEYS = ("method", "digitizationmethod", "extraction")
_MARKER_KEYS = ("markerpixels", "markerpx", "npixels")


def _norm(name: str) -> str:
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _find(columns: Dict[str, str], keys: Tuple[str, ...]) -> Optional[str]:
    for key in keys:
        if key in columns:
            return columns[key]
    return None


def read_table(raw: bytes, filename: str) -> pd.DataFrame:
    try:
        df = pd.read_csv(io.BytesIO(raw))
    except Exception as exc:  # pandas raises a family of unrelated errors here
        raise IngestError(f"{filename!r} could not be read as CSV: {exc}") from exc
    if df.empty:
        raise IngestError(f"{filename!r} has no rows.")
    return df


def looks_like_sip_spectra(df: pd.DataFrame) -> bool:
    cols = {_norm(c): c for c in df.columns}
    return _find(cols, _FREQ_KEYS) is not None and _find(cols, _SIGMA_IMAG_KEYS) is not None


def looks_like_xy_series(df: pd.DataFrame) -> bool:
    cols = {_norm(c): c for c in df.columns}
    return (
        _find(cols, _SERIES_KEYS) is not None
        and _find(cols, _X_KEYS) is not None
        and _find(cols, _VALUE_KEYS) is not None
    )


def _provenance(df: pd.DataFrame, cols: Dict[str, str], out: pd.DataFrame) -> List[str]:
    """Attach digitization provenance and report what it says."""
    warnings: List[str] = []
    method_col = _find(cols, _METHOD_KEYS)
    marker_col = _find(cols, _MARKER_KEYS)

    out["digitization_method"] = (
        df[method_col].astype(str) if method_col else "unspecified"
    )
    out["marker_pixels"] = (
        pd.to_numeric(df[marker_col], errors="coerce") if marker_col else np.nan
    )

    if method_col:
        counts = out["digitization_method"].value_counts().to_dict()
        uncertain = sum(n for m, n in counts.items() if "manual" in m or "occluded" in m)
        if uncertain:
            warnings.append(
                f"{uncertain} of {len(out)} points were placed by hand over occluded or "
                f"merged markers ({counts}). They are kept, and flagged, because a fit "
                f"that cannot tell them from cleanly read points understates its own error."
            )
    else:
        warnings.append(
            "No digitization-method column, so every point is recorded as "
            "'unspecified' rather than assumed to be cleanly read."
        )
    return warnings


def parse_sip_spectra(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Digitized sigma''(f) spectra -> one row per (series, stage, frequency)."""
    cols = {_norm(c): c for c in df.columns}
    freq_col = _find(cols, _FREQ_KEYS)
    imag_col = _find(cols, _SIGMA_IMAG_KEYS)
    if freq_col is None or imag_col is None:
        raise IngestError(
            "A digitized SIP file needs a frequency column and an imaginary-conductivity "
            f"column. Columns are: {', '.join(map(str, df.columns))}"
        )

    series_col = _find(cols, _SERIES_KEYS)
    stage_col = _find(cols, _STAGE_KEYS)
    real_col = _find(cols, _SIGMA_REAL_KEYS)

    out = pd.DataFrame({
        "series_key": df[series_col].astype(str) if series_col else "all",
        "stage": df[stage_col].astype(str) if stage_col else "single",
        "frequency_hz": pd.to_numeric(df[freq_col], errors="coerce"),
        "sigma_imag": pd.to_numeric(df[imag_col], errors="coerce"),
    })
    out["sigma_real_level"] = (
        pd.to_numeric(df[real_col], errors="coerce") if real_col else np.nan
    )
    warnings = _provenance(df, cols, out)

    exclusions: List[Dict[str, Any]] = []
    bad = ~np.isfinite(out["frequency_hz"]) | (out["frequency_hz"] <= 0) | ~np.isfinite(out["sigma_imag"])
    for row in out.index[bad]:
        exclusions.append({"row": int(row), "reason": "frequency or sigma_imag is not a usable number"})
    out = out[~bad]
    if out.empty:
        raise IngestError("No usable (frequency, sigma_imag) rows remained after validation.")

    out = out.sort_values(["series_key", "stage", "frequency_hz"]).reset_index(drop=True)
    stages = out.groupby(["series_key", "stage"]).size()
    info = {
        "shape": "sip_spectra",
        "n_spectra": int(len(stages)),
        "spectra": [{"series_key": a, "stage": b, "n_points": int(n)}
                    for (a, b), n in stages.items()],
        "freq_min_hz": float(out["frequency_hz"].min()),
        "freq_max_hz": float(out["frequency_hz"].max()),
        "has_sigma_real_level": bool(real_col is not None),
        "n_input_rows": int(len(df)),
        "exclusions": exclusions,
        "warnings": warnings,
    }
    return out, info


def parse_xy_series(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Digitized x-y curves -> one row per (series, x)."""
    cols = {_norm(c): c for c in df.columns}
    series_col = _find(cols, _SERIES_KEYS)
    x_col = _find(cols, _X_KEYS)
    value_col = _find(cols, _VALUE_KEYS)
    if series_col is None or x_col is None or value_col is None:
        raise IngestError(
            "A digitized x-y file needs a series column, an x column and a value column. "
            f"Columns are: {', '.join(map(str, df.columns))}"
        )

    out = pd.DataFrame({
        "series_key": df[series_col].astype(str),
        "x_name": str(x_col),
        "x_value": pd.to_numeric(df[x_col], errors="coerce"),
        "value": pd.to_numeric(df[value_col], errors="coerce"),
    })
    warnings = _provenance(df, cols, out)

    exclusions: List[Dict[str, Any]] = []
    bad = ~np.isfinite(out["x_value"]) | ~np.isfinite(out["value"])
    for row in out.index[bad]:
        exclusions.append({"row": int(row), "reason": "x or value is not a usable number"})
    out = out[~bad]
    if out.empty:
        raise IngestError("No usable (x, value) rows remained after validation.")

    out = out.sort_values(["series_key", "x_value"]).reset_index(drop=True)
    per_series = out.groupby("series_key").size()
    info = {
        "shape": "xy_series",
        "x_name": str(x_col),
        "n_series": int(len(per_series)),
        "series": [{"series_key": k, "n_points": int(n)} for k, n in per_series.items()],
        "x_min": float(out["x_value"].min()),
        "x_max": float(out["x_value"].max()),
        "n_input_rows": int(len(df)),
        "exclusions": exclusions,
        "warnings": warnings,
    }
    return out, info
