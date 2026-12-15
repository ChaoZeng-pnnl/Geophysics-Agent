"""The paper's electrical model across the spectrum, against the data and agent v3 (section 15).

The paper (ionex_sip_src/ionex_sip/pymc_model.py, _compute_sip_signal) models a single frequency, 1 Hz:
    Delta-sigma'' = a * c_tracer(x_sip, t) + p * s_Zn(x_sip, t)
with no frequency dependence. Two ways to carry it across the spectrum:
  as published  : the posterior median Delta-sigma'' (1 Hz coefficients), the same at every frequency;
  refitted at f : the paper's posterior median tracer and sorbed-Zn histories at each electrode
                  (delta_sigma_tracer / a, delta_sigma_sorbed / p per draw), with a(f), p(f) refitted by linear
                  least squares at every frequency, shared by the three pairs (2 coefficients per frequency).
Agent v3: Cole-Cole from its predicted sigma_0, m, tau (fitted at 1 Hz only), state from
electrical_model/robustness/heldout_eval.json.

Usage: paper_spectrum.py <standard_dir> <out_dir>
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
from matplotlib.lines import Line2D
import matplotlib.patches as mpatches
import joint_fit as J
import fluid_only_repeat as F

PAIRS = {"top": 2.00, "mid": 2.14, "bot": 2.28}
PIDX = {"top": 0, "mid": 1, "bot": 2}
TIMES = {"10 h": 10.0, "30 h (plateau)": 30.0, "80 h (after flush)": 80.0}
COL = {"10 h": "#E45756", "30 h (plateau)": "#F58518", "80 h (after flush)": "#4C78A8"}
WIN_H, F_MAX = 1.0, 100.0
T0 = datetime(2023, 5, 8, 9, 15)
ev = json.load(open(f"{STD_DIR}/electrical_model/robustness/heldout_eval.json"))["v3_point"]

po = J.po
tp = po["time"].values / 3600
stk = lambda v: po[v].sel(experiment=2).stack(s=("chain", "draw")).values        # (time, x_sip, draw)
a_draw = po["a"].stack(s=("chain", "draw")).values
p_draw = po["p"].sel(experiment=2).stack(s=("chain", "draw")).values
TR = np.median(stk("delta_sigma_tracer") / a_draw[None, None, :], axis=2)        # tracer (normalised) at x_sip
SO = np.median(stk("delta_sigma_sorbed") / p_draw[None, None, :], axis=2)        # sorbed Zn at x_sip
DS = np.median(stk("delta_sigma"), axis=2)                                        # as published (1 Hz)


def sweeps(pair):
    t, s2 = [], []
    for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        t.append((datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600)
        s2.append(-(1.0 / (PAIRS[pair] / 100.0 * z) * 1e4) * np.sin(phi))
    o = np.argsort(t)
    return np.asarray(t)[o], np.asarray(s2)[o], f


def cc_imag(s0, d, tau, c, f):
    s = (1j * 2 * np.pi * np.asarray(f)[None, :] * np.asarray(tau)[:, None]) ** c
    return np.imag(np.asarray(s0)[:, None] + np.asarray(d)[:, None] * s / (1 + s))


c_ref = {}
for pair in ("top", "mid"):
    a_ = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv")
    c_ref[pair] = float(a_[a_.peak_in_band.astype(bool) & (a_.t_h < 0)]["c"].median())
c_ref["bot"] = float(np.mean([c_ref["top"], c_ref["mid"]]))

D = {}
for pair in PAIRS:
    t, s2, f = sweeps(pair)
    post = t >= 0
    dobs = s2[post] - s2[t < 0].mean(axis=0)                                      # (time, freq)
    st = ev["state"][pair]
    th = np.asarray(st["t_h"])
    mod = cc_imag(st["sigma0_us_cm"], st["d_sigma_us_cm"], st["tau_s"], c_ref[pair], f)
    agent = np.array([np.interp(t[post], th, mod[:, k] - mod[0, k]) for k in range(len(f))]).T
    D[pair] = dict(t=t[post], dobs=dobs, agent=agent, f=f,
                   tr=np.interp(t[post], tp, TR[:, PIDX[pair]]), so=np.interp(t[post], tp, SO[:, PIDX[pair]]),
                   pub=np.interp(t[post], tp, DS[:, PIDX[pair]]))
f = D["top"]["f"]
# refit a(f), p(f) shared by the three pairs
coef = []
for k in range(len(f)):
    A = np.vstack([np.column_stack([D[pp]["tr"], D[pp]["so"]]) for pp in PAIRS])
    y = np.concatenate([D[pp]["dobs"][:, k] for pp in PAIRS])
    coef.append(np.linalg.lstsq(A, y, rcond=None)[0])
coef = np.array(coef)
i1 = int(np.argmin(np.abs(np.log(f))))
for pp in PAIRS:
    D[pp]["refit"] = D[pp]["tr"][:, None] * coef[None, :, 0] + D[pp]["so"][:, None] * coef[None, :, 1]

rm = lambda x, y: np.sqrt(np.mean((x - y) ** 2, axis=0))
out = {"frequency_hz": f.tolist(), "paper_refit_a": coef[:, 0].tolist(), "paper_refit_p": coef[:, 1].tolist(),
       "paper_published_a_median": float(np.median(a_draw)), "paper_published_p_median": float(np.median(p_draw)),
       "rmse_uS_cm": {}}
fig = plt.figure(figsize=(18, 13))
gs = fig.add_gridspec(3, 3, height_ratios=[1, 1, 1])
for i, pair in enumerate(PAIRS):
    d = D[pair]
    r = {"agent_v3": rm(d["agent"], d["dobs"]), "paper_published": rm(d["pub"][:, None], d["dobs"]),
         "paper_refit_per_f": rm(d["refit"], d["dobs"]), "no_change": rm(0 * d["dobs"], d["dobs"])}
    out["rmse_uS_cm"][pair] = {k: v.tolist() for k, v in r.items()}
    for j, (lab, tc) in enumerate(TIMES.items()):
        ax = fig.add_subplot(gs[i, j])
        sel = np.abs(d["t"] - tc) <= WIN_H
        ax.semilogx(f, d["dobs"][sel].mean(0), "o", ms=4, color=COL[lab])
        ax.semilogx(f, d["agent"][sel].mean(0), "-", color="#F58518", lw=2.2)
        ax.semilogx(f, np.full_like(f, d["pub"][sel].mean()), "--", color="#4C78A8", lw=2)
        ax.semilogx(f, d["refit"][sel].mean(0), "-.", color="#54A24B", lw=2)
        ax.axvspan(F_MAX, f.max() * 1.2, color="0.85", alpha=0.6, lw=0)
        ax.axvline(1.0, color="0.7", ls=":", lw=1); ax.axhline(0, color="0.6", lw=0.8)
        k = f <= F_MAX
        vals = np.concatenate([d["dobs"][sel].mean(0)[k], d["agent"][sel].mean(0)[k], d["refit"][sel].mean(0)[k], [d["pub"][sel].mean()]])
        pad = 0.12 * (vals.max() - vals.min())
        ax.set_ylim(vals.min() - pad, vals.max() + pad); ax.set_xlim(f.min() / 1.2, f.max() * 1.2)
        ax.grid(alpha=0.3, which="both")
        ax.set_title(f"{pair} pair, {lab} ({sel.sum()} sweeps)", loc="left", fontsize=10)
        if j == 0:
            ax.set_ylabel("Δσ″ from before injection (µS/cm)")
        if i == 2:
            ax.set_xlabel("Frequency (Hz)")
fig.legend([Line2D([], [], marker="o", ls="", color="0.3"), Line2D([], [], color="#F58518", lw=2.2),
            Line2D([], [], color="#4C78A8", lw=2, ls="--"), Line2D([], [], color="#54A24B", lw=2, ls="-."),
            mpatches.Patch(color="0.85")],
           ["Measured (sweeps within ±1 h averaged; colour = time)", "Agent v3 (fitted at 1 Hz only)",
            "Paper's model as published (1 Hz model, no frequency dependence)",
            "Paper's model structure, a(f) and p(f) refitted at every frequency", "> 100 Hz: instrument / coupling dominated"],
           loc="lower center", ncol=3, fontsize=9.5, frameon=False)
fig.suptitle("ZnBr2 on OM01: change in σ″ across the spectrum — data, agent v3, and the paper's model\n"
             "The paper models 1 Hz only: Δσ″ = a·c_tracer + p·s_Zn. Bottom pair: never fitted by the agent; fitted by the paper at 1 Hz",
             fontsize=12)
fig.tight_layout(rect=(0, 0.06, 1, 0.95))
fig.savefig(f"{OUT_DIR}/paper_spectrum_compare.png", dpi=120)

fig2, ax2 = plt.subplots(1, 4, figsize=(20, 4.6))
for i, pair in enumerate(PAIRS):
    rr = out["rmse_uS_cm"][pair]
    for key, lab, sty in (("agent_v3", "Agent v3 (1 Hz parameters)", dict(color="#F58518", lw=2.2)),
                          ("paper_published", "Paper as published (1 Hz)", dict(color="#4C78A8", lw=2, ls="--")),
                          ("paper_refit_per_f", "Paper structure, refitted per frequency", dict(color="#54A24B", lw=2, ls="-.")),
                          ("no_change", "Predict no change", dict(color="0.5", lw=1.5, ls=":"))):
        ax2[i].semilogx(f, rr[key], label=lab, **sty)
    ax2[i].axvspan(F_MAX, f.max() * 1.2, color="0.85", alpha=0.6, lw=0); ax2[i].axvline(1, color="0.7", ls=":")
    ax2[i].set_xlim(f.min() / 1.2, F_MAX)
    ax2[i].set_ylim(0, 1.1 * max(np.max(np.asarray(rr[k_])[f <= F_MAX]) for k_ in rr)); ax2[i].grid(alpha=0.3, which="both")
    ax2[i].set_title(f"{pair} pair: RMSE over all sweeps after injection", loc="left", fontsize=10)
    ax2[i].set_xlabel("Frequency (Hz)"); ax2[i].set_ylabel("RMSE (µS/cm)")
ax2[0].legend(fontsize=8)
ax2[3].semilogx(f, coef[:, 0], color="#4C78A8", label="a(f): fluid (tracer) term")
ax2[3].semilogx(f, coef[:, 1] / 100, color="#54A24B", label="p(f) / 100: sorbed-Zn term")
ax2[3].axhline(out["paper_published_a_median"], color="#4C78A8", ls=":", label="published a (1 Hz)")
ax2[3].axhline(out["paper_published_p_median"] / 100, color="#54A24B", ls=":", label="published p / 100 (1 Hz)")
ax2[3].axvline(1, color="0.7", ls=":"); ax2[3].set_xlim(f.min() / 1.2, F_MAX)
_k = f <= F_MAX; _v = np.concatenate([coef[_k, 0], coef[_k, 1] / 100]); ax2[3].set_ylim(_v.min() - 0.01, _v.max() + 0.01); ax2[3].grid(alpha=0.3, which="both")
ax2[3].set_title("Paper structure: refitted coefficients", loc="left", fontsize=10); ax2[3].set_xlabel("Frequency (Hz)")
ax2[3].legend(fontsize=8)
fig2.tight_layout()
fig2.savefig(f"{OUT_DIR}/paper_spectrum_rmse.png", dpi=120)
json.dump(out, open(f"{OUT_DIR}/paper_spectrum_compare.json", "w"), indent=1)
print("1 Hz check: refit a, p =", coef[i1], " published a, p =", out["paper_published_a_median"], out["paper_published_p_median"])
for pair in PAIRS:
    rr = out["rmse_uS_cm"][pair]
    sel = [int(np.argmin(np.abs(np.log(f / x)))) for x in (0.1, 1, 10, 100)]
    print(pair, {k: [round(rr[k][s], 3) for s in sel] for k in rr}, "(0.1, 1, 10, 100 Hz)")
