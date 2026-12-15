"""arXiv paper, case-study figures (Strobel et al. 2025, ZnBr2 on column OM01): the agent's final model,
the paper's published model and the measured data.

  fig5_case_setup.png        column, schedule, measured spectra, outflow chemistry
  fig6_case_time_series.png  change in sigma'' through time, 3 pairs x 3 frequencies
  fig7_case_spectra.png      change spectra at 10, 30 and 80 h, 3 pairs
  fig8_case_evaluation.png   error by frequency, flush window held out, transfer to NaBr and CaBr2

Agent: rawdata/.../electrical_model/v7_per_pair_tau/sip_coupled_zn_joint_v7_tied_all.json (fit on all times),
       .../hold_eval.json (the same model fitted without 48-62 h), electrical_model/heldout_transfer.json,
       out_arxiv/modeling.json (transport run, from arxiv_modeling.py).
Paper: posterior medians from the Zenodo archive (ionex_sip_src), as published and with a(f), p(f) refitted per
       frequency (robustness/paper_spectrum_compare.json).
Needs the validation-script environment (xarray, zarr). Writes PNGs to report/paper/arxiv_figures/ and the
numbers it quotes to report/paper/figures/out_arxiv/case_study.json.
"""
import io
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
STD = ROOT / "rawdata/strobel2025_zenodo_12788754/standard"
sys.path.insert(0, str(ROOT / "Modeling-tool"))
sys.path.insert(0, str(STD / "validation_scripts"))
sys.argv = [sys.argv[0], str(STD), "/tmp"]
import joint_fit as J  # noqa: E402

import arxiv_style as S  # noqa: E402
import matplotlib  # noqa: E402

EM = STD / "electrical_model"
FIT = json.loads((EM / "v7_per_pair_tau/sip_coupled_zn_joint_v7_tied_all.json").read_text())
HOLD = json.loads((EM / "v7_per_pair_tau/hold_eval.json").read_text())
TRANSFER = json.loads((EM / "heldout_transfer.json").read_text())
PJ = json.loads((EM / "robustness/paper_spectrum_compare.json").read_text())
MOD = json.loads((HERE / "out_arxiv/modeling.json").read_text())
PAIRS = ("top", "mid", "bot")
X_CM = {"top": 5.95, "mid": 9.15, "bot": 12.15}
K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}
T0 = datetime(2023, 5, 8, 9, 15)
RUNS = STD / "ZnBr2_OM01"
NUM = {}
plt, C = S.plt, S.C

# ---- the paper's model: posterior medians ---------------------------------------------------------------
po = J.po
tp = po["time"].values / 3600
stk = lambda v, e: po[v].sel(experiment=e).stack(s=("chain", "draw")).values  # noqa: E731
a_d = po["a"].stack(s=("chain", "draw")).values
p_d = po["p"].sel(experiment=2).stack(s=("chain", "draw")).values
TR = np.median(stk("delta_sigma_tracer", 2) / a_d[None, None, :], axis=2)
SO = np.median(stk("delta_sigma_sorbed", 2) / p_d[None, None, :], axis=2)
DS = np.median(stk("delta_sigma", 2), axis=2)
PF, RA, RP = np.asarray(PJ["frequency_hz"]), np.asarray(PJ["paper_refit_a"]), np.asarray(PJ["paper_refit_p"])


def paper_pred(i, th, fr):
    """(published, refitted) Delta sigma'' for pair index i at times th and frequencies fr."""
    idx = [int(np.argmin(np.abs(np.log(PF / x)))) for x in fr]
    pub = np.repeat(np.interp(th, tp, DS[:, i])[:, None], len(fr), axis=1)
    ref = np.interp(th, tp, TR[:, i])[:, None] * RA[idx][None, :] + np.interp(th, tp, SO[:, i])[:, None] * RP[idx][None, :]
    return pub, ref


def paper_outflow(e):
    """Posterior median outflow per species name for experiment e (0 NaBr, 1 CaBr2, 2 ZnBr2)."""
    names = {0: ("Na", "Me"), 1: ("Ca", "Mg"), 2: ("Zn", "Me")}[e]
    c = np.median(stk("c", e), axis=-1)                                   # (time, species: inj, bg)
    cin = np.median(po["c_in_Br"].stack(s=("chain", "draw")).values, axis=-1)
    cin = float(np.atleast_1d(cin)[e]) if np.ndim(cin) else float(cin)
    tr = np.median(stk("tracer", e), axis=-1)
    br = tr * (cin if tr.max() < 1.5 else 1.0)
    return {names[0]: c[:, 0], names[1]: c[:, 1], "Br": br}


