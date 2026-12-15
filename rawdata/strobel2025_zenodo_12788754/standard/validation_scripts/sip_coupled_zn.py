"""ZnBr2 OM01, top and mid pairs: Delta-sigma'' from the agent's mechanistic chain, vs data and paper.

Chain (all agent tools):
  simulate_cation_exchange (agent's independent ZnBr2 fit)  -> fluid, ionic strength, Zn site fraction
                                                                at each electrode, every sweep time
  calibrate_sip_reference (pre-injection tau, c, m, sigma_0) -> pore radius, Sigma_s,ref, F
  fit_sorbed_surface_sensitivity (kappa_Zn shared by both pairs; b from fluid_only_v2)
  predict_sip_from_column_state                              -> Delta-sigma''(1 Hz)
Fluid conductivity from the outflow EC relation (fluid_only_v2), anchored at the 808 uS/cm reference.
The paper's posterior Delta-sigma'' is the independent check.

Usage: sip_coupled_zn.py <standard_dir> <out_dir>
"""
import sys, os, json
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J
import fluid_only_repeat as F
from tools.sip_column_coupling import calibrate_sip_reference, fit_sorbed_surface_sensitivity, predict_sip_from_column_state

X = {"top": 0.0595, "mid": 0.0915}
PI = {"top": 0, "mid": 1}
REF_FLUID = 808.0
I0 = 0.019314887828353448
POROSITY = 0.604
T0 = datetime(2023, 5, 8, 9, 15)
v2 = json.load(open(f"{STD_DIR}/fluid_only_v2/fluid_only_v2_summary.json"))
B = {p: v2["pairs"][p]["calibrations"]["first_front_0_13h"]["exponent_b"] for p in X}
EC = v2["ec_relation_uS_cm"]
cfg = J.EXPS["ZnBr2"]
p_tr = json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"]
po = J.po
t_post_h = po["time"].values / 3600


def sigma_imag_1hz(pair):
    rows = []
    for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        t_h = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        j = int(np.argmin(np.abs(np.log(f))))
        rows.append((t_h, -(1.0 / (F.K_CM[pair] / 100.0 * z[j]) * 1e4) * np.sin(phi[j])))
    rows.sort()
    return pd.DataFrame(rows, columns=["t_h", "s2"])


series = {}
for pair in X:
    fit = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
    fit["sigma0"] = F.sigma0_series(pair)["sigma0_uS_cm"].to_numpy()
    fit["m"] = fit["d_sigma_uS_cm"] / (fit["sigma0"] + fit["d_sigma_uS_cm"])
    fit["s2"] = sigma_imag_1hz(pair)["s2"].to_numpy()
    good = fit["peak_in_band"].astype(bool) & np.isfinite(fit["m"])
    pre = fit[good & (fit["t_h"] < 0)]
    post = fit[fit["t_h"] >= 0].reset_index(drop=True)
    cal = calibrate_sip_reference(reference_tau_s=float(pre["tau_s"].median()), reference_c=float(pre["c"].median()),
                                  reference_chargeability=float(pre["m"].mean()),
                                  reference_fluid_conductivity_s_m=REF_FLUID * 1e-4, reference_ionic_strength_mol_l=I0,
                                  reference_sigma0_us_cm=float(pre["sigma0"].mean()), porosity=POROSITY)
    t_s = np.maximum(post["t_h"].to_numpy() * 3600 + 240, 1.0)
    order = np.argsort(t_s); inv = np.empty_like(order); inv[order] = np.arange(len(order))
    r = J.simulate_cation_exchange(J.build(cfg, p_tr, list(t_s)).model_copy(update={"observation_positions_m": [X[pair]]}))
    if r.solver_status != "ok":
        raise RuntimeError(r.solver_status)
    br, me, zn = (np.array(r.aqueous_at_positions_mmol_l[s][0])[inv] for s in ("Br", "Me", "Zn"))
    szn = np.array(r.sorbed_at_positions_mmol_g["Zn"][0])[inv]
    scale = REF_FLUID / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)
    fluid = np.concatenate([[REF_FLUID], (EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)) * scale]) * 1e-4
    ionic = np.concatenate([[I0], I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0])
    theta = np.concatenate([[0.0], 2 * szn / p_tr["smax"]])          # Zn share of exchange sites
    th = np.concatenate([[float(pre["t_h"].mean())], post["t_h"].to_numpy()])
    obs = np.concatenate([[float(pre["s2"].mean())], post["s2"].to_numpy()])
    series[pair] = dict(cal=cal, t=list(th * 3600), fluid=list(fluid), ionic=list(ionic), theta=theta,
                        th=th, dobs=obs - obs[0])

