"""arXiv paper, characterization-service figure: the service's main tools run on the ZnBr2 OM01 sweeps
(Strobel et al. 2025, standard format).

The tools are called as deployed (tools.sip_qc.run_kk_check, tools.sip_fitting.auto_select_cole_cole_model,
tools.sigma_imag_fitting.fit_sigma_imag_spectrum_tool). Only their data-store read (_load_single_spectrum) is
replaced by a read of the standard-format CSV, so the figure does not need the cloud store.

Run with the Characterization-tool venv:
  cd Characterization-tool && LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib .venv/bin/python \
      ../report/paper/figures/arxiv_characterization.py
Writes report/paper/arxiv_figures/fig3_characterization_service.png and the panel data to
report/paper/figures/out_arxiv/characterization.json.
"""
import io
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "Characterization-tool"))
import tools.sip_fitting as SF  # noqa: E402
import tools.sip_qc as Q  # noqa: E402
from src.drt.sigma_imag import fit_sigma_imag_spectrum  # noqa: E402
from tools._geometry import resolve_geometric_factor  # noqa: E402
from tools.sigma_imag_fitting import fit_sigma_imag_spectrum_tool  # noqa: E402

import arxiv_style as S  # noqa: E402

RUNS = ROOT / "rawdata/strobel2025_zenodo_12788754/standard/ZnBr2_OM01"
K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}
F_MAX = {"top": 50.0, "mid": 50.0, "bot": 5.0}   # QC band: above it the spectra are instrument coupling (logged, not fitted)
T0 = datetime(2023, 5, 8, 9, 15)          # injection start; SIP clock is GMT, experiment clock GMT+2
DATA = HERE / "out_arxiv" / "characterization.json"
SHOW_PAIR = "mid"
SHOW_T = {"pre-injection": -6.0, "30 h (saline plateau)": 30.0}


def read_run(path):
    lines = path.read_text(errors="replace").splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.startswith("X_Value"))
    df = pd.read_csv(io.StringIO("\n".join(lines[i:]))).dropna(axis=1, how="all")
    f, ph, zm = (df[c].to_numpy(float) for c in ("Frequency[Hz]", "Phase_Shift[rad]", "Impedance[Ohms]"))
    o = np.argsort(f)
    return f[o], ph[o], zm[o]


