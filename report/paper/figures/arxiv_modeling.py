"""arXiv paper, modeling-service figure: the service's main tools run on the ZnBr2 OM01 data
(Strobel et al. 2025, standard format). Tools are imported from Modeling-tool and called as registered.

Parameters of the transport and SIP coupling are the final case-study fit
(rawdata/.../electrical_model/v7_per_pair_tau/sip_coupled_zn_joint_v7_tied_all.json); nothing from the
paper's posterior is used here.

Needs Modeling-tool's dependencies plus xarray, zarr and openpyxl (the validation-script environment):
  <python> report/paper/figures/arxiv_modeling.py
Writes report/paper/arxiv_figures/fig4_modeling_service.png and report/paper/figures/out_arxiv/modeling.json.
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
REPLOT = "--replot" in sys.argv
sys.argv = [sys.argv[0], str(STD), "/tmp"]               # joint_fit reads STD_DIR from argv
import joint_fit as J  # noqa: E402
from tools.bulk_fluid import fluid_from_bulk_conductivity  # noqa: E402
from tools.cation_exchange_transport import simulate_cation_exchange  # noqa: E402
from tools.inverse import fluid_state_from_conductivity  # noqa: E402
from tools.sip_column_coupling import (calibrate_sip_reference_spectrum,  # noqa: E402
                                       predict_sip_spectrum_from_column_state)

import arxiv_style as S  # noqa: E402

FIT = json.loads((STD / "electrical_model/v10_meter/sip_coupled_zn_joint_v7_all.json").read_text())
BASE = json.loads((STD / "transport_fit/single_fit_ZnBr2_indep.json").read_text())["params"]
P = {**BASE, **{k: v for k, v in FIT["params"].items() if k in BASE}}
E = FIT["params"]
X = {"top": 0.0595, "mid": 0.0915, "bot": 0.1215}
K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}
F_MAX = {"top": 50.0, "mid": 50.0, "bot": 5.0}
METER = 1.357                                        # effluent EC meter factor, from 4 pre-injection samples
REF_FLUID, I0 = 808.0 * METER, 0.019314887828353448
T0 = datetime(2023, 5, 8, 9, 15)
RUNS = STD / "ZnBr2_OM01"
OUTJ = HERE / "out_arxiv" / "modeling.json"
NETJ = HERE / "out_arxiv" / "network.json"          # from arxiv_network.py (Modeling-tool environment, has OpenPNM)


def read_run(path):
    lines = path.read_text(errors="replace").splitlines()
    i = next(k for k, ln in enumerate(lines) if ln.startswith("X_Value"))
    df = pd.read_csv(io.StringIO("\n".join(lines[i:]))).dropna(axis=1, how="all")
    return df["Frequency[Hz]"].to_numpy(float), df["Phase_Shift[rad]"].to_numpy(float), df["Impedance[Ohms]"].to_numpy(float)


def sweeps(pair):
    t, s2, s0 = [], [], []
    for meta in sorted(RUNS.glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        m = json.loads(meta.read_text())
        f, ph, zm = read_run(Path(str(meta)[: -len(".meta.json")]))
        sig = 1.0 / (K_CM[pair] / 100.0 * zm) * 1e4
        t.append((datetime.fromisoformat(m["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600)
        s2.append(-sig * np.sin(ph))
        j = int(np.argmin(f)); s0.append(sig[j] * np.cos(ph[j]))
    o = np.argsort(t)
    return np.asarray(t)[o], np.asarray(s2)[o], np.asarray(s0)[o], f


def analysis_ec(outflow):
    """PHREEQC conductance (20 C) of each effluent analysis, NO3 set to balance charge. Validated against the
    meter (factor from pre-injection samples, 4.7 % on the rest) in panel b."""
    from tools.phreeqc_tools import _engine, _DATABASE
    eng = _engine(_DATABASE)
    out = []
    for _, row in outflow.iterrows():
        g = lambda c: max(float(row[c]), 0.0) if pd.notna(row[c]) else 0.0  # noqa: E731
        rec = {"Ca": g("Ca_mmol_L"), "Mg": g("Mg_mmol_L"), "Na": g("Na_mmol_L"), "K": g("K_mmol_L"), "Zn": g("Zn_mmol_L"),
               "Br": g("Br_mmol_L"), "Cl": g("Cl_mmol_L"), "F": g("F_mmol_L"), "S(6)": g("SO4_mmol_L")}
        rec["N(5)"] = 2 * (rec["Ca"] + rec["Mg"] + rec["Zn"]) + rec["Na"] + rec["K"] - (rec["Br"] + rec["Cl"] + rec["F"] + 2 * rec["S(6)"])
        if rec["N(5)"] <= 0:
            raise ValueError(f"{row['sample_name']}: anions exceed cations; cannot balance with NO3.")
        sol = eng.add_solution({"units": "mmol/l", "temp": 20.0, "pH": 7.0, **{k: v for k, v in rec.items() if v > 0}})
        out.append(float(sol.sc)); sol.forget()
    return np.array(out)


def main():
    res = {}
    outflow = pd.read_csv(RUNS / "20230508_OM01_ZnBr2-outflow.csv")
    t_out = np.array([((pd.Timestamp(a) + (pd.Timestamp(b) - pd.Timestamp(a)) / 2) - pd.Timestamp(T0)).total_seconds() / 3600
                      for a, b in zip(outflow.timestamp, outflow.sampling_stop)])
    ec_out = outflow.EC_uS_cm.to_numpy(float) * METER   # meter correction (VALIDATION_SUMMARY 22b; panel b derives it)
    pre_ec = ec_out[t_out < 3.5]
    ec_an = analysis_ec(outflow)                         # independent check: EC of the ion analyses

    # (a) pore fluid from bulk sigma' per sweep, anchored on the pre-injection mean, checked on effluent windows
    SW = {p: sweeps(p) for p in X}
    res["fluid"] = {}
    for pair, (t, s2, s0, f) in SW.items():
        pre = t < 0
        labels = ["pre"] + [f"{x:.2f}" for x in t[~pre]]
        sb = [float(s0[pre].mean())] + list(s0[~pre])
        chk = (t_out > 15) & (t_out < 47)                 # saline plateau: pore water uniform along the column
        lab_chk = [labels[1 + int(np.argmin(np.abs(t[~pre] - x)))] for x in t_out[chk]]
        r = fluid_from_bulk_conductivity(labels, sb, 0, float(pre_ec.mean()), float(pre_ec.std(ddof=1)),
                                         check_labels=lab_chk, check_fluid_us_cm=list(ec_an[chk]),
                                         check_fluid_std_us_cm=list(np.hypot(0.047 * ec_an[chk], pre_ec.std(ddof=1))))
        res["fluid"][pair] = {"t_h": [float(t[pre].mean())] + list(t[~pre]),
                              "fluid_us_cm": [s.fluid_conductivity_us_cm for s in r.stages],
                              "fluid_std": [s.fluid_conductivity_std_us_cm for s in r.stages],
                              "ionic_nacl_eq": [s.ionic_strength_mol_l for s in r.stages],
                              "F": r.apparent_formation_factor, "F_std": r.apparent_formation_factor_std,
                              "checks": [c.model_dump() for c in r.checks]}
        print(pair, "F %.2f ± %.2f; checks consistent %d/%d" % (r.apparent_formation_factor, r.apparent_formation_factor_std,
                                                               sum(c.consistent for c in r.checks), len(r.checks)), flush=True)
    res["outflow_ec"] = {"t_h": t_out.tolist(), "ec": ec_out.tolist(), "ec_analysis": ec_an.tolist()}

    # (c, d) transport with exchange: outflow and the state at the electrodes
    tg = np.arange(0.25, 95.0, 0.25) * 3600
    cfg = J.EXPS["ZnBr2"]
    r = simulate_cation_exchange(J.build(cfg, P, list(tg)).model_copy(
        update={"observation_positions_m": list(X.values()), "max_wall_time_s": 120.0}))
    if r.solver_status != "ok":
        raise RuntimeError(r.solver_status)
    res["transport"] = {"t_h": (tg / 3600).tolist(), "outflow": {k: list(v) for k, v in r.outflow_mmol_l.items()},
                        "obs_t_h": (np.asarray(cfg["t"]) / 3600).tolist(),
                        "obs": {k: list(map(float, v)) for k, v in cfg["obs"].items()}, "electrodes": {}}
    for i, pair in enumerate(X):
        g = lambda sp: np.array(r.aqueous_at_positions_mmol_l[sp])[i]  # noqa: E731
        szn = np.array(r.sorbed_at_positions_mmol_g["Zn"])[i]
        br, me, zn = g("Br"), g("Me"), g("Zn")
        res["transport"]["electrodes"][pair] = {
            "theta_zn": (2 * szn / P["smax"]).tolist(), "Br": br.tolist(), "Me": me.tolist(), "Zn": zn.tolist(),
            "ionic_from_ions": (I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0).tolist()}

    # (e) reference-spectrum calibration per pair (bottom: shape from top and mid, band to 5 Hz)
    cal, res["calibration"] = {}, {}
    for pair in ("top", "mid", "bot"):
        t, s2, s0, f = SW[pair]
        pre = t < 0
        kw = {}
        if pair == "bot":
            kw = dict(fixed_median_radius_m=float(np.exp(np.mean([np.log(cal[p].median_pore_radius_m) for p in ("top", "mid")]))),
                      fixed_ln_width=float(np.mean([cal[p].ln_width for p in ("top", "mid")])))
        cal[pair] = calibrate_sip_reference_spectrum(list(f), list(s2[pre].mean(axis=0)), reference_sigma0_us_cm=float(s0[pre].mean()),
                                                     reference_fluid_conductivity_s_m=REF_FLUID * 1e-4,
                                                     reference_ionic_strength_mol_l=I0, max_frequency_hz=F_MAX[pair], **kw)
        fg = np.logspace(-1, 3, 120)
        model = predict_sip_spectrum_from_column_state(cal[pair], [0.0], list(fg), [REF_FLUID * 1e-4], [I0], {}, {}, 0.0)
        res["calibration"][pair] = {"freq_hz": f.tolist(), "measured": s2[pre].mean(axis=0).tolist(),
                                    "measured_sd": s2[pre].std(axis=0, ddof=1).tolist(), "grid_hz": fg.tolist(),
                                    "model": model.sigma_imag_us_cm[0], "median_r_m": cal[pair].median_pore_radius_m,
                                    "ln_width": cal[pair].ln_width, "rmse": cal[pair].rmse_us_cm,
                                    "f_max": F_MAX[pair], "excluded_hz": cal[pair].frequencies_excluded_hz,
                                    "width_fixed": cal[pair].width_fixed}

    # (f) signatures: fluid change alone, Zn on the sites alone, both (mid pair, final parameters, at equilibrium)
    ie = list(X).index("mid")
    k30 = int(np.argmin(np.abs(tg / 3600 - 30.0)))
    el = res["transport"]["electrodes"]["mid"]
    fluid30 = float(np.interp(30.0, res["fluid"]["mid"]["t_h"], res["fluid"]["mid"]["fluid_us_cm"])) * 1e-4
    i30 = float(el["ionic_from_ions"][k30])
    fg = np.logspace(-1, np.log10(50), 80)
    states = {"fluid only (30 h water, no Zn on sites)": (fluid30, i30, 0.0),
              "Zn on sites only (θ = 0.8, reference water)": (REF_FLUID * 1e-4, I0, 0.8),
              "both": (fluid30, i30, 0.8)}
    ref = predict_sip_spectrum_from_column_state(cal["mid"], [0.0], list(fg), [REF_FLUID * 1e-4], [I0], {"Zn": [0.0]},
                                                 {"Zn": E["kappa_Zn"]}, E["b_mid"])
    res["signatures"] = {"grid_hz": fg.tolist(), "curves": {}}
    for lab, (fl, ion, th) in states.items():
        pr = predict_sip_spectrum_from_column_state(cal["mid"], [0.0], list(fg), [fl], [ion], {"Zn": [th]}, {"Zn": E["kappa_Zn"]},
                                                    E["b_mid"], tau_salinity_exponent=E["q_mid"],
                                                    tau_site_sensitivity={"Zn": E["tau_lambda_Zn"]})
        res["signatures"]["curves"][lab] = (np.array(pr.sigma_imag_us_cm[0]) - np.array(ref.sigma_imag_us_cm[0])).tolist()

    # (b) PHREEQC: NaCl-equivalent ionic strength of the derived fluid vs the ionic strength of the simulated ions
    res["phreeqc"] = {"ec_grid": [], "i_grid": []}
    for ec in np.linspace(500, 2600, 15):
        fs = fluid_state_from_conductivity(float(ec), temperature_c=20.0)
        res["phreeqc"]["ec_grid"].append(float(ec)); res["phreeqc"]["i_grid"].append(fs.ionic_strength_mol_l)
    extras(res)
    OUTJ.parent.mkdir(exist_ok=True)
    OUTJ.write_text(json.dumps(res, indent=1, default=float))
    plot(res)


def extras(res):
    """(b) PHREEQC with the simulated major ions as the recipe; (e) the two-population calibration (tested in
    VALIDATION_SUMMARY section 20: fits the reference better, predicts the changes worse; not used in Figs 5-8)."""
    d, el = res["fluid"]["mid"], res["transport"]["electrodes"]["mid"]
    tt = np.array(res["transport"]["t_h"])
    comp_i, comp_ec = [], []
    for th, ec in list(zip(d["t_h"], d["fluid_us_cm"]))[::3]:
        me, zn, br = (float(np.interp(th, tt, el[k])) for k in ("Me", "Zn", "Br"))
        recipe = {"Ca": me, "Zn": max(zn, 0.0), "Br": max(br, 0.0), "Cl": max(2 * (me + zn) - br, 0.0)}
        fs = fluid_state_from_conductivity(float(ec), temperature_c=20.0, composition_mmol_l=recipe)
        comp_ec.append(float(ec)); comp_i.append(fs.ionic_strength_mol_l)
    # Effluent samples with full analyses: PHREEQC on the analysis as measured (I and predicted EC), and the tool
    # with the analysis as recipe, scaled to the measured EC. NO3 is set to balance charge (its analyses scatter).
    from tools.phreeqc_tools import _engine, _DATABASE
    eng = _engine(_DATABASE)
    oc = pd.read_csv(RUNS / "20230508_OM01_ZnBr2-outflow.csv")
    eff = {"ec": [], "i_analysis": [], "sc_analysis": [], "i_recipe": [], "i_nacl": [], "pre": []}
    recs = []
    for _, row in oc.iterrows():
        g = lambda c: max(float(row[c]), 0.0) if c in row and pd.notna(row[c]) else 0.0  # noqa: E731
        rec = {"Ca": g("Ca_mmol_L"), "Mg": g("Mg_mmol_L"), "Na": g("Na_mmol_L"), "K": g("K_mmol_L"), "Zn": g("Zn_mmol_L"),
               "Br": g("Br_mmol_L"), "Cl": g("Cl_mmol_L"), "F": g("F_mmol_L"), "S(6)": g("SO4_mmol_L")}
        rec["N(5)"] = 2 * (rec["Ca"] + rec["Mg"] + rec["Zn"]) + rec["Na"] + rec["K"] - (rec["Br"] + rec["Cl"] + rec["F"] + 2 * rec["S(6)"])
        ec = g("EC_uS_cm")
        if rec["N(5)"] <= 0 or ec <= 0:
            continue
        sol = eng.add_solution({"units": "mmol/l", "temp": 20.0, "pH": 7.0, **{k: v for k, v in rec.items() if v > 0}})
        eff["i_analysis"].append(float(sol.I)); eff["sc_analysis"].append(float(sol.sc)); sol.forget()
        eff["ec"].append(ec); eff["pre"].append(rec["Br"] < 0.5 and len(recs) < 4); recs.append(rec)
    ec_a, sc_a, pre = np.array(eff["ec"]), np.array(eff["sc_analysis"]), np.array(eff["pre"])
    k = float(np.median(sc_a[pre] / ec_a[pre]))          # meter factor from pre-injection background only
    eff["meter_factor"] = k
    eff["heldout_rel_err_sc"] = float(np.median(np.abs(sc_a[~pre] / (k * ec_a[~pre]) - 1)))
    for corr, key_r, key_n in ((1.0, "i_recipe", "i_nacl"), (k, "i_recipe_corr", "i_nacl_corr")):
        eff[key_r], eff[key_n] = [], []
        for ec, rec in zip(ec_a, recs):
            eff[key_r].append(fluid_state_from_conductivity(float(corr * ec), temperature_c=20.0, composition_mmol_l=rec).ionic_strength_mol_l)
            eff[key_n].append(fluid_state_from_conductivity(float(corr * ec), temperature_c=20.0).ionic_strength_mol_l)
    ia = np.array(eff["i_analysis"])
    for key in ("i_recipe", "i_nacl", "i_recipe_corr", "i_nacl_corr"):
        eff["err_" + key] = float(np.median(np.abs(np.array(eff[key])[~pre] / ia[~pre] - 1)))
    print("meter factor %.3f; held-out EC error %.3f; I error (held out) recipe %.3f -> %.3f, NaCl %.3f -> %.3f" % (
        k, eff["heldout_rel_err_sc"], eff["err_i_recipe"], eff["err_i_recipe_corr"], eff["err_i_nacl"], eff["err_i_nacl_corr"]), flush=True)
    res["phreeqc"]["effluent"] = eff
    res["phreeqc"]["composition"] = {"ec": comp_ec, "i": comp_i,
                                     "recipe": "Ca(=Ca+Mg), Zn, Br from transport at the mid electrode; Cl balances charge"}
    for pair in ("top", "mid", "bot"):
        t, s2, s0, f = sweeps(pair)
        pre = t < 0
        c2 = calibrate_sip_reference_spectrum(list(f), list(s2[pre].mean(axis=0)), reference_sigma0_us_cm=float(s0[pre].mean()),
                                              reference_fluid_conductivity_s_m=REF_FLUID * 1e-4,
                                              reference_ionic_strength_mol_l=I0, max_frequency_hz=F_MAX[pair], n_populations=2)
        fg = np.array(res["calibration"][pair]["grid_hz"])
        m2 = predict_sip_spectrum_from_column_state(c2, [0.0], list(fg), [REF_FLUID * 1e-4], [I0], {}, {}, 0.0)
        res["calibration"][pair]["two_pop"] = {"model": m2.sigma_imag_us_cm[0], "rmse": c2.rmse_us_cm}
    cc = {}                                              # Cole-Cole-shaped distribution; bot borrows the shape, as in the fit
    for pair in ("top", "mid", "bot"):
        t, s2, s0, f = sweeps(pair); pre = t < 0
        kw = dict(reference_sigma0_us_cm=float(s0[pre].mean()), reference_fluid_conductivity_s_m=REF_FLUID * 1e-4,
                  reference_ionic_strength_mol_l=I0, max_frequency_hz=F_MAX[pair], distribution="cole_cole")
        if pair == "bot":
            kw.update(fixed_median_radius_m=float(np.exp(np.mean([np.log(cc[p].median_pore_radius_m) for p in ("top", "mid")]))),
                      fixed_ln_width=float(np.mean([cc[p].ln_width for p in ("top", "mid")])))
        cc[pair] = calibrate_sip_reference_spectrum(list(f), list(s2[pre].mean(axis=0)), **kw)
        fg = np.array(res["calibration"][pair]["grid_hz"])
        mc = predict_sip_spectrum_from_column_state(cc[pair], [0.0], list(fg), [REF_FLUID * 1e-4], [I0], {}, {}, 0.0)
        res["calibration"][pair]["cole_cole"] = {"model": mc.sigma_imag_us_cm[0], "rmse": cc[pair].rmse_us_cm,
                                                 "radius_m": cc[pair].median_pore_radius_m, "c": cc[pair].ln_width}
    em = STD / "electrical_model"
    res["tradeoff"] = {n: {"hold": json.load(open(em / d / f"sip_coupled_zn_joint_v7_{h}.json"))["cost"]}
                       for n, d, h in (("lognormal", "v10_meter", "hold"), ("2 populations", "v8_two_population", "hold_b"),
                                       ("Cole-Cole", "v11_cole_cole", "hold"))}


def plot(res):
    plt, C = S.plt, S.C
    fig, ax = plt.subplots(3, 3, figsize=(S.FULL_W, 7.9))

    a = ax[0, 0]
    for pair, d in res["fluid"].items():
        a.plot(d["t_h"], d["fluid_us_cm"], ".", ms=1.5, color=C[pair], label=f"{pair}, F {d['F']:.2f}")
    oe = res["outflow_ec"]
    a.plot(oe["t_h"], oe["ec_analysis"], "s", ms=2.6, mfc="white", color=C["data"], label="effl. analyses")
    nc = sum(c["consistent"] for d in res["fluid"].values() for c in d["checks"])
    nt = sum(len(d["checks"]) for d in res["fluid"].values())
    a.text(0.97, 0.97, f"plateau checks: {nc}/{nt} consistent", transform=a.transAxes, ha="right", va="top", fontsize=6)
    S.shade_injection(a)
    a.set_xlabel("Time (h)"); a.set_ylabel("Pore-fluid conductivity (µS/cm)")
    a.set_title("Pore fluid from bulk σ′", loc="left")
    a.legend(fontsize=6, markerscale=1.3, loc="upper left", bbox_to_anchor=(0.66, 0.74), handletextpad=0.2,
             borderaxespad=0.2, framealpha=0.9)
    S.tag(a, "a")

    a = ax[0, 1]
    ph = res["phreeqc"]; ef = ph["effluent"]
    ec = np.array(ef["ec"]); k = ef["meter_factor"]; ia = np.array(ef["i_analysis"]) * 1e3
    a.plot([0, 50], [0, 50], color=S.MUTED, lw=0.8)
    a.plot(ia, np.array(ef["i_recipe_corr"]) * 1e3, "o", ms=2.6, color=C["agent"], label="effluent samples")
    a.text(0.97, 0.04, f"ion recipe, meter factor {k:.2f}\nheld-out median error {100 * ef['err_i_recipe_corr']:.0f} %",
           transform=a.transAxes, ha="right", va="bottom", fontsize=6)
    a.set_xlabel("I from full analysis (mmol/L)"); a.set_ylabel("I from the tool (mmol/L)")
    a.set_xlim(0, 48); a.set_ylim(0, 48); a.set_aspect("equal", adjustable="datalim")
    a.set_title("PHREEQC fluid state vs effluent", loc="left"); a.legend(fontsize=6, loc="upper left")
    S.tag(a, "b")

    a = ax[0, 2]
    tr = res["transport"]
    for sp, col, lab in (("Br", C["paper_refit"], "Br⁻"), ("Me", C["agent"], "Ca²⁺+Mg²⁺")):
        a.plot(tr["t_h"], tr["outflow"][sp], "-", color=col, label=f"{lab} model")
        a.plot(tr["obs_t_h"], tr["obs"][sp], "o", ms=2.8, mfc="white", color=col, label=f"{lab} data")
    S.shade_injection(a)
    a.set_xlabel("Time (h)"); a.set_ylabel("Outflow (mmol/L)"); a.set_ylim(-1, 35); a.set_yticks(range(0, 31, 5))
    a.set_title("Transport with cation exchange", loc="left")
    a.legend(fontsize=6, ncol=2, loc="upper right", columnspacing=0.6, handlelength=1.2, handletextpad=0.3, borderaxespad=0.1)
    S.tag(a, "c")

    a = ax[1, 0]
    for pair, el in tr["electrodes"].items():
        a.plot(tr["t_h"], el["theta_zn"], "-", color=C[pair], label=f"{pair} electrode")
    S.shade_injection(a)
    a.set_xlabel("Time (h)"); a.set_ylabel("Zn share of exchange sites θ")
    a.set_title("Site state at the electrodes", loc="left"); a.legend(fontsize=6, loc="upper left"); a.set_ylim(-0.03, 1.02)
    S.tag(a, "d")

    a = ax[1, 1]
    lo, hi = np.inf, -np.inf
    rm = []
    for pair, cd in res["calibration"].items():
        f = np.array(cd["freq_hz"]); m = np.array(cd["measured"])
        inb = f <= cd["f_max"]; shown = f <= 100
        a.errorbar(f[inb], m[inb], yerr=np.array(cd["measured_sd"])[inb], fmt="o", ms=2, mfc="white", color=C[pair], lw=0.5)
        a.plot(f[~inb & shown], m[~inb & shown], "x", ms=2.5, color=C[pair], alpha=0.6)
        g = np.array(cd["grid_hz"]); gm = g <= cd["f_max"]
        a.plot(g[gm], np.array(cd["model"])[gm], "-", color=C[pair], lw=1.1)
        lo, hi = min(lo, m[inb].min()), max(hi, m[inb].max())
    a.set_xscale("log"); a.set_ylim(lo - 0.55, hi + 0.45)
    a.set_xlabel("Frequency (Hz)"); a.set_ylabel("Pre-injection σ″ (µS/cm)")
    a.set_title("Reference calibration", loc="left")
    a.plot([], [], "o", ms=2, mfc="white", color=C["data"], label="measured (pre-injection)")
    a.plot([], [], "-", color=C["data"], lw=1.1, label="calibrated model")
    a.plot([], [], "x", ms=2.5, color=C["data"], alpha=0.6, label="above QC limit, not fitted")
    a.legend(fontsize=6, loc="lower left", handlelength=1.6)
    cal = res["calibration"]
    a.text(0.03, 0.97, "RMSE (µS/cm)\n" + "\n".join(f"{p}: {cal[p]['rmse']:.2f}" for p in cal),
           transform=a.transAxes, ha="left", va="top", fontsize=6)
    S.tag(a, "e")

    a = ax[1, 2]
    sg = res["signatures"]
    names = {"fluid only": C["paper_refit"], "Zn on sites only": C["agent"], "both": C["data"]}
    for (lab, cur), (short, col) in zip(sg["curves"].items(), names.items()):
        a.plot(sg["grid_hz"], cur, "--" if short == "both" else "-", color=col, label=short)
    a.axhline(0, color=S.MUTED, lw=0.8)
    a.set_xscale("log"); a.set_xlabel("Frequency (Hz)"); a.set_ylabel("Predicted Δσ″ (µS/cm)")
    a.set_title("Fluid vs surface signatures", loc="left"); a.legend(fontsize=6, loc="upper left")
    S.tag(a, "f")

    plot_network(json.loads(NETJ.read_text()), ax[2], fig)
    fig.tight_layout(w_pad=1.5, h_pad=1.6)
    S.save(fig, "fig4_modeling_service")


def plot_network(nw, axs, fig):
    plt, C = S.plt, S.C
    from matplotlib.collections import LineCollection
    gm = nw["geometry"]
    xy = np.asarray(gm["pore_coords_m"])[:, :2] * 1e3
    rp, rt = np.asarray(gm["pore_radius_m"]), np.asarray(gm["throat_radius_m"])
    v = np.asarray(gm["pore_potential"]); cn = np.asarray(gm["throat_conns"])
    a = axs[0]
    seg = np.stack([xy[cn[:, 0]], xy[cn[:, 1]]], axis=1)
    a.add_collection(LineCollection(seg, linewidths=rt / rt.max() * 2.2, colors="#9a9893", zorder=1))
    sc = a.scatter(xy[:, 0], xy[:, 1], s=(rp / rp.max()) ** 2 * 30, c=v, cmap="viridis", zorder=2, lw=0)
    a.set_aspect("equal", adjustable="datalim"); a.set_xlabel("x (mm)"); a.set_ylabel("y (mm)")
    cb = fig.colorbar(sc, ax=a, fraction=0.046, pad=0.02); cb.set_label("Potential (V, 1 V applied)", fontsize=6)
    cb.ax.tick_params(labelsize=6)
    a.set_title("2D pore network, conduction solved", loc="left")
    S.tag(a, "g")

    a = axs[1]
    a.plot(nw["scan_fraction"], nw["scan_F"], "o-", color=C["data"], ms=2.5, lw=1, label="network (OpenPNM)")
    for pair, (fm, fs) in nw["F_measured"].items():
        a.axhspan(fm - fs, fm + fs, color=C[pair], alpha=0.25, lw=0)
        a.axhline(fm, color=C[pair], lw=1, ls="--" if pair == "top" else "-", label=f"{pair}, from data: {fm:.2f}")
    for lab, t in nw["tuned"].items():
        a.plot(t["throat_fraction"], t["F"], "*", color=C["agent"], ms=7, zorder=5)
    a.set_ylim(0, 8); a.set_xlabel("Throat / pore diameter"); a.set_ylabel("Formation factor F")
    a.set_title("Network tuned to the column's F", loc="left"); a.legend(fontsize=6, loc="upper right")
    S.tag(a, "h")

    a = axs[2]
    d = nw["d_eff"]
    # Each pore adds w * 3 Sigma_s / (sigma_w r) to sigma'': the spectrum sees pores weighted by 1/r, not by count.
    lt_net = np.log10(rp ** 2 / (2 * d))
    hn, edges = np.histogram(lt_net, bins=8, weights=1 / rp)
    a.stairs(hn / hn.max(), edges, fill=True, color=C["paper"], alpha=0.8, label="network pores")
    sw_ = nw["cal_ln_width"]; sd = 2 * sw_ / np.log(10)
    mu_n = np.log10(nw["cal_median_r"] ** 2 / (2 * d))          # pore-count median
    mu_p = mu_n - 2 * sw_ ** 2 / np.log(10)                       # 1/r weighting moves ln r by -s^2
    g = np.linspace(-6, 8, 600)
    a.plot(g, np.exp(-0.5 * ((g - mu_p) / sd) ** 2), color=C["agent"], lw=1.4, label="calibrated from σ″ (mid)")
    b_lo, b_hi = np.log10(1 / (2 * np.pi * 50)), np.log10(1 / (2 * np.pi * 0.1))
    a.axvspan(b_lo, b_hi, color="#e2e0da", zorder=0, label="measured band 0.1–50 Hz")
    from scipy.stats import norm
    share = norm.cdf(b_hi, mu_p, sd) - norm.cdf(b_lo, mu_p, sd)
    a.text(0.03, 0.97, f"calibrated peak: $10^{{{mu_p:.1f}}}$ s\n{100 * share:.0f} % of its weight in band", transform=a.transAxes, ha="left", va="top", fontsize=6)
    a.set_xlabel("log₁₀ τ (s),  τ = r²/(2D)"); a.set_ylabel("σ″ weight (peak = 1)"); a.set_ylim(0, 1.6); a.set_yticks([0, 0.5, 1.0])
    a.set_xlim(-6, 4)
    a.set_title("Relaxation times: pores vs data", loc="left"); a.legend(fontsize=6, loc="upper left", bbox_to_anchor=(0.0, 0.86))
    S.tag(a, "i")


if __name__ == "__main__":
    if REPLOT:
        res = json.loads(OUTJ.read_text())
        if "meter_factor" not in res["phreeqc"].get("effluent", {}) or "cole_cole" not in res["calibration"]["mid"]:
            extras(res); OUTJ.write_text(json.dumps(res, indent=1, default=float))
        plot(res)
    else:
        main()
