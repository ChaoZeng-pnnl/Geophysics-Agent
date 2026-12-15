#!/usr/bin/env python3
"""A synthetic SIP column with known truth, to score the interpretation chain.

Four scenarios, seven stages each (days 0, 5, 10, 20, 30, 45, 60):

  A  fluid only     a salinity pulse (300 -> 2400 -> 400 uS/cm); surface unchanged
  B  surface only   constant fluid (300 uS/cm); surface conductance x1.6 from day 20
  C  both           the pulse of A, and the surface rise of B from day 30
  D  null, noisy    nothing changes; noise three times higher

Truth uses the physics the tools assume (estimate_sip_parameters, the same call
fluid_only_chargeability makes): Sigma_s = Sigma_s,ref (I / I_ref)^b S(t), with
b = 0.35 and S(t) the planted surface change. A stage "changed" iff S != 1.

What is deliberately NOT the fitted model -- so the test is not circular:
  * shape: sigma'' = main Cole-Cole (c = 0.35, carries the true m)
                   + a second, high-frequency relaxation peaking above the band
                     (300 Hz), swept from 0 to 1x the main term's amplitude at the
                     reference stage and scaled with sigma_0; it carries no
                     chargeability of interest -- the shape a single Cole-Cole fit
                     cannot represent (cf. figure 6a)
  * band: 0.01-100 Hz, 8 points per decade, as the digitized data
  * noise: multiplicative Gaussian, 2% (A-C) or 6% (D); 3 replicate realizations
           per stage, so between-run scatter can be compared with fit errors
  * fluid: each stage's fluid as an effluent reading with 5% error, not the truth
The matched level (0) is the control: it separates fitting bias from model mismatch.

Run with the Modeling-tool venv from Modeling-tool/. Writes out/truth.json and
out/spectra.csv (one row per scenario, variant, replicate, stage, frequency).
"""
import csv
import json
import math
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, os.getcwd())
from tools.inverse import fluid_state_from_conductivity  # noqa: E402
from tools.openpnm_tools import estimate_sip_parameters  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
SEED = 20261110

DAYS = [0, 5, 10, 20, 30, 45, 60]
R, SPREAD, POROSITY = 10e-6, 0.3, 0.35
B_TRUE = 0.35
SIGMA_S_REF, I_REF = 4e-9, 0.003          # gives m ~ 0.07 at 300 uS/cm
F = 5.0                                   # sigma_0 = sigma_w / F
C_MAIN = 0.35
HF_PEAK_HZ, HF_C = 300.0, 0.5
# Second-term amplitude as a multiple of the main relaxation's amplitude at the reference
# stage (day 0, 300 uS/cm), scaled with sigma_0 so it follows conductivity like a
# Maxwell-Wagner term. 0 is the matched control.
HF_LEVELS = {"matched": 0.0, "hf_quarter": 0.25, "hf_half": 0.5, "hf_equal": 1.0}
FREQ = 10 ** np.linspace(-2, 2, 33)
FLUID_ERROR = 0.05
N_REP = 3

PULSE = [300, 2400, 1800, 900, 600, 450, 400]
SCENARIOS = {
    "A_fluid_only":   {"fluid": PULSE, "surface": [1, 1, 1, 1, 1, 1, 1], "noise": 0.02},
    "B_surface_only": {"fluid": [300] * 7, "surface": [1, 1, 1, 1.15, 1.3, 1.45, 1.6], "noise": 0.02},
    "C_both":         {"fluid": PULSE, "surface": [1, 1, 1, 1, 1.2, 1.4, 1.6], "noise": 0.02},
    "D_null_noisy":   {"fluid": [300] * 7, "surface": [1] * 7, "noise": 0.06},
}


def cole_cole_imag(f, d_sigma, tau, c):
    wt = (2 * np.pi * f * tau) ** c
    half = c * np.pi / 2
    return d_sigma * wt * np.sin(half) / (1 + 2 * wt * np.cos(half) + wt ** 2)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(SEED)
    truth, rows = {"design": {
        "days": DAYS, "pore_radius_m": R, "spread": SPREAD, "porosity": POROSITY, "b_true": B_TRUE,
        "sigma_s_ref_s": SIGMA_S_REF, "i_ref_mol_l": I_REF, "formation_factor": F, "c_main": C_MAIN,
        "hf_peak_hz": HF_PEAK_HZ, "hf_c": HF_C, "hf_levels_of_reference_main": HF_LEVELS,
        "fluid_error": FLUID_ERROR, "replicates": N_REP, "seed": SEED}, "scenarios": {}}, []
    for name, sc in SCENARIOS.items():
        stages = []
        m_ref = None
        for day, sw_us, s_factor in zip(DAYS, sc["fluid"], sc["surface"]):
            st = fluid_state_from_conductivity(float(sw_us))
            sigma_s = SIGMA_S_REF * (st.ionic_strength_mol_l / I_REF) ** B_TRUE * s_factor
            fwd = estimate_sip_parameters(mean_pore_radius_m=R, std_pore_radius_m=R * SPREAD,
                                          fluid_conductivity_sm=st.fluid_conductivity_s_m,
                                          ionic_strength_mol_l=st.ionic_strength_mol_l,
                                          surface_conductance_s=sigma_s, porosity=POROSITY)
            m, tau = fwd.chargeability_mean, fwd.tau_peak_s
            m_ref = m if m_ref is None else m_ref                 # day 0 sets the HF scale
            sigma0 = sw_us / F                                    # uS/cm
            d_main = m * sigma0 / (1 - m)                         # so Seigel m (d, sigma0) == m
            measured_fluid = float(sw_us * (1 + FLUID_ERROR * rng.standard_normal()))
            stages.append({"stage": f"day{day}", "day": day, "fluid_true_us_cm": sw_us,
                           "fluid_measured_us_cm": measured_fluid, "fluid_std_us_cm": FLUID_ERROR * measured_fluid,
                           "ionic_strength_mol_l": st.ionic_strength_mol_l, "surface_factor": s_factor,
                           "surface_changed": s_factor != 1, "sigma_s_true_s": sigma_s, "m_true": m,
                           "tau_true_s": tau, "sigma_real_level_us_cm": sigma0, "d_sigma_main": d_main})
            for variant, level in HF_LEVELS.items():
                clean = cole_cole_imag(FREQ, d_main, tau, C_MAIN)
                if level:
                    d_hf = level * m_ref / (1 - m_ref) * sigma0
                    clean = clean + cole_cole_imag(FREQ, d_hf, 1 / (2 * np.pi * HF_PEAK_HZ), HF_C)
                for rep in range(N_REP):
                    noisy = clean * (1 + sc["noise"] * rng.standard_normal(FREQ.size))
                    rows += [[name, variant, rep, f"day{day}", float(f), float(v), sigma0]
                             for f, v in zip(FREQ, noisy)]
        truth["scenarios"][name] = {"noise": sc["noise"], "stages": stages}
        print(f"{name}: m_true " + ", ".join(f"{s['m_true']:.4f}" for s in stages)
              + f" | tau {stages[0]['tau_true_s']:.3g} s (peak {1 / (2 * math.pi * stages[0]['tau_true_s']):.2g} Hz)")
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1))
    with open(OUT / "spectra.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["scenario", "variant", "replicate", "stage", "frequency_hz", "sigma_imag_us_cm",
                    "sigma_real_level_us_cm"])
        w.writerows(rows)
    print(f"wrote {len(rows)} spectrum points")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