def sweeps(pair):
    out = []
    for meta in sorted(RUNS.glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        m = json.loads(meta.read_text())
        t = (datetime.fromisoformat(m["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        out.append((t, Path(str(meta)[: -len(".meta.json")])))
    return sorted(out)


def use_spectrum(f, z, name, k_cm):
    """Point the tools' store read at one spectrum."""
    geom = resolve_geometric_factor({"geometric_factor_cm": k_cm})[1]
    loader = lambda *a, **kw: (f, z, -1, {"run_id": name}, geom)  # noqa: E731
    Q._load_single_spectrum = loader
    SF._load_single_spectrum = loader


def compute():
    res = {"pairs": {}, "examples": {}}
    tmp = tempfile.mkdtemp()
    for pair, k in K_CM.items():
        rows = []
        for t, path in sweeps(pair):
            f, ph, zm = read_run(path)
            z = zm * np.exp(1j * ph)
            use_spectrum(f, z, path.name, k)
            kk = Q.run_kk_check(f"strobel_{pair}")
            s2 = -(1.0 / (k / 100.0 * zm)) * 1e4 * np.sin(ph)                # uS/cm
            b = f <= F_MAX[pair]
            sf = fit_sigma_imag_spectrum_tool(list(f[b]), list(s2[b]))
            rows.append({"t_h": t, "kk_passed": kk.passed, "kk_rms_real_pct": kk.rms_residual_real_pct,
                         "kk_rms_imag_pct": kk.rms_residual_imag_pct, "kk_n_valid": kk.n_valid_points,
                         "d_sigma": sf.d_sigma, "d_sigma_std": sf.d_sigma_std, "tau_s": sf.tau_s,
                         "tau_s_std": sf.tau_s_std, "tau_identifiable": sf.tau_is_identifiable,
                         "n_terms": sf.n_terms, "delta_bic_two_terms": sf.delta_bic_two_terms,
                         "sigma_imag_1hz": float(np.interp(0.0, np.log(f), s2))})
        res["pairs"][pair] = rows
        print(pair, len(rows), "sweeps", flush=True)
    return examples(res)


def examples(res):
    """The example sweeps. KK on the full spectrum (it is the QC step); the Cole-Cole order selection and the
    sigma'' fit see only the QC band, as in the agent's sequence (frequencies above it are logged as excluded)."""
    tmp = tempfile.mkdtemp()
    res["examples"] = {}
    for label, tt in SHOW_T.items():
        t, path = min(sweeps(SHOW_PAIR), key=lambda x: abs(x[0] - tt))
        f, ph, zm = read_run(path)
        z = zm * np.exp(1j * ph)
        k = K_CM[SHOW_PAIR]
        use_spectrum(f, z, path.name, k)
        Q.run_kk_check(f"strobel_{SHOW_PAIR}", output_dir=tmp)
        kkj = json.loads(next(Path(tmp).glob(f"*{path.stem}*_kk_*.json")).read_text())
        b = f <= F_MAX[SHOW_PAIR]
        use_spectrum(f[b], z[b], path.name, k)
        sel = SF.auto_select_cole_cole_model(f"strobel_{SHOW_PAIR}", max_elements=4)
        alt_n = 2 if sel.selected_n_elements == 1 else 1             # the runner-up order, for comparison
        alt = SF.fit_cole_cole_model(f"strobel_{SHOW_PAIR}", n_elements=alt_n)
        s2 = -(1.0 / (k / 100.0 * zm)) * 1e4 * np.sin(ph)
        fit = fit_sigma_imag_spectrum(list(f[b]), list(s2[b]))
        one = fit_sigma_imag_spectrum(list(f[b]), list(s2[b]), max_terms=1) if "max_terms" in \
            fit_sigma_imag_spectrum.__code__.co_varnames else None
        fg = np.logspace(np.log10(f.min()), np.log10(F_MAX[SHOW_PAIR]), 200)
        res["examples"][label] = {
            "t_h": t, "file": path.name, "freq_hz": f.tolist(), "phase_mrad": (-ph * 1e3).tolist(),
            "sigma_imag": s2.tolist(),
            "kk": {"freq_hz": kkj["freq_hz"], "res_real_pct": kkj["residuals_pct"]["real"],
                   "res_imag_pct": kkj["residuals_pct"]["imag"], "passed": kkj["passed"]},
            "cole_cole": {"selected": sel.selected_n_elements, "r_inf": sel.r_inf_ohm,
                          "elements": [e.model_dump() for e in sel.elements],
                          "bic": [c.bic for c in sel.all_candidates], "n": [c.n_elements for c in sel.all_candidates],
                          "alt": {"n": alt_n, "r_inf": alt.r_inf_ohm, "elements": [e.model_dump() for e in alt.elements]}},
            "sigma_fit": {"grid_hz": fg.tolist(), "curve": fit.curve(fg).tolist(),
                          "main_only": fit.curve(fg, main_only=True).tolist(),
                          "n_terms": fit.n_terms, "delta_bic": fit.delta_bic_two_terms,
                          "tau_s": fit.tau_s, "tau_identifiable": bool(fit.tau_is_identifiable),
                          "peak_in_band": bool(fit.peak_in_band),
                          "one_term_curve": None if one is None else one.curve(fg).tolist()},
        }
    DATA.parent.mkdir(exist_ok=True)
    DATA.write_text(json.dumps(res, indent=1, default=float))
    return res


def cc_phase(f, r_inf, elements):
    w = 2 * np.pi * np.asarray(f)
    z = r_inf + sum(e["r_ohm"] / (1 + (1j * w * e["tau_s"]) ** e["c"]) for e in elements)
    return -np.angle(z) * 1e3


SHORT = {"pre-injection": "pre-inj.", "30 h": "30 h"}


def plot(res):
    plt, C = S.plt, S.C
    fig, ax = plt.subplots(2, 3, figsize=(S.FULL_W, 4.6))
    pre, mid30 = res["examples"]["pre-injection"], res["examples"]["30 h (saline plateau)"]

    # (a) KK residuals for the two example sweeps
    a = ax[0, 0]
    for ex, col, lab in ((pre, C["data"], "pre-injection"), (mid30, C["agent"], "30 h")):
        a.semilogx(ex["kk"]["freq_hz"], ex["kk"]["res_imag_pct"], "-", color=col, lw=1, label=f"{lab}, imag.")
        a.semilogx(ex["kk"]["freq_hz"], ex["kk"]["res_real_pct"], "--", color=col, lw=1, label=f"{lab}, real")
    a.set_xlabel("Frequency (Hz)"); a.set_ylabel("KK residual (%)")
    a.set_title("KK check (run_kk_check)", loc="left")
    a.set_ylim(-0.03, 0.045); a.set_yticks([-0.02, 0, 0.02]); a.legend(fontsize=6, ncol=2, loc="upper center", columnspacing=0.8, handlelength=1.6)
    S.tag(a, "a")

    # (b) KK over every sweep of every pair
    a = ax[0, 1]
    for pair, rows in res["pairs"].items():
        t = [r["t_h"] for r in rows]; v = [max(r["kk_rms_real_pct"], r["kk_rms_imag_pct"]) for r in rows]
        bad = [i for i, r in enumerate(rows) if not r["kk_passed"]]
        a.semilogy(t, v, ".", ms=2, color=C[pair], label=f"{pair} ({len(rows) - len(bad)}/{len(rows)} pass)")
        if bad:
            a.semilogy([t[i] for i in bad], [v[i] for i in bad], "x", ms=3.5, mew=0.7, color="k")
    a.plot([], [], "x", ms=3.5 / 3, mew=0.7 / 3, color="k", label="fails KK check")   # scaled by markerscale
    S.shade_injection(a)
    a.set_xlabel("Time since injection start (h)"); a.set_ylabel("RMS KK residual (%)")
    a.set_title("KK check on every sweep", loc="left"); a.set_ylim(1e-3, 1e3)
    a.legend(fontsize=6, markerscale=3, ncol=1, loc="upper right", handletextpad=0.2)
    S.tag(a, "b")

    # (c) Cole-Cole model order by BIC, and the selected fit
    a = ax[0, 2]
    for ex, col, lab in ((pre, C["data"], "pre-injection"), (mid30, C["agent"], "30 h")):
        cc = ex["cole_cole"]
        fq = np.asarray(ex["freq_hz"]); bb = fq <= F_MAX[SHOW_PAIR]
        a.semilogx(fq[bb], np.asarray(ex["phase_mrad"])[bb], "o", ms=2.5, color=col, mfc="none", label=f"{SHORT[lab]} data")
        fg = np.logspace(-1, np.log10(F_MAX[SHOW_PAIR]), 200)
        a.semilogx(fg, cc_phase(fg, cc["r_inf"], cc["elements"]), "-", color=col, lw=1.2,
                   label=f"{SHORT[lab]} fit, {cc['selected']} term{'s' if cc['selected'] > 1 else ''}")
        bic = dict(zip(cc["n"], cc["bic"]))
        if "alt" in cc and abs(bic[cc["alt"]["n"]] - bic[cc["selected"]]) < 6:       # show the runner-up only when close
            a.semilogx(fg, cc_phase(fg, cc["alt"]["r_inf"], cc["alt"]["elements"]), "--", color=col, lw=0.9,
                       label=f"{cc['alt']['n']} terms, ΔBIC {bic[cc['alt']['n']] - bic[cc['selected']]:+.1f}")
    a.set_xlabel("Frequency (Hz)"); a.set_ylabel("−Phase (mrad)")
    a.set_title("Cole-Cole order by BIC (auto_select)", loc="left")
    a.set_ylim(0, 9.5); a.legend(fontsize=6, loc="upper left", ncol=1, handlelength=1.4, borderaxespad=0.2)
    ins = a.inset_axes([0.78, 0.64, 0.20, 0.22])
    for ex, col in ((pre, C["data"]), (mid30, C["agent"])):
        b = np.asarray(ex["cole_cole"]["bic"], float)
        ins.plot(ex["cole_cole"]["n"], b - b.min(), "o-", color=col, ms=2.5, lw=0.8)
    ins.set_xticks([1, 2, 3, 4]); ins.set_xlabel("terms", fontsize=6, labelpad=1); ins.set_title("ΔBIC", fontsize=6, pad=2)
    ins.tick_params(labelsize=6)
    S.tag(a, "c")

    # (d) sigma'' spectrum fit and tau identifiability
    a = ax[1, 0]
    for ex, col, lab in ((pre, C["data"], "pre-injection"), (mid30, C["agent"], "30 h")):
        sfit = ex["sigma_fit"]
        fq = np.asarray(ex["freq_hz"]); bb = fq <= F_MAX[SHOW_PAIR]
        a.semilogx(fq[bb], np.asarray(ex["sigma_imag"])[bb], "o", ms=2.5, mfc="none", color=col)
        a.semilogx(sfit["grid_hz"], sfit["curve"], "-", color=col, lw=1.2,
                   label=f"{lab.replace('injection', 'inj.')}: {sfit['n_terms']} term{'s' if sfit['n_terms'] > 1 else ''}, "
                         f"τ {'resolved' if sfit['tau_identifiable'] else 'not resolved'}")
        if sfit["n_terms"] == 2:
            a.semilogx(sfit["grid_hz"], sfit["main_only"], ":", color=col, lw=1)
    a.set_xlabel("Frequency (Hz)"); a.set_ylabel("σ″ (µS/cm)")
    a.plot([], [], ":", color=C["data"], lw=1, label="main term only")
    a.set_title("σ″ fit (fit_sigma_imag_spectrum)", loc="left")
    a.legend(fontsize=6, loc="upper left", handlelength=1.6, borderaxespad=0.2)
    a.set_ylim(0, 3.4)
    S.tag(a, "d")

    # (e) the series: sigma'' at 1 Hz and whether tau is resolved, every sweep
    a = ax[1, 1]
    for pair, rows in res["pairs"].items():
        t = np.array([r["t_h"] for r in rows]); v = np.array([r["sigma_imag_1hz"] for r in rows])
        ok = np.array([r["tau_identifiable"] for r in rows])
        a.plot(t[ok], v[ok], "o", ms=2, color=C[pair], label=f"{pair}: τ resolved {ok.sum()}/{len(ok)}")
        a.plot(t[~ok], v[~ok], "o", ms=2, mfc="none", mew=0.5, color=C[pair])
    S.shade_injection(a)
    a.set_xlabel("Time since injection start (h)"); a.set_ylabel("σ″ at 1 Hz (µS/cm)")
    a.set_title("σ″ at 1 Hz; open: τ not resolved", loc="left"); a.set_ylim(0.7, 3.4)
    a.legend(fontsize=6, loc="upper right", markerscale=1.5, borderaxespad=0.2)
    S.tag(a, "e")

    # (f) repeatability: between-sweep scatter of the pre-injection repeats vs the within-fit error
    a = ax[1, 2]
    names, within, between = [], [], []
    for pair, rows in res["pairs"].items():
        p = [r for r in rows if r["t_h"] < 0]
        d = np.array([r["d_sigma"] for r in p]); ds = np.array([r["d_sigma_std"] or np.nan for r in p])
        names.append(f"{pair}\n(n={len(p)})"); within.append(100 * np.nanmedian(ds / d)); between.append(100 * np.std(d, ddof=1) / np.mean(d))
    x = np.arange(len(names))
    a.bar(x - 0.18, within, 0.36, color=C["paper"], label="within-fit error")
    a.bar(x + 0.18, between, 0.36, color=C["agent"], label="between repeat sweeps")
    for i in x:
        a.text(i + 0.18, between[i], f"×{between[i] / within[i]:.1f}", ha="center", va="bottom", fontsize=6)
    a.set_xticks(x, names); a.set_ylabel("Relative error of Δσ (%)")
    a.set_title("Repeatability: pre-injection repeats", loc="left"); a.legend(fontsize=6, loc="upper left")
    a.set_ylim(0, 265)
    S.tag(a, "f")

    fig.tight_layout(w_pad=2.4, h_pad=1.4)
    S.save(fig, "fig3_characterization_service")
    return {"within_pct": dict(zip(K_CM, within)), "between_pct": dict(zip(K_CM, between))}


if __name__ == "__main__":
    res = json.loads(DATA.read_text()) if (DATA.exists() and os.environ.get("REPLOT")) else compute()
    if os.environ.get("EXAMPLES"):
        res = examples(res)
    print(json.dumps(plot(res), indent=1))
