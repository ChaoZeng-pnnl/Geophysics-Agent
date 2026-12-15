"""Plot the fluid-only rerun (ZnBr2 OM01, top and mid pairs): observed chargeability vs the agent's
fluid-only predictions, and the residuals in sigma.

Usage: plot_fluid_only_repeat.py <standard_dir> <out_dir>
"""
import sys, os
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]          # fluid_only_repeat reads its paths from argv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import fluid_only_repeat as F

FRONTS = [(1.0, 13.0), (48.5, 61.0)]   # bromide fronts: fluid at the electrodes leads the outflow
INJ_END_H = 47.88

fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
for col, pair in enumerate(["top", "mid"]):
    fit = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
    s0 = F.sigma0_series(pair)
    fit["m"] = fit["d_sigma_uS_cm"] / (s0["sigma0_uS_cm"].to_numpy() + fit["d_sigma_uS_cm"])
    ok = fit["peak_in_band"].astype(bool) & np.isfinite(fit["m"])
    st = pd.read_csv(f"{OUT_DIR}/fluid_only_repeat_stages_{pair}.csv")
    pt = pd.read_csv(f"{OUT_DIR}/fluid_only_repeat_points_{pair}_r1e-4_fluid5pct.csv")
    t = st["t_h"].to_numpy()
    psd = pt["prediction_std"].fillna(0).to_numpy()

    ax = axes[0, col]
    for a, b in FRONTS:
        ax.axvspan(a, b, color="0.88", lw=0, zorder=0)
    ax.axvline(0, color="0.5", lw=0.8, ls=":"); ax.axvline(INJ_END_H, color="0.5", lw=0.8, ls=":")
    ax.plot(fit.loc[ok, "t_h"], fit.loc[ok, "m"], ".", color="0.55", ms=3, label="Each sweep (agent's σ″ fit)")
    for key, color, lab in [("predicted_constant_surface", "#4C78A8", "Fluid only, surface constant"),
                            ("predicted_scaled_surface", "#54A24B", "Fluid only, surface ∝ √I")]:
        y = pt[key].to_numpy()
        ax.fill_between(t, y - 2 * psd, y + 2 * psd, color=color, alpha=0.15, lw=0)
        ax.plot(t, y, "-", color=color, lw=1.8, label=lab + " (±2σ)")
    ax.errorbar(t, pt["observed_chargeability"], yerr=2 * pt["observed_chargeability_std"], fmt="o",
                color="black", ms=4, capsize=2, label="Stage mean (±2σ, repeatability)", zorder=5)
    ax.set_title(f"{pair} pair (x = {5.95 if pair == 'top' else 9.15} cm)", loc="left", fontsize=11)
    ax.set_ylabel("Chargeability m")
    ax.grid(alpha=0.3)
    ax.text(0.5 * (FRONTS[0][0] + FRONTS[0][1]), 0.98, "front", transform=ax.get_xaxis_transform(),
            ha="center", va="top", fontsize=8, color="0.4")
    ax.text(0.5 * (FRONTS[1][0] + FRONTS[1][1]), 0.98, "front", transform=ax.get_xaxis_transform(),
            ha="center", va="top", fontsize=8, color="0.4")

    ax = axes[1, col]
    for a, b in FRONTS:
        ax.axvspan(a, b, color="0.88", lw=0, zorder=0)
    ax.axhspan(-2, 2, color="0.6", alpha=0.15, lw=0)
    ax.axhline(0, color="0.5", lw=0.8)
    ax.plot(t, pt["residual_sigma_constant"], "o-", color="#4C78A8", ms=4, lw=1, label="Surface constant")
    ax.plot(t, pt["residual_sigma_scaled"], "s-", color="#54A24B", ms=4, lw=1, label="Surface ∝ √I")
    ax.set_ylabel("Residual (σ)")
    ax.set_xlabel("Time since injection start (h)")
    ax.grid(alpha=0.3)

h0, l0 = axes[0, 0].get_legend_handles_labels()
h1, l1 = axes[1, 0].get_legend_handles_labels()
fig.legend(h0 + h1, l0 + ["Residual: " + x for x in l1], loc="lower center", ncol=3, frameon=False, fontsize=9)
fig.suptitle("Agent's fluid-only test, ZnBr2 on OM01, errors from sweep repeatability "
             "(fluid error 5 %, pore radius 100 µm)\nGrey: bromide fronts, not used as evidence; "
             "band in lower panels: ±2σ", fontsize=11)
fig.tight_layout(rect=(0, 0.08, 1, 0.95))
fig.savefig(f"{OUT_DIR}/fluid_only_repeat.png", dpi=150)
print("saved")
