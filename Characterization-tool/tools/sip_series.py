"""Series-level tools: do the whole time series in one call.

The per-run tools (run_kk_check, fit_pelton_cole_cole_model,
extract_sip_features) each answer for one measurement, so asking about an
11-run column meant 33 tool calls. The cost is not the arithmetic — a
Cole-Cole fit is well under a second — it is the model round trip in front of
every call: an observed turn spent 299 s on 18 calls, ~16 s each, and hit the
client timeout with the answer nearly finished.

These tools take the series and hand back one row per run, running the fits on
a small thread pool because they are independent and CPU-bound in numpy. A
failed run is reported in place rather than taking the batch down: one bad
spectrum in a series must not cost the other ten.
"""
from __future__ import annotations

import logging
import os
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, Callable, Dict, List, Optional

from tools.dataset_registry import list_runs
from tools.sip_features import extract_sip_features
from tools.sip_fitting import fit_pelton_cole_cole_model
from tools.sip_qc import run_kk_check

logger = logging.getLogger(__name__)

# Each worker holds a spectrum and a least-squares problem; the box is small and
# the work is numpy-bound, so a wide pool buys nothing and costs memory.
_MAX_WORKERS = int(os.getenv("SIP_SERIES_MAX_WORKERS", "4"))

# A guard, not a limit anyone should hit: a series is tens of runs, and a
# thousand would mean the caller meant something else.
_MAX_RUNS = 200


def _run_ids(series: str, run_ids: Optional[List[str]]) -> List[str]:
    """Resolve which runs to process, oldest first, and fail loudly if none."""
    known = [str(r["run_id"]) for r in list_runs(series=series)]
    if not known:
        raise ValueError(
            f"Series '{series}' has no runs. Use characterization__list_datasets "
            "to see what has been ingested."
        )
    if run_ids is None:
        selected = known
    else:
        missing = [r for r in run_ids if r not in known]
        if missing:
            raise ValueError(
                f"Series '{series}' has no run(s) {', '.join(missing)}. "
                f"Known runs: {', '.join(known)}"
            )
        selected = [r for r in known if r in run_ids]  # keep chronological order
    if len(selected) > _MAX_RUNS:
        raise ValueError(
            f"{len(selected)} runs requested; this tool handles at most {_MAX_RUNS}. "
            "Narrow the selection with run_ids."
        )
    return selected


def _fan_out(series: str, runs: List[str], work: Callable[[str], Any]) -> List[Dict[str, Any]]:
    """Run *work* for every run id, keeping order and isolating failures."""
    def one(run_id: str) -> Dict[str, Any]:
        try:
            result = work(run_id)
            payload = result.model_dump() if hasattr(result, "model_dump") else result
            return {"run_id": run_id, "ok": True, "result": payload}
        except Exception as exc:
            # A spectrum that cannot be fitted is a finding about that run, not
            # a reason to lose the rest of the series.
            logger.warning("%s: run %s failed: %s", series, run_id, exc)
            return {"run_id": run_id, "ok": False, "error": f"{type(exc).__name__}: {exc}"}

    with ThreadPoolExecutor(max_workers=min(_MAX_WORKERS, len(runs))) as pool:
        return list(pool.map(one, runs))


def _summarise(series: str, rows: List[Dict[str, Any]], what: str) -> Dict[str, Any]:
    failed = [r for r in rows if not r["ok"]]
    return {
        "series": series,
        "operation": what,
        "n_runs": len(rows),
        "n_failed": len(failed),
        "failed_run_ids": [r["run_id"] for r in failed],
        "runs": rows,
    }


def qc_series(
    series: Annotated[str, "Series to check, e.g. 'col11_10mMNaCl'"],
    run_ids: Annotated[
        Optional[List[str]],
        "Specific runs to check. Omit for every run in the series, oldest first.",
    ] = None,
    loop_id: Annotated[
        Optional[int], "Loop number. Omit to use the mean spectrum of each run."
    ] = None,
) -> Dict[str, Any]:
    """Run the Kramers-Kronig check on every run of a series in one call.

    Returns one entry per run with the KK result, plus which runs failed. Prefer
    this over calling characterization__run_kk_check once per run.
    """
    runs = _run_ids(series, run_ids)
    rows = _fan_out(series, runs, lambda rid: run_kk_check(series=series, run_id=rid, loop_id=loop_id))
    return _summarise(series, rows, "kramers_kronig")


def fit_series(
    series: Annotated[str, "Series to fit, e.g. 'col11_10mMNaCl'"],
    run_ids: Annotated[
        Optional[List[str]],
        "Specific runs to fit. Omit for every run in the series, oldest first.",
    ] = None,
    n_elements: Annotated[int, "Number of Cole-Cole terms (1-4)"] = 1,
    apply_kk_first: Annotated[bool, "Trim to the KK-valid window before fitting."] = True,
    geometric_factor_cm: Annotated[
        Optional[float],
        "Cell constant k in cm (2.85 for the PNNL columns). Omit to use the value "
        "recorded for each run at upload.",
    ] = None,
    loop_id: Annotated[
        Optional[int], "Loop number. Omit to use the mean spectrum of each run."
    ] = None,
) -> Dict[str, Any]:
    """Fit a Pelton Cole-Cole model to every run of a series in one call.

    Each entry carries that run's tau, m and c with their standard errors, so a
    time series can be assembled without a tool call per run. Prefer this over
    calling characterization__fit_pelton_cole_cole_model once per run.
    """
    runs = _run_ids(series, run_ids)
    rows = _fan_out(
        series,
        runs,
        lambda rid: fit_pelton_cole_cole_model(
            series=series,
            run_id=rid,
            n_elements=n_elements,
            apply_kk_first=apply_kk_first,
            geometric_factor_cm=geometric_factor_cm,
            loop_id=loop_id,
        ),
    )
    return _summarise(series, rows, "pelton_cole_cole_fit")


def features_series(
    series: Annotated[str, "Series to summarise, e.g. 'col11_10mMNaCl'"],
    run_ids: Annotated[
        Optional[List[str]],
        "Specific runs. Omit for every run in the series, oldest first.",
    ] = None,
    geometric_factor_cm: Annotated[
        Optional[float],
        "Cell constant k in cm. Omit to use the value recorded for each run at upload.",
    ] = None,
    loop_id: Annotated[
        Optional[int], "Loop number. Omit to use the mean spectrum of each run."
    ] = None,
) -> Dict[str, Any]:
    """Extract the scalar spectral features of every run of a series in one call.

    Phase peak, phase at 1 Hz and — when a cell constant is known — the real and
    imaginary conductivity summaries, one entry per run. Prefer this over
    calling characterization__extract_sip_features once per run.
    """
    runs = _run_ids(series, run_ids)
    rows = _fan_out(
        series,
        runs,
        lambda rid: extract_sip_features(
            series=series,
            run_id=rid,
            geometric_factor_cm=geometric_factor_cm,
            loop_id=loop_id,
        ),
    )
    return _summarise(series, rows, "spectral_features")
