"""Shared helper for saving SIP tool outputs as JSON metadata for a plotting sandbox."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np


def _to_serializable(obj: Any) -> Any:
    if isinstance(obj, np.ndarray):
        if np.iscomplexobj(obj):
            return {"real": obj.real.tolist(), "imag": obj.imag.tolist()}
        return obj.tolist()
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.floating):
        return float(obj)
    # Comparing numpy scalars yields np.bool_, which json cannot encode. QC
    # results are full of them ("passed", coverage flags), so this is not a
    # corner case — without it, saving a KK result raises.
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, complex):
        return {"real": float(obj.real), "imag": float(obj.imag)}
    if isinstance(obj, dict):
        return {k: _to_serializable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_to_serializable(v) for v in obj]
    return obj


def save_metadata(
    data: Dict[str, Any],
    source_path: Any,
    suffix: str,
    output_dir: Optional[str],
) -> Optional[str]:
    """Serialize *data* to ``{output_dir}/{source_stem}_{suffix}.json``.

    Falls back to the ``SIP_OUTPUT_DIR`` environment variable when *output_dir*
    is ``None``.  Returns the written path, or ``None`` if no directory is
    configured (saving is silently skipped).
    """
    resolved = output_dir or os.getenv("SIP_OUTPUT_DIR", "")
    if not resolved:
        return None
    out = Path(resolved)
    out.mkdir(parents=True, exist_ok=True)
    stem = Path(source_path).stem
    path = out / f"{stem}_{suffix}.json"
    with open(path, "w") as f:
        json.dump(_to_serializable(data), f)
    return str(path)
