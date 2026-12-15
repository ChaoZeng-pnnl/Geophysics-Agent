"""Full sigma''(f) spectra, 0.1-1000 Hz, at chosen times for the three ZnBr2 pairs (section 15).

Shows, per pair and time window (sweeps averaged within +/- WIN_H):
  measured sigma''(f);
  agent v3 coupled model: Cole-Cole sigma''(f) from its predicted sigma_0, m, tau (c held at the reference),
    state taken from electrical_model/robustness/heldout_eval.json (written by heldout_eval.py);
  the agent's single-term Cole-Cole fit to each measured spectrum (agent_fit_<pair>.csv; top and mid only,
    the bottom pair's fits do not resolve tau);
  the paper's posterior median Delta-sigma'' (one frequency, 1 Hz) on the change panels.
Only 1 Hz entered any coupled fit.

Usage: spectrum_compare.py <standard_dir> <out_dir>
"""
import sys, os, json
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J
import fluid_only_repeat as F

PAIRS = {"top": 2.00, "mid": 2.14, "bot": 2.28}
PAPER_IDX = {"top": 0, "mid": 1, "bot": 2}
TIMES = {"before injection": None, "10 h (Zn arriving at top)": 10.0, "30 h (plateau)": 30.0, "80 h (after flush)": 80.0}
COL = {"before injection": "0.35", "10 h (Zn arriving at top)": "#E45756", "30 h (plateau)": "#F58518", "80 h (after flush)": "#4C78A8"}
WIN_H = 1.0
F_MAX_POL = 100.0     # above this the spectra are dominated by instrument / cable coupling (shaded)
T0 = datetime(2023, 5, 8, 9, 15)
ev = json.load(open(f"{STD_DIR}/electrical_model/robustness/heldout_eval.json"))["v3_point"]
po = J.po
t_post_h = po["time"].values / 3600


def cc_imag(s0, d, tau, c, f):
    s = (1j * 2 * np.pi * np.asarray(f)[None, :] * np.asarray(tau)[:, None]) ** np.asarray(c)[:, None]
    return np.imag(np.asarray(s0)[:, None] + np.asarray(d)[:, None] * s / (1 + s))


