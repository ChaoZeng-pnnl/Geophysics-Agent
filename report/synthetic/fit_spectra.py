#!/usr/bin/env python3
"""Fit every synthetic spectrum with the registered characterization tool.

Run from Characterization-tool/ with its venv after make_synthetic.py. Uses
fit_sigma_imag_spectrum_tool and seigel_chargeability -- exactly what the agent's
fit_sigma_imag_series applies to each stage -- and writes out/fits.json.
"""
import collections
import csv
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
from tools.sigma_imag_fitting import fit_sigma_imag_spectrum_tool, seigel_chargeability  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"


def main() -> int:
    spectra = collections.defaultdict(list)
    sigma0 = {}
    with open(OUT / "spectra.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            key = (r["scenario"], r["variant"], int(r["replicate"]), r["stage"])
            spectra[key].append((float(r["frequency_hz"]), float(r["sigma_imag_us_cm"])))
            sigma0[key] = float(r["sigma_real_level_us_cm"])
    fits = []
    for key, pts in sorted(spectra.items()):
        f, s = zip(*sorted(pts))
        fit = fit_sigma_imag_spectrum_tool(list(f), list(s))
        m, m_std = seigel_chargeability(fit.d_sigma, fit.d_sigma_std, sigma0[key])
        fits.append({"scenario": key[0], "variant": key[1], "replicate": key[2], "stage": key[3],
                     "m": m, "m_std": m_std, "tau_s": fit.tau_s, "tau_s_std": fit.tau_s_std,
                     "tau_is_identifiable": fit.tau_is_identifiable, "c": fit.c, "d_sigma": fit.d_sigma,
                     "sigma_real_level_us_cm": sigma0[key], "n_terms": fit.n_terms,
                     "delta_bic_two_terms": fit.delta_bic_two_terms})
    (OUT / "fits.json").write_text(json.dumps(fits, indent=1))
    print(f"fitted {len(fits)} spectra")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
