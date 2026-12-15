"""Fluid-only test, version 2 (ZnBr2 OM01, top and mid pairs).

Changes from fluid_only_repeat.py:
 1. Fluid at the electrodes, not at the outlet. The agent's transport model (its own independent
    ZnBr2 fit) gives Br, Me (= Ca + Mg) and Zn at each electrode-pair centre at every sweep time.
    Fluid conductivity there comes from an EC-composition relation calibrated on the 32 outflow
    samples: EC = e0 + e_Br*Br + e_M*(Me + Zn), Zn taken with the divalent coefficient. Ionic
    strength = I0 + 0.5*(dBr + 4 dMe + 4 dZn), with I0 the first run's pre-injection value.
    Every sweep becomes a stage.
 2. Surface-salinity exponent b fitted with the agent's fit_surface_salinity_exponent on the
    pre-injection reference plus the first front (0-13 h), where the salinity steps up within hours.
    Alternative calibration window 0-48 h reported as a sensitivity.
 3. Fluid error from data: the EC relation applied to the transport model's outflow, against the
    measured outflow EC. Its residual standard deviation is the fluid error used for every stage.

Chargeability: Seigel m per sweep (agent's sigma'' fit), error = per-sweep repeatability measured on
the pre-injection sweeps. Reference stage = mean of the pre-injection sweeps.

Usage: fluid_only_v2.py <standard_dir> <out_dir>
"""
import sys, os, json
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import joint_fit as J                      # transport set-up for the three experiments
import fluid_only_repeat as F              # sigma_0 per sweep from the run files
from tools.fluid_correction import fluid_only_chargeability, fit_surface_salinity_exponent

X = {"top": 0.0595, "mid": 0.0915}
SIP_T0_OFFSET_S = 4 * 60                   # SIP time zero 09:15, injection start 09:11
I0 = 0.019314887828353448                  # pre-injection ionic strength (first run, outflow ions)
PORE_R, POROSITY = 1e-4, 0.604             # porosity measured on OM01
CAL_WINDOWS = {"first_front_0_13h": (0.0, 13.0), "injection_0_48h": (0.0, 47.9)}
PRIMARY = "first_front_0_13h"

# ---- 3. EC relation and empirical fluid error ----
out = pd.read_csv(f"{STD_DIR}/ZnBr2_OM01/20230508_OM01_ZnBr2-outflow.csv", parse_dates=["timestamp", "sampling_stop"])
out["Me"] = out["Ca_mmol_L"] + out["Mg_mmol_L"]
A = np.column_stack([np.ones(len(out)), out["Br_mmol_L"], out["Me"]])
coef, *_ = np.linalg.lstsq(A, out["EC_uS_cm"].to_numpy(float), rcond=None)
ec_rel_resid = out["EC_uS_cm"].to_numpy() - A @ coef

cfg = J.EXPS["ZnBr2"]
p = json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"]
mid_t = ((out["timestamp"] + (out["sampling_stop"] - out["timestamp"]) / 2) - pd.Timestamp("2023-05-08 09:11")).dt.total_seconds().to_numpy()
r_out = J.simulate_cation_exchange(J.build(cfg, p, list(mid_t)))
ec_model_out = coef[0] + coef[1] * np.array(r_out.outflow_mmol_l["Br"]) + coef[2] * (
    np.array(r_out.outflow_mmol_l["Me"]) + np.array(r_out.outflow_mmol_l["Zn"]))
ec_err = out["EC_uS_cm"].to_numpy() - ec_model_out
fluid_err_uS_cm = float(np.sqrt(np.mean(ec_err ** 2)))
fluid_err_sm = fluid_err_uS_cm * 1e-4

summary = {"ec_relation_uS_cm": {"e0": coef[0], "e_Br_per_mmolL": coef[1], "e_divalent_per_mmolL": coef[2]},
           "ec_relation_residual_rmse_uS_cm": float(np.sqrt(np.mean(ec_rel_resid ** 2))),
           "fluid_error_uS_cm (EC relation on transport outflow vs measured EC)": fluid_err_uS_cm,
           "fluid_error_relative_to_EC_range": [fluid_err_uS_cm / 1924, fluid_err_uS_cm / 728],
           "porosity": POROSITY, "pore_radius_m": PORE_R, "pairs": {}}

