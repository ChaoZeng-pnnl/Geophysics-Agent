"""ZnBr2 OM01, top and mid pairs: the agent's bulk-conductivity and pore-scale electrical tools.

A. fluid_from_bulk_conductivity: pore-fluid conductivity at each electrode pair, from bulk sigma'
   (lowest measured frequency) with the formation factor fixed at the pre-injection mean, where the
   pore water is the outflow's 808 +/- 9 uS/cm (first three samples). Checked against the outflow
   EC where the column fluid is uniform (15-48 h and after 65 h). Surface term 0 (primary) and 10 %
   of the reference sigma' (sensitivity). Then compared in time with the agent's transport-model
   fluid at the same electrode (the EC relation of fluid_only_v2.py).

B. estimate_sip_parameters as a forward Delta-sigma'' predictor at 1 Hz. Calibrated on the
   pre-injection mean only: pore radius from the measured tau (tau_peak = r^2/(2 D_eff), default
   D_eff), surface conductance from the measured Seigel m. Sigma_s scales as I^b with b from
   fluid_only_v2 (first-front calibration). For every sweep: m from the model at the electrode fluid,
   sigma_0 = sigma_w / F, tau and c held at the measured reference values (pore geometry unchanged),
   sigma''(1 Hz) from the Cole-Cole form, Delta = minus the reference value. Two fluid inputs:
   (i) transport model, (ii) bulk-derived (A). No fit to the Delta-sigma'' time series.
   The paper's posterior Delta-sigma'' is the independent check.

Usage: bulk_fluid_and_sip_model.py <standard_dir> <out_dir>
"""
import sys, os, json
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import brentq
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J
import fluid_only_repeat as F
from tools.bulk_fluid import fluid_from_bulk_conductivity
from tools.openpnm_tools import estimate_sip_parameters
from tools.inverse import fluid_state_from_conductivity

X = {"top": 0.0595, "mid": 0.0915}
PAIR_IDX = {"top": 0, "mid": 1}
REF_FLUID, REF_FLUID_STD = 808.0, 9.0          # mean, sd of outflow EC samples 1-3 (uS/cm)
CHECK_REL_STD = 0.05                           # outflow EC error for the checks
R_STD_FRAC = 0.3
POROSITY = 0.604
v2 = json.load(open(f"{STD_DIR}/fluid_only_v2/fluid_only_v2_summary.json"))
B_FIT = {p: v2["pairs"][p]["calibrations"]["first_front_0_13h"]["exponent_b"] for p in X}
EC = v2["ec_relation_uS_cm"]
I0 = 0.019314887828353448
T0 = datetime(2023, 5, 8, 9, 15)


def sigma_imag_1hz(pair):
    """Measured sigma'' at the frequency nearest 1 Hz, per sweep (uS/cm), same convention as before."""
    rows = []
    for meta_path in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(meta_path.read_text())
        t_h = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        f, phi, z = F.read_run(Path(str(meta_path)[: -len(".meta.json")]))
        j = int(np.argmin(np.abs(np.log(f))))
        sig = 1.0 / (F.K_CM[pair] / 100.0 * z[j]) * 1e4
        rows.append((t_h, -sig * np.sin(phi[j]), float(f[j])))
    rows.sort()
    return pd.DataFrame(rows, columns=["t_h", "sigma_imag_uS_cm", "f_hz"])


def cc_imag(sigma0, m, tau, c, f_hz=1.0):
    s = (1j * 2 * np.pi * f_hz * tau) ** c
    d = m * sigma0 / (1 - m)
    return np.imag(sigma0 + d * s / (1 + s))


cfg = J.EXPS["ZnBr2"]
p_tr = json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"]
out_csv = pd.read_csv(f"{STD_DIR}/ZnBr2_OM01/20230508_OM01_ZnBr2-outflow.csv", parse_dates=["timestamp", "sampling_stop"])
out_t_h = ((out_csv["timestamp"] + (out_csv["sampling_stop"] - out_csv["timestamp"]) / 2)
           - pd.Timestamp("2023-05-08 09:15")).dt.total_seconds().to_numpy() / 3600
