"""Plot fluid-only test version 2. Usage: plot_fluid_only_v2.py <out_dir>"""
import sys
import numpy as np, pandas as pd, json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

OUT = sys.argv[1]
p = pd.read_csv(f"{OUT}/fluid_only_v2_points.csv")
summ = json.load(open(f"{OUT}/fluid_only_v2_summary.json"))
p = p[p["calibration"] == "first_front_0_13h"]
fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=True, gridspec_kw={"height_ratios": [3, 2]})
for col, pair in enumerate(["top", "mid"]):
    q = p[(p["pair"] == pair)].sort_values("t_h")
    ref, q = q.iloc[0], q.iloc[1:]
    c = summ["pairs"][pair]["calibrations"]["first_front_0_13h"]
    t = q["t_h"].to_numpy()
    ax = axes[0, col]
    ax.axvspan(0, 13, color="#F2CF5B", alpha=0.25, lw=0, label="Calibration of b (0–13 h)")
    ax.axvline(47.88, color="0.5", lw=0.8, ls=":")
    y = q["predicted_fitted_exponent"].to_numpy(); s = q["predicted_fitted_exponent_std"].to_numpy()
    ax.fill_between(t, y - 2 * s, y + 2 * s, color="#E45756", alpha=0.18, lw=0)
    ax.plot(t, y, color="#E45756", lw=2, label=f"Fluid only, fitted b = {c['exponent_b']:.2f} ± {c['exponent_std']:.2f} (±2σ)")
    ax.plot(t, q["predicted_constant_surface"], color="#4C78A8", lw=1, ls="--", label="Fluid only, surface constant (b = 0)")
    ax.plot(t, q["predicted_scaled_surface"], color="#54A24B", lw=1, ls="--", label="Fluid only, surface ∝ √I (b = 0.5)")
    ax.plot(t, q["observed_chargeability"], ".", color="black", ms=3, label="Observed m, each sweep")
    ax.errorbar([-6], [ref["observed_chargeability"]], yerr=[2 * ref["observed_chargeability_std"]], fmt="s",
                color="black", ms=5, capsize=2, label="Pre-injection mean (reference)")
    ax.set_title(f"{pair} pair (x = {5.95 if pair == 'top' else 9.15} cm)", loc="left", fontsize=11)
    ax.set_ylabel("Chargeability m"); ax.grid(alpha=0.3)
    ax = axes[1, col]
    ax.axvspan(0, 13, color="#F2CF5B", alpha=0.25, lw=0)
    ax.axhspan(-2, 2, color="0.6", alpha=0.15, lw=0); ax.axhline(0, color="0.5", lw=0.8)
    ax.axvline(47.88, color="0.5", lw=0.8, ls=":")
    ax.plot(t, q["residual_sigma_fitted"], ".", color="#E45756", ms=4)
    ax.set_ylabel("Residual, fitted b (σ)"); ax.set_xlabel("Time since injection start (h)"); ax.grid(alpha=0.3)
h, l = axes[0, 0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=3, frameon=False, fontsize=9)
fe = summ["fluid_error_uS_cm (EC relation on transport outflow vs measured EC)"]
fig.suptitle("Agent's fluid-only test v2, ZnBr2 on OM01: fluid at the electrodes from the agent's transport model, "
             f"fitted b, fluid error {fe:.0f} µS/cm from data\nDotted line: end of injection. Band in lower panels: ±2σ",
             fontsize=11)
fig.tight_layout(rect=(0, 0.08, 1, 0.95))
fig.savefig(f"{OUT}/fluid_only_v2.png", dpi=150)
print("saved")
