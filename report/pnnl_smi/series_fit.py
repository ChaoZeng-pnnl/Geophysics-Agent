#!/usr/bin/env python3
"""Fit every Fig 3.48 stage with the registered series tool and keep its output.

Run from Characterization-tool/ with its venv and SIP_PROCESSED_URI pointing at a
store holding the `smi_layered_column` series (ingested from
out/fig3_48_spectra.csv). Writes out/fig3_48_series_fit.json, the input to
evaluate.py, so the Modeling-side evaluation needs no Characterization imports.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

from tools.sigma_imag_fitting import fit_sigma_imag_series_tool  # noqa: E402

OUT = Path(os.environ.get("SMI_OUT", Path(__file__).resolve().parent / "out"))

if __name__ == "__main__":
    if not os.environ.get("SIP_PROCESSED_URI"):
        raise SystemExit("SIP_PROCESSED_URI is not set")
    fit = fit_sigma_imag_series_tool("smi_layered_column").model_dump()
    (OUT / "fig3_48_series_fit.json").write_text(json.dumps(fit, indent=1, default=str))
    for s in sorted(fit["stages"], key=lambda s: float(s["stage"][3:])):
        print(f"{s['stage']:6s} m {s['chargeability']:.4f} +/- {s['chargeability_std']:.4f}  "
              f"tau {s['tau_s']:.3g} s ({'resolved' if s['tau_is_identifiable'] else 'unresolved'})  "
              f"c {s['c']:.2f}  sigma' {s['sigma_real_level']:.1f}")
