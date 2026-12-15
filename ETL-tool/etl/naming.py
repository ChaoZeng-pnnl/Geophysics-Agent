"""Read what the filename convention encodes.

Files arrive named like ``20240911_col32_1mMNaCl.csv``: acquisition date, then
the column that was measured, then the solution condition. That is the only
link between the separate uploads that make up a time series, so parsing it is
how a series is recognised at all.

A trailing ``_<n>`` is a replicate index, not part of the condition:
``20231120_col2_10mMNaCl_3.csv`` is the third measurement of col2 in 10 mM NaCl
that day. It is stripped from the condition and reported separately, so that
repeated measurements group into one series instead of fragmenting into one
series per replicate. A condition that genuinely ends in digits without an
underscore (``1mMNaCl``) is unaffected.

Nothing here guesses. A name that does not match reports the fields it could
not read, and the caller decides whether the sidecar supplies them instead.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

# 8 digits of date, then at least one more underscore-separated part, with an
# optional trailing _<n> replicate index. The condition is lazy so that the
# replicate group is preferred when the name ends in _<digits>.
_NAME_RE = re.compile(
    r"^(?P<date>\d{8})_(?P<column>[A-Za-z]+\d+)_(?P<condition>.+?)"
    r"(?:_(?P<replicate>\d+))?$"
)
# Fallback: a leading date and anything after it.
_DATE_ONLY_RE = re.compile(r"^(?P<date>\d{8})[_-](?P<rest>.+)$")


@dataclass
class ParsedName:
    measured_on: Optional[date] = None
    column_id: str = ""
    condition: str = ""
    replicate: Optional[int] = None
    missing: List[str] = field(default_factory=list)

    @property
    def series_key(self) -> str:
        """What groups datasets into one time series: the column and its condition.

        The date is deliberately excluded — that is what varies along the series.
        So is the replicate index, for the same reason: repeats of one condition
        belong to the same series.
        """
        if self.column_id and self.condition:
            return f"{self.column_id}_{self.condition}"
        return ""


def _parse_yyyymmdd(text: str) -> Optional[date]:
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    except ValueError:
        return None


def parse_filename(filename: str) -> ParsedName:
    """Pull date, column id and condition out of a dataset filename.

    The extension and any directory part are ignored. Fields that cannot be
    read are listed in ``missing`` rather than filled with a guess.
    """
    stem = filename.rsplit("/", 1)[-1]
    for suffix in (".csv", ".xlsx", ".xls", ".txt"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
            break

    match = _NAME_RE.match(stem)
    if match:
        measured_on = _parse_yyyymmdd(match.group("date"))
        replicate = match.group("replicate")
        parsed = ParsedName(
            measured_on=measured_on,
            column_id=match.group("column"),
            condition=match.group("condition"),
            replicate=int(replicate) if replicate is not None else None,
        )
        if measured_on is None:
            parsed.missing.append("measured_on")
        return parsed

    match = _DATE_ONLY_RE.match(stem)
    if match:
        measured_on = _parse_yyyymmdd(match.group("date"))
        parsed = ParsedName(measured_on=measured_on, condition=match.group("rest"))
        parsed.missing.append("column_id")
        if measured_on is None:
            parsed.missing.append("measured_on")
        return parsed

    return ParsedName(missing=["measured_on", "column_id", "condition"])