def series(pair):
    o = FIT["pairs"][pair]
    return np.asarray(o["series"]["t_h"]), np.asarray(o["frequency_hz"]), np.asarray(o["series"]["observed"]), \
        np.asarray(o["series"]["agent"])


def rmse(a, b):
    return float(np.sqrt(np.mean((np.asarray(a) - np.asarray(b)) ** 2)))


def read_run(path):
    lines = path.read_text(errors="replace").splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.startswith("X_Value"))
    df = pd.read_csv(io.StringIO("\n".join(lines[i:]))).dropna(axis=1, how="all")
    return df["Frequency[Hz]"].to_numpy(float), df["Phase_Shift[rad]"].to_numpy(float), df["Impedance[Ohms]"].to_numpy(float)


def sweep_times(pair):
    return sorted((datetime.fromisoformat(json.loads(m.read_text())["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
                  for m in RUNS.glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json"))


def raw_spectra(pair):
    t, s2 = [], []
    for meta in sorted(RUNS.glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        m = json.loads(meta.read_text())
        f, ph, zm = read_run(Path(str(meta)[: -len(".meta.json")]))
        t.append((datetime.fromisoformat(m["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600)
        s2.append(-(1.0 / (K_CM[pair] / 100.0 * zm)) * 1e4 * np.sin(ph))
    o = np.argsort(t)
    return np.asarray(t)[o], np.asarray(s2)[o], f


# ---- Figure 5: setup and data ---------------------------------------------------------------------------
def fig5():
    fig = plt.figure(figsize=(S.FULL_W, 4.6))
    gs = fig.add_gridspec(2, 2, height_ratios=[0.8, 1.2], hspace=0.55, wspace=0.40)

    a = fig.add_subplot(gs[0, 0]); a.set_axis_off(); a.set_xlim(-4.6, 23.2); a.set_ylim(-3.2, 3.6)
    a.add_patch(plt.Rectangle((0, -1), 18.6, 2, fc="#f4f1ea", ec=S.MUTED, lw=1))
    a.annotate("", xy=(-0.1, 0), xytext=(-4.2, 0), arrowprops=dict(arrowstyle="->", color=S.INK2))
    a.annotate("", xy=(22.8, 0), xytext=(18.7, 0), arrowprops=dict(arrowstyle="->", color=S.INK2))
    a.text(-2.15, 0.25, "inflow", ha="center", va="bottom", fontsize=6.5)
    a.text(21.1, 0.25, "outflow", ha="center", va="bottom", fontsize=6.5)
    for pair in PAIRS:
        x = X_CM[pair]
        for dx in (-0.45, 0.45):
            a.plot([x + dx] * 2, [-1, 1], color=C[pair], lw=1.6)
        a.text(x, 1.2, pair, ha="center", va="bottom", fontsize=6.5, color=C[pair], fontweight="bold")
    a.text(9.3, 2.1, "centres x = 5.95 / 9.15 / 12.15 cm;  k = 2.00 / 2.14 / 2.28 cm", ha="center", va="bottom",
           fontsize=6, color=S.INK2)
    a.text(9.3, -1.55, "column OM01, 18.6 cm; Q = 11.3 mL/h", ha="center", va="top", fontsize=6.5)
    a.text(9.3, -2.35, "Ca+Mg 5.1 mM → ZnBr₂ (Zn 10.2, Br 20.3 mM), 0–48 h → Ca+Mg 5.1 mM",
           ha="center", va="top", fontsize=6.0, color=S.INK2)
    a.set_title("Column and electrode pairs", loc="left", fontsize=8)
    S.tag(a, "a")

    a = fig.add_subplot(gs[0, 1])
    S.shade_injection(a, label=True)
    for j, pair in enumerate(PAIRS):
        th = np.asarray(sweep_times(pair))
        a.plot(th, np.full_like(th, 3 - j), "|", ms=6, color=C[pair], mew=0.5)
        nsw = len(th)
    oe = np.asarray(MOD["outflow_ec"]["t_h"])
    a.plot(oe, np.zeros_like(oe), "|", ms=7, color=S.INK, mew=0.8)
    a.set_yticks([3, 2, 1, 0], ["SIP top", "SIP mid", "SIP bot", "outflow"], fontsize=6.5)
    a.set_ylim(-0.8, 3.8); a.set_xlim(-14, 96); a.grid(axis="y", visible=False)
    a.set_xlabel("Time since injection start (h)")
    a.set_title(f"Sampling: {nsw} SIP sweeps per pair, {len(oe)} outflow samples", loc="left", fontsize=8)
    a.legend(fontsize=6, loc="upper right")
    S.tag(a, "b")

    a = fig.add_subplot(gs[1, 0])
    t, s2, f = raw_spectra("mid")
    pre = s2[t < 0].mean(axis=0)
    band = f <= 50.0                                     # mid-pair QC band; 50-1000 Hz is excluded and logged
    cmap = plt.get_cmap("viridis"); norm = matplotlib.colors.Normalize(0, 85)
    for tc in (5, 10, 20, 30, 45, 52, 56, 60, 80):
        k = int(np.argmin(np.abs(t - tc)))
        a.semilogx(f[band], (s2[k] - pre)[band], "-", lw=1.0, color=cmap(norm(tc)))
    a.axhline(0, color=S.MUTED, lw=0.8)
    a.set_xlim(0.09, 55)
    a.set_xlabel("Frequency (Hz)"); a.set_ylabel("Measured Δσ″, mid pair (µS/cm)")
    a.set_title("Change spectra: shape changes, not only level", loc="left", fontsize=8)
    cb = fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap), ax=a, fraction=0.05, pad=0.02)
    cb.set_label("Time (h)", fontsize=6.5, labelpad=2); cb.ax.tick_params(labelsize=6)
    a.text(0.03, 0.97, "QC band 0.1–50 Hz", transform=a.transAxes, va="top", fontsize=6, color=S.INK2)
    S.tag(a, "c")

    a = fig.add_subplot(gs[1, 1])
    tr = MOD["transport"]; pp = paper_outflow(2)
    for sp, col, lab in (("Br", C["paper_refit"], "Br⁻"), ("Me", C["agent"], "Ca²⁺+Mg²⁺")):
        a.plot(tr["obs_t_h"], tr["obs"][sp], "o", ms=3, mfc="white", color=col, label=f"{lab} measured")
        a.plot(tr["t_h"], tr["outflow"][sp], "-", color=col, label=f"{lab} agent")
        a.plot(tp, pp[sp], "--", color=col, lw=1, alpha=0.8, label=f"{lab} paper")
        NUM[f"outflow_rmse_{sp}"] = {"agent": rmse(np.interp(tr["obs_t_h"], tr["t_h"], tr["outflow"][sp]), tr["obs"][sp]),
                                     "paper": rmse(np.interp(tr["obs_t_h"], tp, pp[sp]), tr["obs"][sp])}
    S.shade_injection(a)
    a.set_xlabel("Time since injection start (h)"); a.set_ylabel("Outflow (mmol/L)"); a.set_ylim(-1, 32); a.set_xlim(-3, 96)
    a.set_title("Outflow chemistry: both models", loc="left", fontsize=8)
    a.text(0.985, 0.47, "RMSE (mmol/L)\nagent / paper\n" + "\n".join(
        f"{lab}: {NUM[f'outflow_rmse_{sp}']['agent']:.2f} / {NUM[f'outflow_rmse_{sp}']['paper']:.2f}"
        for sp, lab in (("Br", "Br⁻"), ("Me", "Ca²⁺+Mg²⁺"))), transform=a.transAxes, ha="right", va="bottom", fontsize=6)
    a.legend(fontsize=6, ncol=2, loc="upper center")
    S.tag(a, "d")
    S.save(fig, "fig5_case_setup")


# ---- Figure 6: through time -----------------------------------------------------------------------------
def fig6():
    fig, ax = plt.subplots(3, 3, figsize=(S.FULL_W, 6.0), sharex=True)
    for i, pair in enumerate(PAIRS):
        th, fr, obs, ag = series(pair)
        pub, ref = paper_pred(i, th, fr)
        for j, fx in enumerate((0.1, 1.0, 10.0 if pair != "bot" else 3.16)):
            k = int(np.argmin(np.abs(np.log(fr / fx))))
            a = ax[i, j]
            S.shade_injection(a)
            a.plot(th, obs[:, k], ".", ms=1.8, color=C["data"], label="measured")
            a.plot(th, pub[:, k], "--", lw=1.1, color=C["paper"], label="paper (published)")
            a.plot(th, ag[:, k], "-", lw=1.4, color=C["agent"], label="agent")
            m = th >= 0
            e = {n: rmse(v[m, k], obs[m, k]) for n, v in (("agent", ag), ("published", pub))}
            NUM[f"ts_rmse_{pair}_{fr[k]:.3g}Hz"] = e
            best = min(e, key=e.get)
            fmt = lambda n: (rf"$\bf{{{e[n]:.2f}}}$" if n == best else f"{e[n]:.2f}")  # noqa: E731
            a.set_title(f"{pair}, {fr[k]:.3g} Hz", loc="left", fontsize=7.5, pad=10)
            a.text(0.0, 1.015, f"RMSE agent {fmt('agent')} · paper {fmt('published')}",
                   transform=a.transAxes, ha="left", va="bottom", fontsize=6, color=S.INK2)
            if j == 0:
                a.set_ylabel("Δσ″ (µS/cm)")
            if i == 2:
                a.set_xlabel("Time (h)")
    h, l = ax[0, 0].get_legend_handles_labels()
    fig.legend(h, l, ncol=4, loc="lower center", fontsize=6.5, bbox_to_anchor=(0.5, 0.012))
    fig.text(0.5, -0.004, "RMSE after injection start (µS/cm), lower in bold. The published paper model is frequency-independent "
             "(calibrated at 1 Hz).", ha="center", fontsize=6, color=S.INK2)
    fig.tight_layout(h_pad=1.1, w_pad=0.9, rect=(0, 0.045, 1, 1))
    S.save(fig, "fig6_case_time_series")


# ---- Figure 7: spectra ----------------------------------------------------------------------------------
def fig7():
    fig, ax = plt.subplots(3, 3, figsize=(S.FULL_W, 6.0))
    times = {"10 h: Zn front at top": 10.0, "30 h: saline plateau": 30.0, "80 h: after flush": 80.0}
    fit_f = FIT["fit_frequencies_hz"]
    for i, pair in enumerate(PAIRS):
        th, fr, obs, ag = series(pair)
        pub, ref = paper_pred(i, th, fr)
        for j, (lab, tc) in enumerate(times.items()):
            a = ax[i, j]; sel = np.abs(th - tc) <= 1.0
            a.errorbar(fr, obs[sel].mean(0), yerr=obs[sel].std(0, ddof=1), fmt="o", ms=2.2, lw=0.5, mfc="white",
                       color=C["data"], label="measured ±1 SD")
            isfit = np.isin(np.round(fr, 3), np.round(fit_f, 3)) | np.array([min(abs(np.log(x / y)) for y in fit_f) < 0.03 for x in fr])
            a.plot(fr[isfit], obs[sel].mean(0)[isfit], "s", ms=4.5, mfc="none", mec=C["data"], mew=0.7, label="fitted frequency")
            a.plot(fr, pub[sel].mean(0), "--", lw=1.1, color=C["paper"], label="paper (published)")
            a.plot(fr, ag[sel].mean(0), "-", lw=1.4, color=C["agent"], label="agent")
            a.axhline(0, color=S.MUTED, lw=0.6); a.set_xscale("log")
            m = obs[sel].mean(0)
            e = {n: rmse(v[sel].mean(0), m) for n, v in (("agent", ag), ("published", pub))}
            NUM[f"spec_rmse_{pair}_{tc:g}h"] = e
            best = min(e, key=e.get)
            fmt = lambda n: (rf"$\bf{{{e[n]:.2f}}}$" if n == best else f"{e[n]:.2f}")  # noqa: E731
            a.set_title(f"{pair} pair", loc="left", fontsize=7.5, pad=10)
            a.text(0.0, 1.015, f"RMSE agent {fmt('agent')} · paper {fmt('published')}",
                   transform=a.transAxes, ha="left", va="bottom", fontsize=6, color=S.INK2)
            if j == 0:
                a.set_ylabel("Δσ″ (µS/cm)")
            if i == 2:
                a.set_xlabel("Frequency (Hz)")
    h, l = ax[0, 0].get_legend_handles_labels()
    order = [l.index(n) for n in ("measured ±1 SD", "fitted frequency", "agent", "paper (published)")]
    fig.legend([h[k] for k in order], [l[k] for k in order], ncol=4, loc="lower center", fontsize=6.5,
               bbox_to_anchor=(0.5, 0.012))
    fig.text(0.5, -0.004, "RMSE of the ±1 h mean spectrum over the QC band (µS/cm), lower in bold. The published paper model is "
             "frequency-independent (calibrated at 1 Hz).",
             ha="center", fontsize=6, color=S.INK2)
    fig.tight_layout(h_pad=1.1, w_pad=0.9, rect=(0, 0.045, 1, 0.965))
    for j, lab in enumerate(times):
        bb = ax[0, j].get_position()
        fig.text(0.5 * (bb.x0 + bb.x1), 0.99, lab.split(": ")[1].capitalize() + f" ({lab.split(':')[0]})",
                 ha="center", va="top", fontsize=8, fontweight="bold", color=S.INK)
    S.save(fig, "fig7_case_spectra")


# ---- Figure 8: evaluation -------------------------------------------------------------------------------
def fig8():
    fig, ax = plt.subplots(1, 3, figsize=(S.FULL_W, 2.6), gridspec_kw={"width_ratios": [1.15, 1, 1.15]})
    a = ax[0]
    band = {}
    for i, pair in enumerate(PAIRS):
        o = FIT["pairs"][pair]; fr = np.asarray(o["frequency_hz"])
        r = o["rmse_uS_cm"]
        a.plot(fr, r["agent_v7"], "-", color=C[pair], lw=1.4, label=f"{pair}, agent")
        a.plot(fr, r["paper_published"], "--", color=C[pair], lw=0.9, label=f"{pair}, paper")
        held = np.asarray(o["held_out_frequency"])
        a.plot(fr[~held], np.asarray(r["agent_v7"])[~held], "s", ms=3, mfc="white", color=C[pair])
        band[pair] = o["band_rmse_uS_cm"]
    a.set_xscale("log"); a.set_xlabel("Frequency (Hz)"); a.set_ylabel("RMSE (µS/cm)")
    a.set_title("Error by frequency (□ fitted)", loc="left"); a.legend(fontsize=6, ncol=2, loc="upper left")
    a.set_ylim(0, 0.55)
    NUM["band_rmse"] = band
    S.tag(a, "a")

    a = ax[1]
    d = HOLD["pairs"]
    groups = [("agent, window\nnot fitted", "v7tied", C["agent"]), ("paper\n(published)", "paper_published", C["paper"])]
    x = np.arange(3); w = 0.36
    for g, (lab, key, col) in enumerate(groups):
        vals = [d[p][key]["window"] for p in PAIRS]
        a.bar(x + (g - 0.5) * w, vals, w, color=col, label=lab.replace("\n", " "))
    NUM["flush_window_rmse"] = {p: {k: d[p][k]["window"] for _, k, _ in groups} for p in PAIRS}
    a.set_xticks(x, PAIRS); a.set_ylabel("RMSE, 48–62 h (µS/cm)")
    a.set_title("Flush window held out", loc="left"); a.legend(fontsize=6, loc="upper left"); a.set_ylim(0, 0.42)
    S.tag(a, "b")

    a = ax[2]
    labels, ag, pa = [], [], []
    for e, (exp, ions) in enumerate((("NaBr", ("Na", "Me", "Br")), ("CaBr2", ("Ca", "Mg", "Br")))):
        cfg = J.EXPS[exp]; pp = paper_outflow(e)
        for ion in ions:
            labels.append(f"{exp.replace('2', '₂')}\n" + {"Na": "Na⁺", "Me": "Ca+Mg", "Ca": "Ca²⁺", "Mg": "Mg²⁺", "Br": "Br⁻"}[ion])
            ag.append(TRANSFER[exp]["v7_tied_all"]["rmse"][ion])
            pa.append(rmse(np.interp(np.asarray(cfg["t"]) / 3600, tp, pp[ion]), cfg["obs"][ion]))
    x = np.arange(len(labels))
    a.bar(x - 0.2, ag, 0.4, color=C["agent"], label="agent: column from ZnBr₂ (predicted)")
    a.bar(x + 0.2, pa, 0.4, color=C["paper"], label="paper: fitted to these data")
    NUM["transfer_rmse"] = {l.replace("\n", " "): {"agent": g, "paper": q} for l, g, q in zip(labels, ag, pa)}
    a.set_xticks(x, labels, fontsize=6); a.set_ylabel("Outflow RMSE (mmol/L)")
    a.set_title("Other experiments, same column", loc="left"); a.legend(fontsize=6, loc="upper left"); a.set_ylim(0, 1.3)
    S.tag(a, "c")
    fig.tight_layout(w_pad=1.2)
    S.save(fig, "fig8_case_evaluation")


if __name__ == "__main__":
    fig5(); fig6(); fig7(); fig8()
    (HERE / "out_arxiv" / "case_study.json").write_text(json.dumps(NUM, indent=1, default=float))
    print(json.dumps({k: v for k, v in NUM.items() if not k.startswith("ts_")}, indent=1, default=float))
