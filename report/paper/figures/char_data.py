#!/usr/bin/env python3
"""Characterization-side data for the paper figures (read-only).

Run from Characterization-tool/ with its venv, SIP_PROCESSED_URI pointing at the
processed zone. Calls the registered tools only; writes out/char_data.json.
"""
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

import numpy as np  # noqa: E402

from src.drt.sigma_imag import cole_cole_sigma_imag, fit_sigma_imag_spectrum  # noqa: E402
from tools.dataset_registry import load_digitized_spectra  # noqa: E402
from tools.series_reproducibility import series_reproducibility  # noqa: E402
from tools.sigma_imag_fitting import fit_sigma_imag_series_tool  # noqa: E402
from tools.sip_loader import get_digitized_series  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
GEOMETRIC_FACTOR_CM = 2.85


def main() -> None:
    OUT.mkdir(exist_ok=True)

    series_fit = fit_sigma_imag_series_tool("apatite_column").model_dump()

    # Raw digitized points plus each stage's fitted curve, for the spectrum panels.
    table, _ = load_digitized_spectra("apatite_column")
    spectra = []
    for (key, stage), group in table.groupby(["series_key", "stage"], sort=True):
        group = group.sort_values("frequency_hz")
        f = group["frequency_hz"].to_numpy(float)
        s = group["sigma_imag"].to_numpy(float)
        fit = fit_sigma_imag_spectrum(f.tolist(), s.tolist())
        grid = np.logspace(np.log10(f.min()) - 0.5, np.log10(f.max()) + 0.5, 200)
        spectra.append({
            "series_key": str(key), "stage": str(stage),
            "frequency_hz": f.tolist(), "sigma_imag": s.tolist(),
            "curve_frequency_hz": grid.tolist(),
            # The whole fitted model, and the main relaxation alone (which carries m).
            "curve_sigma_imag": (cole_cole_sigma_imag(grid, fit.d_sigma, fit.tau_s, fit.c)
                                 + (cole_cole_sigma_imag(grid, fit.second_d_sigma, fit.second_tau_s, fit.second_c)
                                    if fit.n_terms == 2 else 0.0)).tolist(),
            "curve_main_sigma_imag": cole_cole_sigma_imag(grid, fit.d_sigma, fit.tau_s, fit.c).tolist(),
            "n_terms": fit.n_terms,
            "band_hz": list(fit.band_hz), "peak_frequency_hz": fit.peak_frequency_hz,
            "tau_is_identifiable": fit.tau_is_identifiable,
        })

    effluent = get_digitized_series("apatite_effluent")

    reproducibility = {}
    for series in ("col32_1mMNaCl", "col11_10mMNaCl"):
        r = series_reproducibility(series, geometric_factor_cm=GEOMETRIC_FACTOR_CM)
        reproducibility[series] = {
            p.parameter: {"median": p.median, "between_run_std": p.between_run_std,
                          "median_within_fit_std": p.median_within_fit_std,
                          "inflation_factor": p.inflation_factor, "values": p.values}
            for p in r.parameters
        }
        reproducibility[series]["n_runs_used"] = r.n_runs_used

    (OUT / "char_data.json").write_text(json.dumps({
        "series_fit": series_fit, "spectra": spectra,
        "effluent": effluent, "reproducibility": reproducibility,
    }, indent=1, default=str))
    print(f"wrote {OUT / 'char_data.json'}: {len(spectra)} spectra, "
          f"{series_fit['n_with_identifiable_tau']} with resolved tau")


if __name__ == "__main__":
    main()