po = J.po
t_post_h = po["time"].values / 3600

summary = {"reference_fluid_uS_cm": [REF_FLUID, REF_FLUID_STD], "b_used": B_FIT, "pairs": {}}
fig, axes = plt.subplots(3, 2, figsize=(13, 11), sharex=True)
for col, pair in enumerate(["top", "mid"]):
    fit = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
    s0 = F.sigma0_series(pair)
    fit["sigma0"] = s0["sigma0_uS_cm"].to_numpy()
    fit["m"] = fit["d_sigma_uS_cm"] / (fit["sigma0"] + fit["d_sigma_uS_cm"])
    si = sigma_imag_1hz(pair)
    if np.max(np.abs(si["t_h"].to_numpy() - fit["t_h"].to_numpy())) > 0.02:
        raise RuntimeError("sweep times do not line up")
    fit["sigma_imag_1hz"] = si["sigma_imag_uS_cm"].to_numpy()
    good = fit["peak_in_band"].astype(bool) & np.isfinite(fit["m"])
    pre = fit[good & (fit["t_h"] < 0)]
    post = fit[fit["t_h"] >= 0].reset_index(drop=True)

    # ---------------- A. bulk-derived fluid ----------------
    labels = ["pre-injection mean"] + [f"t={t:.2f}h" for t in post["t_h"]]
    bulk = [float(pre["sigma0"].mean())] + list(post["sigma0"])
    chk = [(i, k) for i, k in enumerate(out_t_h) if (15 <= k <= 48) or k >= 65]
    c_lab, c_val, c_std = [], [], []
    for i, k in chk:
        j = int(np.argmin(np.abs(post["t_h"].to_numpy() - k)))
        if abs(post["t_h"][j] - k) <= 0.5:
            c_lab.append(labels[j + 1]); c_val.append(float(out_csv["EC_uS_cm"][i])); c_std.append(CHECK_REL_STD * float(out_csv["EC_uS_cm"][i]))
    pair_out = {"bulk_fluid": {}}
    bulk_res = {}
    for name, ss in [("surface_0", 0.0), ("surface_10pct", 0.1 * bulk[0])]:
        r = fluid_from_bulk_conductivity(labels=labels, sigma_bulk_us_cm=bulk, reference_index=0,
                                         reference_fluid_us_cm=REF_FLUID, reference_fluid_std_us_cm=REF_FLUID_STD,
                                         surface_conductivity_us_cm=ss, surface_conductivity_std_us_cm=0.0,
                                         check_labels=c_lab, check_fluid_us_cm=c_val, check_fluid_std_us_cm=c_std)
        bulk_res[name] = r
        pair_out["bulk_fluid"][name] = {
            "formation_factor": r.apparent_formation_factor, "formation_factor_std": r.apparent_formation_factor_std,
            "checks": [{"label": c.label, "ratio": round(c.ratio, 3), "residual_sigma": c.residual_sigma} for c in r.checks],
            "n_checks": len(r.checks), "n_consistent": sum(c.consistent for c in r.checks)}
    rb = bulk_res["surface_0"]
    sw_bulk = np.array([s.fluid_conductivity_us_cm for s in rb.stages])
    I_bulk = np.array([s.ionic_strength_mol_l for s in rb.stages])
    Fm = rb.apparent_formation_factor

    # transport-model fluid at the electrode
    t_s = np.maximum(post["t_h"].to_numpy() * 3600 + 240, 1.0)
    order = np.argsort(t_s); inv = np.empty_like(order); inv[order] = np.arange(len(order))
    rr = J.simulate_cation_exchange(J.build(cfg, p_tr, list(t_s)).model_copy(update={"observation_positions_m": [X[pair]]}))
    br, me, zn = (np.array(rr.aqueous_at_positions_mmol_l[s][0])[inv] for s in ("Br", "Me", "Zn"))
    sw_tr = np.concatenate([[REF_FLUID], EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)])
    sw_tr = sw_tr * REF_FLUID / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)   # anchor at the same reference water
    I_tr = np.concatenate([[I0], I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0])

    # front timing: half-way crossings on both fronts
    th = np.concatenate([[float(pre["t_h"].mean())], post["t_h"].to_numpy()])
    def crossing(y, a, b, rising):
        w = (th >= a) & (th <= b)
        lo_, hi_ = np.nanpercentile(y[w], 5), np.nanpercentile(y[w], 95)
        half = 0.5 * (lo_ + hi_)
        tt, yy = th[w], y[w]
        idx = np.where((yy >= half) if rising else (yy <= half))[0]
        return float(tt[idx[0]]) if len(idx) else None
    timing = {"front1_bulk_h": crossing(sw_bulk, 0, 13, True), "front1_transport_h": crossing(sw_tr, 0, 13, True),
              "front2_bulk_h": crossing(sw_bulk, 46, 65, False), "front2_transport_h": crossing(sw_tr, 46, 65, False)}
    plat = (th > 15) & (th < 47); late = th > 65
    pair_out["fluid_comparison"] = {
        **timing,
        "plateau_mean_bulk_uS_cm": float(sw_bulk[plat].mean()), "plateau_mean_transport_uS_cm": float(sw_tr[plat].mean()),
        "after65h_mean_bulk_uS_cm": float(sw_bulk[late].mean()), "after65h_mean_transport_uS_cm": float(sw_tr[late].mean()),
        "rms_difference_uS_cm": float(np.sqrt(np.mean((sw_bulk - sw_tr) ** 2)))}

    # ---------------- B. pore-scale electrical model as Delta-sigma'' predictor ----------------
    tau_ref, c_ref, m_ref = float(pre["tau_s"].median()), float(pre["c"].median()), float(pre["m"].mean())
    sw_ref_sm, I_ref = REF_FLUID * 1e-4, I0
    r_mean = brentq(lambda r: estimate_sip_parameters(mean_pore_radius_m=r, std_pore_radius_m=R_STD_FRAC * r,
                                                      fluid_conductivity_sm=sw_ref_sm, ionic_strength_mol_l=I_ref,
                                                      surface_conductance_s=1e-9, porosity=POROSITY).tau_peak_s - tau_ref,
                    1e-6, 1e-3, xtol=1e-9)
    def m_model(sw_sm, I, Ss):
        return estimate_sip_parameters(mean_pore_radius_m=r_mean, std_pore_radius_m=R_STD_FRAC * r_mean,
                                       fluid_conductivity_sm=sw_sm, ionic_strength_mol_l=I, surface_conductance_s=Ss,
                                       porosity=POROSITY).chargeability_mean
    Ss_ref = brentq(lambda S: m_model(sw_ref_sm, I_ref, S) - m_ref, 1e-12, 1e-5, xtol=1e-15)
    b = B_FIT[pair]
    def predict(sw_uS, I_arr, I_scale_ref):
        m_arr = np.array([m_model(sw * 1e-4, Ii, Ss_ref * (Ii / I_scale_ref) ** b) for sw, Ii in zip(sw_uS, I_arr)])
        sig0 = sw_uS / Fm
        s2 = cc_imag(sig0, m_arr, tau_ref, c_ref)
        return s2 - s2[0], m_arr
    d_tr, m_tr = predict(sw_tr, I_tr, I0)
    d_bk, m_bk = predict(sw_bulk, I_bulk, I_bulk[0])
    obs = np.concatenate([[float(pre["sigma_imag_1hz"].mean())], post["sigma_imag_1hz"].to_numpy()])
    d_obs = obs - obs[0]
    draws = po["delta_sigma"].sel(experiment=2).stack(s=("chain", "draw")).values[:, PAIR_IDX[pair], :]
    lo, mid, hi = np.nanpercentile(draws, [5, 50, 95], axis=1)
    d_paper = np.interp(th, t_post_h, mid)
    m_ = th >= 0
    rm = lambda a: float(np.sqrt(np.mean((a[m_] - d_obs[m_]) ** 2)))
    pair_out["electrical_model"] = {
        "calibration": {"tau_ref_s": tau_ref, "c_ref": c_ref, "m_ref": m_ref, "pore_radius_from_tau_m": r_mean,
                        "surface_conductance_ref_S": Ss_ref, "b": b, "formation_factor": Fm},
        "rmse_vs_data_uS_cm": {"agent_transport_fluid": rm(d_tr), "agent_bulk_fluid": rm(d_bk), "paper": rm(d_paper)},
        "max_abs_observed_uS_cm": float(np.max(np.abs(d_obs[m_]))),
        "after65h_mean_uS_cm": {"observed": float(d_obs[late].mean()), "agent_transport_fluid": float(d_tr[late].mean()),
                                "agent_bulk_fluid": float(d_bk[late].mean()), "paper": float(d_paper[late].mean())}}
    summary["pairs"][pair] = pair_out

    # ---------------- plots ----------------
    ax = axes[0, col]
    ax.plot(th, sw_bulk, ".", ms=3, color="black", label="Bulk-derived fluid (fluid_from_bulk_conductivity)")
    ax.plot(th, sw_tr, "-", color="#F58518", lw=2, label="Agent's transport model at the electrode")
    ax.plot(out_t_h, out_csv["EC_uS_cm"], "s", color="#4C78A8", ms=4, mfc="none", label="Outflow EC (18 cm)")
    ax.set_ylabel("Pore-fluid conductivity (µS/cm)"); ax.grid(alpha=0.3)
    ax.set_title(f"{pair} pair (x = {X[pair]*100:.2f} cm): F = {Fm:.2f}", loc="left", fontsize=11)
    ax = axes[1, col]
    ax.plot(th, sw_bulk / sw_tr - 1, ".", ms=3, color="black")
    ax.axhline(0, color="0.5", lw=0.8)
    ax.set_ylabel("Bulk-derived / transport − 1"); ax.grid(alpha=0.3)
    ax = axes[2, col]
    ax.fill_between(t_post_h, lo, hi, color="#4C78A8", alpha=0.2, lw=0, label="Paper's model, 90 % band (check)")
    ax.plot(t_post_h, mid, "--", color="#4C78A8", lw=1.8, label="Paper's model, median (check)")
    ax.plot(th, d_obs, ".", ms=3, color="black", label="Measured Δσ″ (1 Hz)")
    ax.plot(th, d_tr, "-", color="#F58518", lw=2, label="Agent electrical model, transport fluid")
    ax.plot(th, d_bk, "-", color="#E45756", lw=1.2, label="Agent electrical model, bulk-derived fluid")
    e = pair_out["electrical_model"]["rmse_vs_data_uS_cm"]
    ax.text(0.98, 0.03, f"RMSE (µS/cm)\nagent, transport fluid {e['agent_transport_fluid']:.3f}\n"
            f"agent, bulk fluid {e['agent_bulk_fluid']:.3f}\npaper {e['paper']:.3f}", transform=ax.transAxes,
            ha="right", va="bottom", fontsize=8, bbox=dict(boxstyle="round", fc="white", ec="0.8"))
    ax.set_xlim(-14, 96)
    ax.set_ylabel("Δσ″ at 1 Hz (µS/cm)"); ax.set_xlabel("Time since injection start (h)"); ax.grid(alpha=0.3)
h0, l0 = axes[0, 0].get_legend_handles_labels(); h2, l2 = axes[2, 0].get_legend_handles_labels()
fig.legend(h0 + h2, l0 + l2, loc="lower center", ncol=3, frameon=False, fontsize=9)
fig.suptitle("ZnBr2 on OM01: pore fluid at the electrodes (top two rows) and the agent's pore-scale electrical model "
             "as a Δσ″ predictor (bottom row)", fontsize=11)
fig.tight_layout(rect=(0, 0.07, 1, 0.97))
fig.savefig(f"{OUT_DIR}/bulk_fluid_and_sip_model.png", dpi=150)
json.dump(summary, open(f"{OUT_DIR}/bulk_fluid_and_sip_model.json", "w"), indent=1, default=float)
print(json.dumps(summary, indent=1, default=float))
