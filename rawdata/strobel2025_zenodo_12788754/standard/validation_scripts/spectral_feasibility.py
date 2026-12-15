"""Feasibility check for a spectral pore-scale model (section 16). Not a prediction: per time snapshot,
two scalars (Sigma_s ratio and a tau shift) are fitted to the measured change spectrum.

Model: sigma''(f) = Im[ sigma0 + sigma0 * sum_i w_i m_i/(1-m_i) * x_i/(1+x_i) ], x_i = i 2 pi f tau_i,
tau_i = s * r_i^2 / (2 D_eff), m_i = Sigma_s / (sigma_w r_i / 3 + Sigma_s), lognormal r (mean, ln-width).
Step 1: mean r, ln-width, Sigma_s from the pre-injection spectrum (0.1-50 Hz) only.
Step 2: at 10, 30, 80 h, sigma_0 from the measured value, sigma_w = F sigma_0; fit Sigma_s and s.
Usage: spectral_feasibility.py <standard_dir>   (needs electrical_model/robustness/spectrum_compare.json)
"""
import sys, json
import numpy as np
from scipy.optimize import least_squares
STD = sys.argv[1]
j = json.load(open(f"{STD}/electrical_model/robustness/spectrum_compare.json"))
FF, D, F_MAX = 2.33, 1.3e-9, 50.0
SIGMA0 = {"top": {"pre": 348.0, "10 h (Zn arriving at top)": 844.0, "30 h (plateau)": 820.0, "80 h (after flush)": 299.0},
          "mid": {"pre": 347.0, "10 h (Zn arriving at top)": 853.0, "30 h (plateau)": 870.0, "80 h (after flush)": 295.0}}


def spec(f, s0, sw, ss, mr, sl, shift=1.0, n=200):
    r = np.exp(np.linspace(np.log(mr) - 3 * sl, np.log(mr) + 3 * sl, n))
    w = np.exp(-0.5 * ((np.log(r) - np.log(mr)) / sl) ** 2); w /= w.sum()
    m = ss / (sw * r / 3 + ss); tau = shift * r ** 2 / (2 * D); x = 1j * 2 * np.pi * f[:, None] * tau[None, :]
    return np.imag(s0 + s0 * np.sum(w * m / (1 - m) * x / (1 + x), axis=1))


out = {}
for pair in ("top", "mid"):
    f = np.array(j[pair]["frequency_hz"]); k = f <= F_MAX; fk = f[k]
    pre = np.array(j[pair]["before injection"]["measured"])[k]
    s0 = SIGMA0[pair]["pre"]; sw = s0 * FF * 1e-4
    res = {}
    for lab, bnd in (("narrow_width_0.3", (0.29, 0.31)), ("free_width", (0.05, 4.0))):
        x = least_squares(lambda x: (spec(fk, s0, sw, np.exp(x[0]), np.exp(x[1]), x[2]) - pre) / pre,
                          [np.log(1e-9), np.log(2e-5), np.mean(bnd)], bounds=([-40, -16, bnd[0]], [-5, -4, bnd[1]])).x
        res[lab] = {"mean_r_m": float(np.exp(x[1])), "ln_width": float(x[2]), "sigma_s": float(np.exp(x[0])),
                    "pre_rmse_uS_cm": float(np.sqrt(np.mean((spec(fk, s0, sw, np.exp(x[0]), np.exp(x[1]), x[2]) - pre) ** 2)))}
    x = [np.log(res["free_width"]["sigma_s"]), np.log(res["free_width"]["mean_r_m"]), res["free_width"]["ln_width"]]
    base = spec(fk, s0, sw, np.exp(x[0]), np.exp(x[1]), x[2])
    snaps = {}
    for lab in ("10 h (Zn arriving at top)", "30 h (plateau)", "80 h (after flush)"):
        obs = np.array(j[pair][lab]["measured"])[k] - pre
        swp = SIGMA0[pair][lab] * FF * 1e-4
        r2 = lambda y: spec(fk, SIGMA0[pair][lab], swp, np.exp(y[0]), np.exp(x[1]), x[2], np.exp(y[1])) - base - obs
        y = least_squares(r2, [x[0], 0.0]).x
        ag = np.array(j[pair][lab]["agent_v3"])[k] - np.array(j[pair]["before injection"]["agent_v3"])[k]
        snaps[lab] = {"rmse_uS_cm": float(np.sqrt(np.mean(r2(y) ** 2))), "agent_v3_rmse_uS_cm": float(np.sqrt(np.mean((ag - obs) ** 2))),
                      "sigma_s_ratio": float(np.exp(y[0] - x[0])), "tau_shift": float(np.exp(y[1])),
                      "implied_q": float(-y[1] / np.log(swp / sw))}
    out[pair] = {"reference": res, "snapshots": snaps}
json.dump(out, open(f"{STD}/electrical_model/robustness/spectral_feasibility.json", "w"), indent=1)
print(json.dumps(out, indent=1))
