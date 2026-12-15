"""Resolving the cell constant that turns impedance into conductivity.

The instrument's own convention is ρ = k·R with k in cm (2.85 cm for the PNNL
columns, entered in the PSIP UI and *not* written into the export). Everything
downstream of this module works in K = 1/k [cm⁻¹], because conductivity is
σ = K·(1/Z). The two differ by a reciprocal, so a caller who passes 2.85 where
0.351 was meant is wrong by k² — a factor of 8 for these columns, silently and
in the plausible direction. That is the mistake this module exists to prevent:
callers state k the way the instrument states it, and the conversion happens in
exactly one place.
"""
from __future__ import annotations

import math
from typing import Any, Dict, Optional, Tuple

# Cell constants outside this range are not column geometry; they are a unit
# error. A 2.85 cm column and a 0.05 cm micro-cell both sit comfortably inside.
_MIN_K_CM = 1e-3
_MAX_K_CM = 1e3


def _validate(value: float, name: str, low: float, high: float) -> float:
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise ValueError(f"{name} must be a finite positive number, got {value!r}")
    if not low <= number <= high:
        raise ValueError(
            f"{name}={number:g} is outside the plausible range [{low:g}, {high:g}]. "
            "Check the units: k is the cell constant in cm (ρ = k·R; 2.85 cm for "
            "the PNNL columns), while K is its reciprocal in cm⁻¹."
        )
    return number


def resolve_geometric_factor(
    run: Optional[Dict[str, Any]] = None,
    geometric_factor_cm: Optional[float] = None,
    geometric_factor_cm_inv: Optional[float] = None,
) -> Tuple[Optional[float], Dict[str, Any]]:
    """Return ``(K_cm_inv, provenance)`` for one measurement.

    Precedence: an explicitly supplied k (or K) wins over the value stored with
    the run at ingest. Returns ``(None, ...)`` when no cell constant is known —
    the caller must then report impedance only, never assume a value.
    """
    provenance: Dict[str, Any] = {
        "geometric_factor_cm": None,
        "geometric_factor_cm_inv": None,
        "source": "not available",
        "warnings": [],
    }

    if geometric_factor_cm is not None and geometric_factor_cm_inv is not None:
        k = _validate(geometric_factor_cm, "geometric_factor_cm", _MIN_K_CM, _MAX_K_CM)
        k_inv = _validate(
            geometric_factor_cm_inv, "geometric_factor_cm_inv", 1 / _MAX_K_CM, 1 / _MIN_K_CM
        )
        if not math.isclose(k_inv, 1 / k, rel_tol=1e-6):
            raise ValueError(
                f"geometric_factor_cm={k:g} and geometric_factor_cm_inv={k_inv:g} "
                f"disagree: they must be reciprocals (1/{k:g} = {1 / k:g}). Pass one."
            )

    if geometric_factor_cm is not None:
        k = _validate(geometric_factor_cm, "geometric_factor_cm", _MIN_K_CM, _MAX_K_CM)
        source = "supplied as k in cm"
    elif geometric_factor_cm_inv is not None:
        k_inv = _validate(
            geometric_factor_cm_inv, "geometric_factor_cm_inv", 1 / _MAX_K_CM, 1 / _MIN_K_CM
        )
        k = 1.0 / k_inv
        source = "supplied as K in cm⁻¹"
    else:
        stored = (run or {}).get("geometric_factor_cm")
        if stored is None or (isinstance(stored, float) and math.isnan(stored)):
            return None, provenance
        k = _validate(stored, "geometric_factor_cm (from the run record)", _MIN_K_CM, _MAX_K_CM)
        source = "run metadata (set at upload)"

    # A stored k that contradicts what was passed is the signature of the unit
    # mistake, so it is surfaced rather than silently overridden.
    stored = (run or {}).get("geometric_factor_cm")
    if (
        stored is not None
        and not (isinstance(stored, float) and math.isnan(stored))
        and not source.startswith("run metadata")
        and not math.isclose(float(stored), k, rel_tol=1e-3)
    ):
        provenance["warnings"].append(
            f"the supplied cell constant (k={k:g} cm) differs from the one recorded "
            f"for this run at upload (k={float(stored):g} cm); the supplied value was used"
        )

    provenance.update(
        {
            "geometric_factor_cm": k,
            "geometric_factor_cm_inv": 1.0 / k,
            "source": source,
        }
    )
    return 1.0 / k, provenance
