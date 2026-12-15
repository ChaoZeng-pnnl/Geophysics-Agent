"""Outflow data vs the agent's transport model vs the paper's model (independent check).

The agent's curves use only the agent's own fitted parameters (fits started from measured column
properties and generic values, never from the paper's posterior). The paper's posterior median and
90 % band are drawn only as the independent check.
"""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J

OUTDIR = sys.argv[1]
FITDIR = sys.argv[2]
FIT_TAG = sys.argv[3] if len(sys.argv) > 3 else ""   # e.g. "_indep"
# Stop of flow from Geochem_data.xlsx, hours since injection start (CaBr2 sheet records none).
STOP_H = {"ZnBr2": (17 + 4 / 60) + 3 * 24 - (9 + 11 / 60),   # 2023-05-08 09:11 -> 05-11 17:04
          "NaBr": (17 + 14 / 60) + 5 * 24 - (9 + 5 / 60)}     # 2023-04-18 09:05 -> 04-23 17:14
po = J.po
med = J.med

# Which posterior species column is which cation: 'inj' = injected cation, 'bg' = background cation.
LAYOUT = {"NaBr": (0, [("Br", None), ("Na", "inj"), ("Me", "bg")]),
          "CaBr2": (1, [("Br", None), ("Ca", "inj"), ("Mg", "bg")]),
          "ZnBr2": (2, [("Br", None), ("Zn", "inj"), ("Me", "bg")])}

t_post = po["time"].values

def agent_curves(exp, p, t):
    r = J.simulate_cation_exchange(J.build(J.EXPS[exp], p, t))
    if r.solver_status != "ok":
        raise RuntimeError(f"{exp}: {r.solver_status}")
    return {sp: np.array(v) for sp, v in r.outflow_mmol_l.items()}

def rmse(a, b):
    return float(np.sqrt(np.mean((np.asarray(a) - np.asarray(b)) ** 2)))

fig, axes = plt.subplots(3, 3, figsize=(13, 10))
table = {}
for row, (exp, (ei, cols)) in enumerate(LAYOUT.items()):
    cfg = J.EXPS[exp]
    t_obs = cfg["t"]
    t_end = min(t_post.max(), STOP_H[exp] * 3600) if exp in STOP_H else t_post.max()
    t_dense = np.linspace(60.0, t_end, 400)
    keep = t_post <= t_end
    fit = json.load(open(f"{FITDIR}/single_fit_{exp}{FIT_TAG}.json"))
    p_fit = dict(fit["params"])   # agent's own parameters only
    ag_fit = agent_curves(exp, p_fit, t_dense)
    ag_fit_obs = agent_curves(exp, p_fit, t_obs)
    table[exp] = {}
    for col, (sp, pkey) in enumerate(cols):
        ax = axes[row, col]
        draws = po["tracer"].sel(experiment=ei) if pkey is None else po["c"].sel(experiment=ei, species=pkey)
        draws = draws.stack(s=("chain", "draw")).values  # time x samples
        lo, mid, hi = np.nanpercentile(draws, [5, 50, 95], axis=1)
        mid_obs = np.interp(t_obs, t_post, mid)
        lo, mid, hi = lo[keep], mid[keep], hi[keep]
        ax.fill_between(t_post[keep] / 3600, lo, hi, color="#4C78A8", alpha=0.22, lw=0, label="Paper's model, 90 % band (check)")
        ax.plot(t_post[keep] / 3600, mid, color="#4C78A8", lw=2, ls="--", label="Paper's model, posterior median (check)")
        ax.plot(t_dense / 3600, ag_fit[sp], color="#F58518", lw=2, label="Agent's model (independent fit)")
        y = cfg["obs"][sp]
        ax.plot(t_obs / 3600, y, "o", color="black", ms=5, label="Measured outflow", zorder=5)
        table[exp][sp] = {"agent": round(rmse(ag_fit_obs[sp], y), 2), "paper": round(rmse(mid_obs, y), 2),
                          "agent_vs_paper_max_abs": round(float(np.max(np.abs(np.interp(t_post[keep], t_dense, ag_fit[sp]) - mid))), 2)}
        r = table[exp][sp]
        ax.set_title(f"{exp}: {sp}", fontsize=11, loc="left")
        ax.text(0.98, 0.97, f"RMSE vs data\nagent {r['agent']:.2f}\npaper {r['paper']:.2f}",
                transform=ax.transAxes, ha="right", va="top", fontsize=8,
                bbox=dict(boxstyle="round", fc="white", ec="0.8"))
        if sp == "Zn":
            # Zn was never detected; show it on a 0-1 mmol/L scale so model traces of ~1e-3 are not exaggerated.
            ax.set_ylim(-0.02, 1.0)
        ax.grid(alpha=0.3)
        if col == 0:
            ax.set_ylabel("Outflow concentration (mmol/L)")
        if row == 2:
            ax.set_xlabel("Time since injection start (h)")
handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(handles, labels, loc="lower center", ncol=4, frameon=False, fontsize=9)
fig.suptitle("Column OM01, Strobel et al. (2025) data: agent's model, with the paper's model as independent check", fontsize=12)
fig.tight_layout(rect=(0, 0.04, 1, 0.97))
fig.savefig(f"{OUTDIR}/model_comparison_outflow.png", dpi=150)
json.dump(table, open(f"{OUTDIR}/model_comparison_rmse.json", "w"), indent=1)
print(json.dumps(table, indent=1))
