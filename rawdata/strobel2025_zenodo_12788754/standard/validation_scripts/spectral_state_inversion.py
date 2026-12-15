"""Read the surface state off every measured spectrum (section 18 diagnosis).

For each sweep, with the pair's v5 reference calibration (relaxation-time distribution) held, fit
  log Sigma_s ratio   (Sigma_s / Sigma_s,ref)
  log tau shift       (every relaxation time x s)
to the measured change Delta-sigma''(f) from the pre-injection mean (model minus its reference) in the pair's band (top, mid <= 50 Hz; bottom <= 5 Hz). sigma_0 is the measured
low-frequency sigma' of that sweep; sigma_w = F sigma_0. No transport model is involved, so the inverted
state is an independent read-out to compare with the laws v5 uses:
  Sigma_s = Sigma_s,ref (I/I_ref)^b (1 + kappa theta_Zn),  tau shift = (sigma_w / sigma_w,ref)^-q.
Variant "width": a third free scalar scales the ln-width (tests whether the distribution changes shape).

Usage: spectral_state_inversion.py <standard_dir> <out_dir>
"""
import sys, os, json
STD, OUT = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.argv = [sys.argv[0], STD, OUT]
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
import fluid_only_repeat as F
from tools.sip_column_coupling import _debye_spectrum

K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}
F_MAX = {"top": 50.0, "mid": 50.0, "bot": 5.0}
T0 = datetime(2023, 5, 8, 9, 15)
v5 = json.load(open(f"{STD}/electrical_model/sip_coupled_zn_joint_v5_spectral.json"))
out = {}
for pair in K_CM:
    cal = v5["calibration"][pair]
    rows = []
    for mp in sorted((Path(STD) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        sig = 1.0 / (K_CM[pair] / 100.0 * z) * 1e4
        t = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        rows.append((t, f, -sig * np.sin(phi), float(sig[int(np.argmin(f))] * np.cos(phi[int(np.argmin(f))]))))
    rows.sort(key=lambda r: r[0])
    f = rows[0][1]; k = f <= F_MAX[pair]; fk = f[k]
    y_pre = np.mean([r[2][k] for r in rows if r[0] < 0], axis=0)
    ref = _debye_spectrum([cal["reference_sigma0_us_cm"]], [cal["reference_fluid_conductivity_s_m"]], [cal["surface_conductance_ref_s"]],
                          [1.0], cal["median_pore_radius_m"], cal["ln_width"], cal["surface_diffusivity_m2_s"], fk)[0]
    res = {"t_h": [], "sigma0_us_cm": [], "sigma_w_ratio": [], "sigma_s_ratio": [], "tau_shift": [], "rmse": [],
           "width_variant": {"sigma_s_ratio": [], "tau_shift": [], "width_scale": [], "rmse": []}, "residual_spectra": []}
    for t, _, s2, s0 in rows:
        y = s2[k] - y_pre; sw = s0 * cal["formation_factor"] * 1e-4

        def model(x, wscale=1.0):
            return _debye_spectrum([s0], [sw], [cal["surface_conductance_ref_s"] * np.exp(x[0])], [np.exp(x[1])],
                                   cal["median_pore_radius_m"], cal["ln_width"] * wscale, cal["surface_diffusivity_m2_s"], fk)[0] - ref
        sol = least_squares(lambda x: model(x) - y, [0.0, 0.0])
        sw3 = least_squares(lambda x: model(x[:2], np.exp(x[2])) - y, [sol.x[0], sol.x[1], 0.0],
                            bounds=([-5, -6, np.log(0.3)], [5, 6, np.log(3.0)]))
        res["t_h"].append(t); res["sigma0_us_cm"].append(s0); res["sigma_w_ratio"].append(sw / cal["reference_fluid_conductivity_s_m"])
        res["sigma_s_ratio"].append(float(np.exp(sol.x[0]))); res["tau_shift"].append(float(np.exp(sol.x[1])))
        res["rmse"].append(float(np.sqrt(np.mean(sol.fun ** 2)))); res["residual_spectra"].append(sol.fun.tolist())
        wv = res["width_variant"]
        wv["sigma_s_ratio"].append(float(np.exp(sw3.x[0]))); wv["tau_shift"].append(float(np.exp(sw3.x[1])))
        wv["width_scale"].append(float(np.exp(sw3.x[2]))); wv["rmse"].append(float(np.sqrt(np.mean(sw3.fun ** 2))))
    res["frequency_hz"] = fk.tolist()
    out[pair] = res
    th = np.array(res["t_h"]); r2 = np.array(res["rmse"]); r3 = np.array(res["width_variant"]["rmse"])
    print(pair, "median per-sweep RMSE: 2 scalars %.3f, with width %.3f; saline phase (5-48 h) %.3f / %.3f" % (
        np.median(r2), np.median(r3), np.median(r2[(th > 5) & (th < 48)]), np.median(r3[(th > 5) & (th < 48)])))
json.dump(out, open(f"{OUT}/spectral_state_inversion.json", "w"), indent=1)