def sweeps(pair):
    t, s2 = [], []
    for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        sig = 1.0 / (PAIRS[pair] / 100.0 * z) * 1e4
        t.append((datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600)
        s2.append(-sig * np.sin(phi))
    o = np.argsort(t)
    return np.asarray(t)[o], np.asarray(s2)[o], f


c_ref = {}
for pair in ("top", "mid"):
    a = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv")
    c_ref[pair] = float(a[a.peak_in_band.astype(bool) & (a.t_h < 0)]["c"].median())
c_ref["bot"] = float(np.mean([c_ref["top"], c_ref["mid"]]))

fig, ax = plt.subplots(3, 2, figsize=(14, 14))
out = {}
for i, pair in enumerate(PAIRS):
    t, s2, f = sweeps(pair)
    st = ev["state"][pair]
    th = np.asarray(st["t_h"])
    model = cc_imag(st["sigma0_us_cm"], st["d_sigma_us_cm"], st["tau_s"], [c_ref[pair]] * len(th), f)
    ccfit = None
    if pair in ("top", "mid"):
        a = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
        a["sigma0"] = F.sigma0_series(pair)["sigma0_uS_cm"].to_numpy()
        ccfit = (a["t_h"].to_numpy(), cc_imag(a["sigma0"], a["d_sigma_uS_cm"], a["tau_s"], a["c"], f))
    pre_meas = s2[t < 0].mean(axis=0)
    pre_ccf = ccfit[1][ccfit[0] < 0].mean(axis=0) if ccfit else None
    out[pair] = {"frequency_hz": f.tolist()}
    for lab, tc in TIMES.items():
        sel = t < 0 if tc is None else np.abs(t - tc) <= WIN_H
        msel = np.array([0]) if tc is None else np.where(np.abs(th - tc) <= WIN_H)[0]
        meas, mod = s2[sel].mean(axis=0), model[msel].mean(axis=0)
        ax[i, 0].loglog(f, meas, "o", ms=3.5, color=COL[lab], label=f"{lab}: measured ({sel.sum()} sweeps)")
        ax[i, 0].loglog(f, mod, "-", color=COL[lab], lw=2, label=f"{lab}: agent v3")
        rec = {"measured": meas.tolist(), "agent_v3": mod.tolist()}
        if ccfit is not None:
            cs = ccfit[0] < 0 if tc is None else np.abs(ccfit[0] - tc) <= WIN_H
            cf = ccfit[1][cs].mean(axis=0)
            ax[i, 0].loglog(f, cf, ":", color=COL[lab], lw=1.5, label=f"{lab}: Cole-Cole fit to data")
            rec["cole_cole_fit"] = cf.tolist()
        if tc is not None:
            ax[i, 1].semilogx(f, meas - pre_meas, "o", ms=3.5, color=COL[lab], label=f"{lab}: measured")
            ax[i, 1].semilogx(f, mod - model[0], "-", color=COL[lab], lw=2, label=f"{lab}: agent v3")
            if ccfit is not None:
                ax[i, 1].semilogx(f, cf - pre_ccf, ":", color=COL[lab], lw=1.5, label=f"{lab}: Cole-Cole fit to data")
            dp = float(np.nanmedian(np.interp(tc, t_post_h, np.nanmedian(
                po["delta_sigma"].sel(experiment=2).stack(s=("chain", "draw")).values[:, PAPER_IDX[pair], :], axis=1))))
            ax[i, 1].plot([1.0], [dp], "D", ms=9, mfc="none", mec=COL[lab], mew=2,
                          label=f"{lab}: paper's model (1 Hz only)")
            rec["paper_1hz_change"] = dp
        out[pair][lab] = rec
    ax[i, 0].set_title(f"{pair} pair: σ″ spectrum", loc="left", fontsize=11)
    ax[i, 0].set_ylabel("σ″ (µS/cm)")
    ax[i, 1].set_title(f"{pair} pair: change from before injection", loc="left", fontsize=11)
    ax[i, 1].set_ylabel("Δσ″ (µS/cm)")
    ax[i, 1].axhline(0, color="0.6", lw=0.8)
    band = f <= F_MAX_POL
    lo_, hi_ = np.inf, -np.inf
    for line in ax[i, 1].get_lines():
        x, y = np.asarray(line.get_xdata(), float), np.asarray(line.get_ydata(), float)
        if len(x) > 1:
            k = x <= F_MAX_POL
            lo_, hi_ = min(lo_, np.nanmin(y[k])), max(hi_, np.nanmax(y[k]))
    pad = 0.12 * (hi_ - lo_)
    ax[i, 1].set_ylim(lo_ - pad, hi_ + pad)
    for a in ax[i]:
        a.axvspan(F_MAX_POL, f.max() * 1.2, color="0.85", alpha=0.5, lw=0)
        a.set_xlim(f.min() / 1.2, f.max() * 1.2)
        a.axvline(1.0, color="0.75", lw=1, ls="--")
        a.grid(alpha=0.3, which="both")
        a.set_xlabel("Frequency (Hz)")
from matplotlib.lines import Line2D
h = [Line2D([], [], color=c, lw=6) for c in COL.values()]
l = list(TIMES)
h += [Line2D([], [], marker="o", ls="", color="0.3", ms=5), Line2D([], [], color="0.3", lw=2),
      Line2D([], [], color="0.3", lw=1.5, ls=":"), Line2D([], [], marker="D", ls="", mfc="none", mec="0.3", mew=2, ms=8),
      matplotlib.patches.Patch(color="0.85")]
l += ["Measured (sweeps within ±1 h averaged)", "Agent v3 coupled model (fitted at 1 Hz only)",
      "Agent's Cole-Cole fit to each measured spectrum", "Paper's model (gives 1 Hz only)", "> 100 Hz: instrument / coupling dominated"]
fig.legend(h, l, loc="lower center", ncol=5, fontsize=8.5, frameon=False)
fig.suptitle("ZnBr2 on OM01: full σ″ spectra, measured vs agent v3 (fitted at 1 Hz only, grey dashed line)\n"
             "Bottom pair never fitted; its Cole-Cole fits do not resolve τ, so none is shown", fontsize=12)
fig.tight_layout(rect=(0, 0.05, 1, 0.96))
fig.savefig(f"{OUT_DIR}/spectrum_compare.png", dpi=130)
json.dump(out, open(f"{OUT_DIR}/spectrum_compare.json", "w"), indent=1)
print("ok")
