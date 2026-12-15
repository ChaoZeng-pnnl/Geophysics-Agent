"""Δσ″ at the three SIP electrode pairs: data vs the agent's model, with the paper's model as check.

Agent's model:
  - transport: the agent's own independent fits to the outflow (single_fit_<exp>_indep.json),
    unchanged; the tool reports Br and sorbed cation at the electrode-pair centres;
  - SIP mapping: Δσ″ = a * c_Br + p_e * (s_inj - s_inj(t=0)), with one fluid coefficient a shared by
    all experiments and one sorbed coefficient p_e per experiment, fitted by linear least squares to
    the SIP data. Nothing is taken from the paper's posterior.
The paper's posterior Δσ″ (median, 90 % band) is drawn only as an independent check.

Usage: sip_compare.py <fit_dir> <out_dir>
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J

FITDIR, OUTDIR = sys.argv[1], sys.argv[2]
ob, po = J.ob, J.po
X_SIP = [float(x) for x in ob["x_sip"].values]
PAIR = {0: "top", 1: "mid", 2: "bottom"}
EXP = {"NaBr": (0, "Na"), "CaBr2": (1, "Ca"), "ZnBr2": (2, "Zn")}
STOP_H = {"ZnBr2": 79.883, "NaBr": 128.15}

# 1. Transport at the electrode positions, at the SIP measurement times.
sim = {}
for exp, (ei, inj) in EXP.items():
    cfg = J.EXPS[exp]
    t = ob[f"phys_time_{ei}"].values.astype(float)
    y = ob[f"y_delta_sigma_{ei}"].values            # time x pair
    keep = t > 0
    t, y = t[keep], y[keep]
    p = json.load(open(f"{FITDIR}/single_fit_{exp}_indep.json"))["params"]
    r = J.simulate_cation_exchange(
        J.build(cfg, p, t).model_copy(update={"observation_positions_m": X_SIP}))
    if r.solver_status != "ok":
        raise RuntimeError(f"{exp}: {r.solver_status}")
    br = np.array(r.aqueous_at_positions_mmol_l["Br"]).T       # time x pair
    s = np.array(r.sorbed_at_positions_mmol_g[inj]).T
    # Sorbed value before injection: the tool starts in equilibrium with the initial solution, so the
    # first time step is close to it; take it from a run reporting at t = 1 s to be exact.
    r0 = J.simulate_cation_exchange(
        J.build(cfg, p, [1.0]).model_copy(update={"observation_positions_m": X_SIP}))
    s0 = np.array(r0.sorbed_at_positions_mmol_g[inj]).T[0]
    sim[exp] = {"t": t, "y": y, "br": br, "ds": s - s0[None, :]}

# 2. Linear least squares: unknowns [a, p_NaBr, p_CaBr2, p_ZnBr2].
names = ["a_uS_L_per_cm_mmol"] + [f"p_{e}_uS_g_per_cm_mmol" for e in EXP]
rows, rhs = [], []
for k, exp in enumerate(EXP):
    d = sim[exp]
    m = np.isfinite(d["y"])
    A = np.zeros((m.sum(), 4))
    A[:, 0] = d["br"][m]
    A[:, 1 + k] = d["ds"][m]
    rows.append(A); rhs.append(d["y"][m])
A = np.vstack(rows); b = np.concatenate(rhs)
coef, *_ = np.linalg.lstsq(A, b, rcond=None)
resid = b - A @ coef
sigma = float(np.sqrt(np.sum(resid ** 2) / (len(b) - len(coef))))
cov = sigma ** 2 * np.linalg.inv(A.T @ A)
se = np.sqrt(np.diag(cov))
corr = cov / np.outer(se, se)

# Fluid-only alternative (p = 0) for comparison: how much does the sorbed term add?
a_only = float(np.linalg.lstsq(A[:, :1], b, rcond=None)[0][0])
rmse_fluid_only = float(np.sqrt(np.mean((b - A[:, 0] * a_only) ** 2)))

# 3. Plot.
fig, axes = plt.subplots(3, 3, figsize=(13, 10))
table = {}
t_post = po["time"].values
for row, (exp, (ei, inj)) in enumerate(EXP.items()):
    d = sim[exp]; k = list(EXP).index(exp)
    pred = coef[0] * d["br"] + coef[1 + k] * d["ds"]
    pred_tracer = coef[0] * d["br"]
    draws = po["delta_sigma"].sel(experiment=ei).stack(s=("chain", "draw")).values  # time x pair x samples
    t_end = STOP_H.get(exp, t_post.max() / 3600) * 3600
    kp = t_post <= t_end
    table[exp] = {}
    for col in range(3):
        ax = axes[row, col]
        lo, mid, hi = np.nanpercentile(draws[:, col, :], [5, 50, 95], axis=1)
        y = d["y"][:, col]
        m = np.isfinite(y)
        mid_at = np.interp(d["t"], t_post, mid)
        ax.fill_between(t_post[kp] / 3600, lo[kp], hi[kp], color="#4C78A8", alpha=0.22, lw=0,
                        label="Paper's model, 90 % band (check)")
        ax.plot(t_post[kp] / 3600, mid[kp], color="#4C78A8", lw=2, ls="--", label="Paper's model, posterior median (check)")
        ax.plot(d["t"][m] / 3600, y[m], ".", color="black", ms=3, alpha=0.6, label="Measured Δσ″ (1 Hz)", zorder=4)
        ax.plot(d["t"] / 3600, pred[:, col], color="#F58518", lw=2, label="Agent's model", zorder=5)
        ax.plot(d["t"] / 3600, pred_tracer[:, col], color="#F58518", lw=1, ls=":", label="Agent's model, bromide term only", zorder=5)
        ra = float(np.sqrt(np.mean((pred[m, col] - y[m]) ** 2)))
        rp = float(np.sqrt(np.mean((mid_at[m] - y[m]) ** 2)))
        table[exp][PAIR[col]] = {"agent": round(ra, 3), "paper": round(rp, 3)}
        ax.set_title(f"{exp}: {PAIR[col]} pair (x = {X_SIP[col]*100:.2f} cm)", fontsize=10, loc="left")
        ax.text(0.98, 0.97, f"RMSE vs data (µS/cm)\nagent {ra:.3f}\npaper {rp:.3f}", transform=ax.transAxes,
                ha="right", va="top", fontsize=8, bbox=dict(boxstyle="round", fc="white", ec="0.8"))
        ax.grid(alpha=0.3)
        if col == 0:
            ax.set_ylabel("Δσ″ (µS/cm)")
        if row == 2:
            ax.set_xlabel("Time since injection start (h)")
handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(handles, labels, loc="lower center", ncol=5, frameon=False, fontsize=9)
fig.suptitle("Column OM01, Strobel et al. (2025) SIP data: agent's model, with the paper's model as independent check", fontsize=12)
fig.tight_layout(rect=(0, 0.04, 1, 0.97))
fig.savefig(f"{OUTDIR}/model_comparison_sip.png", dpi=150)

out = {"mapping": "dsigma'' = a*c_Br + p_e*(s_inj - s_inj(0)); a shared, p per experiment; linear least squares",
       "coefficients": dict(zip(names, [float(c) for c in coef])),
       "std_errors": dict(zip(names, [float(s) for s in se])),
       "correlation": {f"{names[i]}|{names[j]}": round(float(corr[i, j]), 3)
                       for i in range(4) for j in range(i + 1, 4)},
       "residual_sd_uS_cm": sigma, "n_points": int(len(b)),
       "fluid_only": {"a": a_only, "rmse_uS_cm": rmse_fluid_only},
       "rmse_all_points_uS_cm": float(np.sqrt(np.mean(resid ** 2))),
       "rmse_by_panel_uS_cm": table,
       "paper_posterior_median": {"a": J.med("a"),
                                  "p": [float(po["p"].sel(experiment=e).median()) for e in range(3)]}}
json.dump(out, open(f"{OUTDIR}/model_comparison_sip.json", "w"), indent=1)
print(json.dumps(out, indent=1))
