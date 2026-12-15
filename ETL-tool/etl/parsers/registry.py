"""Decide what an uploaded file is, before anything tries to parse it.

Detection is by content first, extension second: a PSIP export announces
itself in its first lines, and a file that claims to be one but is not should
fail here rather than halfway through a parse.
"""
from __future__ import annotations

from typing import Tuple

from etl.schema import DatasetKind, IngestError, SourceFormat

_PSIP_MARKERS = ("OE PSIP Measurement", "PSIP_Version", "***End_Of_Header***")


def detect(filename: str, raw: bytes) -> Tuple[DatasetKind, SourceFormat]:
    """Return the (kind, format) of an uploaded file, or raise IngestError.

    Unknown input is refused by name: a wrong guess here writes a plausible
    but meaningless dataset into storage, which is worse than a rejected
    upload.
    """
    lowered = filename.lower()
    head = raw[:4096].decode("utf-8", errors="replace")

    if any(marker in head for marker in _PSIP_MARKERS):
        if not lowered.endswith(".csv"):
            raise IngestError(
                f"{filename!r} looks like an O&E PSIP export but does not have a .csv extension."
            )
        return "sip_sweep", "oe_psip_csv"

    # Digitized CSVs are recognised by their columns, before the generic
    # table fallback claims them as a monitoring sheet. Both arrive long
    # rather than wide, so the monitoring parser would reject them anyway --
    # but with a message about a missing time column, which is not the point.
    if lowered.endswith(".csv"):
        from etl.parsers import digitized

        try:
            frame = digitized.read_table(raw, filename)
        except IngestError:
            frame = None
        if frame is not None:
            if digitized.looks_like_sip_spectra(frame):
                return "sip_spectrum", "digitized_sip_csv"
            if digitized.looks_like_xy_series(frame):
                return "digitized_series", "digitized_series_csv"

    if lowered.endswith((".xlsx", ".xls")):
        return "monitoring", "table_xlsx"

    if lowered.endswith(".csv"):
        return "monitoring", "table_csv"

    raise IngestError(
        f"Unsupported file {filename!r}. Ingest accepts O&E PSIP CSV exports, "
        "and CSV or Excel monitoring sheets."
    )