all_points = []
for pair, x in X.items():
    # ---- chargeability per sweep ----
    fit = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
    s0 = F.sigma0_series(pair)
    fit["m"] = fit["d_sigma_uS_cm"] / (s0["sigma0_uS_cm"].to_numpy() + fit["d_sigma_uS_cm"])
    fit = fit[fit["peak_in_band"].astype(bool) & np.isfinite(fit["m"])].reset_index(drop=True)
    pre = fit[fit["t_h"] < 0]
    noise = float(pre["m"].std(ddof=1))
    post = fit[fit["t_h"] >= 0].reset_index(drop=True)

    # ---- 1. fluid at the electrode, every sweep ----
    t_s = np.maximum(post["t_h"].to_numpy() * 3600 + SIP_T0_OFFSET_S, 1.0)
    r = J.simulate_cation_exchange(J.build(cfg, p, list(t_s)).model_copy(update={"observation_positions_m": [x]}))
    order = np.argsort(t_s)
    inv = np.empty_like(order); inv[order] = np.arange(len(order))   # tool returns sorted times
    br = np.array(r.aqueous_at_positions_mmol_l["Br"][0])[inv]
    me = np.array(r.aqueous_at_positions_mmol_l["Me"][0])[inv]
    zn = np.array(r.aqueous_at_positions_mmol_l["Zn"][0])[inv]
    init = cfg["init"]
    ec = coef[0] + coef[1] * br + coef[2] * (me + zn)
    ec0 = coef[0] + coef[1] * init["Br"] + coef[2] * (init["Me"] + init["Zn"])
    ion = I0 + 0.5 * ((br - init["Br"]) + 4 * (me - init["Me"]) + 4 * (zn - init["Zn"])) / 1000.0

    labels = ["pre-injection mean"] + [f"t={t:.2f}h" for t in post["t_h"]]
    t_h = np.concatenate([[float(pre["t_h"].mean())], post["t_h"].to_numpy()])
    fluid = np.concatenate([[ec0], ec]) * 1e-4
    I = np.concatenate([[I0], ion])
    m = np.concatenate([[float(pre["m"].mean())], post["m"].to_numpy()])
    m_std = np.concatenate([[noise / np.sqrt(len(pre))], np.full(len(post), noise)])
    fstd = [fluid_err_sm] * len(labels)

    pair_out = {"m_noise_per_sweep": noise, "n_pre_sweeps": int(len(pre)), "n_stages": len(labels), "calibrations": {}}
    for cal_name, (a, b) in CAL_WINDOWS.items():
        cal = [labels[0]] + [l for l, t in zip(labels[1:], t_h[1:]) if a <= t <= b]
        ex = fit_surface_salinity_exponent(labels=labels, fluid_conductivity_sm=list(fluid), ionic_strength_mol_l=list(I),
                                           observed_chargeability=list(m), observed_chargeability_std=list(m_std),
                                           calibration_labels=cal, mean_pore_radius_m=PORE_R, porosity=POROSITY)
        res = fluid_only_chargeability(labels=labels, fluid_conductivity_sm=list(fluid), ionic_strength_mol_l=list(I),
                                       observed_chargeability=list(m), observed_chargeability_std=list(m_std),
                                       mean_pore_radius_m=PORE_R, porosity=POROSITY,
                                       surface_salinity_exponent=ex.exponent, surface_salinity_exponent_std=ex.exponent_std or 0.0,
                                       exponent_calibration_labels=cal, fluid_conductivity_std_sm=fstd)
        pts = pd.DataFrame([q.model_dump() for q in res.points]); pts["t_h"] = t_h
        pts["pair"] = pair; pts["calibration"] = cal_name
        test = pts[~pts["used_for_exponent_fit"] & (pts.index > 0)]
        def frac_beyond(mask):
            s = test.loc[mask, "residual_sigma_fitted"].abs()
            return {"n": int(len(s)), "beyond_2sigma": int((s > 2).sum()), "median_abs_sigma": float(s.median()) if len(s) else None}
        pair_out["calibrations"][cal_name] = {
            "exponent_b": ex.exponent, "exponent_std": ex.exponent_std, "physically_plausible": ex.physically_plausible,
            "n_calibration_stages": len(cal), "verdict": res.verdict, "verdict_fitted_exponent": res.verdict_fitted_exponent,
            "tests_front1_after_cal": frac_beyond((test["t_h"] > b) & (test["t_h"] <= 13.0)) if b < 13 else None,
            "tests_plateau_13_48h": frac_beyond((test["t_h"] > max(b, 13.0)) & (test["t_h"] <= 47.9)),
            "tests_front2_48_61h": frac_beyond((test["t_h"] > 47.9) & (test["t_h"] <= 61.0)),
            "tests_after_61h": frac_beyond(test["t_h"] > 61.0),
            "median_residual_after_61h_sigma": float(test.loc[test["t_h"] > 61.0, "residual_sigma_fitted"].median()),
            "median_rel_misfit_after_61h": float(((test["observed_chargeability"] - test["predicted_fitted_exponent"]) /
                                                  test["predicted_fitted_exponent"])[test["t_h"] > 61.0].median()),
            "interpretation": ex.interpretation}
        all_points.append(pts)
    summary["pairs"][pair] = pair_out

pd.concat(all_points).to_csv(f"{OUT_DIR}/fluid_only_v2_points.csv", index=False)
json.dump(summary, open(f"{OUT_DIR}/fluid_only_v2_summary.json", "w"), indent=1, default=float)
print(json.dumps(summary, indent=1, default=float))