fitres = fit_sorbed_surface_sensitivity(
    calibrations=[series[p]["cal"] for p in X], times_s=[series[p]["t"] for p in X],
    fluid_conductivity_s_m=[series[p]["fluid"] for p in X], ionic_strength_mol_l=[series[p]["ionic"] for p in X],
    site_fraction_change=[{"Zn": list(series[p]["theta"])} for p in X],
    observed_delta_sigma_imag_us_cm=[list(series[p]["dobs"]) for p in X], salinity_exponent=[B[p] for p in X],
    species=["Zn"])

summary = {"kappa_fit": fitres.model_dump(), "b": B, "pairs": {}}
fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=True, gridspec_kw={"height_ratios": [3, 1.3]})
for col, pair in enumerate(X):
    sd = series[pair]
    pr = predict_sip_from_column_state(sd["cal"], sd["t"], sd["fluid"], sd["ionic"], {"Zn": list(sd["theta"])},
                                       fitres.sensitivity, B[pair])
    p0 = predict_sip_from_column_state(sd["cal"], sd["t"], sd["fluid"], sd["ionic"], {"Zn": list(sd["theta"])},
                                       {"Zn": 0.0}, B[pair])
    d, d0 = np.array(pr.delta_sigma_imag_us_cm), np.array(p0.delta_sigma_imag_us_cm)
    draws = po["delta_sigma"].sel(experiment=2).stack(s=("chain", "draw")).values[:, PI[pair], :]
    lo, mid, hi = np.nanpercentile(draws, [5, 50, 95], axis=1)
    dp = np.interp(sd["th"], t_post_h, mid)
    m = sd["th"] >= 0
    rm = lambda a: float(np.sqrt(np.mean((a[m] - sd["dobs"][m]) ** 2)))
    late = sd["th"] > 65
    summary["pairs"][pair] = {
        "calibration": sd["cal"].model_dump(),
        "rmse_uS_cm": {"agent_coupled": rm(d), "agent_fluid_only": rm(d0), "paper": rm(dp)},
        "agent_vs_paper_rms_uS_cm": float(np.sqrt(np.mean((d[m] - dp[m]) ** 2))),
        "after65h_mean_uS_cm": {"observed": float(sd["dobs"][late].mean()), "agent_coupled": float(d[late].mean()),
                                "paper": float(dp[late].mean())},
        "max_zn_site_fraction": float(sd["theta"].max())}
    ax = axes[0, col]
    ax.fill_between(t_post_h, lo, hi, color="#4C78A8", alpha=0.2, lw=0, label="Paper's model, 90 % band (check)")
    ax.plot(t_post_h, mid, "--", color="#4C78A8", lw=1.8, label="Paper's model, median (check)")
    ax.plot(sd["th"], sd["dobs"], ".", ms=3, color="black", label="Measured Δσ″ (1 Hz)")
    ax.plot(sd["th"], d0, ":", color="#F58518", lw=1.3, label="Agent, fluid only (κ = 0)")
    ax.plot(sd["th"], d, "-", color="#F58518", lw=2.2, label=f"Agent, fluid + Zn on sites (κ_Zn = {fitres.sensitivity['Zn']:+.2f})")
    e = summary["pairs"][pair]["rmse_uS_cm"]
    ax.text(0.98, 0.97, f"RMSE vs data (µS/cm)\nagent coupled {e['agent_coupled']:.3f}\nagent fluid only "
            f"{e['agent_fluid_only']:.3f}\npaper {e['paper']:.3f}", transform=ax.transAxes, ha="right", va="top",
            fontsize=8, bbox=dict(boxstyle="round", fc="white", ec="0.8"))
    ax.set_title(f"{pair} pair (x = {X[pair]*100:.2f} cm)", loc="left", fontsize=11)
    ax.set_ylabel("Δσ″ at 1 Hz (µS/cm)"); ax.grid(alpha=0.3); ax.set_xlim(-14, 96)
    ax = axes[1, col]
    ax.plot(sd["th"], sd["theta"], color="0.3", lw=1.5)
    ax.set_ylabel("Zn share of\nexchange sites"); ax.set_xlabel("Time since injection start (h)"); ax.grid(alpha=0.3)
h, l = axes[0, 0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=3, frameon=False, fontsize=9)
fig.suptitle("ZnBr2 on OM01: Δσ″ from the agent's mechanistic chain (transport → exchange sites → pore-scale "
             "electrical model), with the paper's model as independent check", fontsize=11)
fig.tight_layout(rect=(0, 0.07, 1, 0.96))
fig.savefig(f"{OUT_DIR}/sip_coupled_zn.png", dpi=150)
json.dump(summary, open(f"{OUT_DIR}/sip_coupled_zn.json", "w"), indent=1, default=float)
print(json.dumps({"kappa": fitres.sensitivity, "kappa_std": fitres.sensitivity_std, "at_bound": fitres.at_bound,
                  "rmse": fitres.rmse_us_cm, "rmse_fluid_only": fitres.rmse_fluid_only_us_cm,
                  "pairs": {p: {k: v for k, v in s.items() if k != "calibration"} for p, s in summary["pairs"].items()}},
                 indent=1, default=float))
