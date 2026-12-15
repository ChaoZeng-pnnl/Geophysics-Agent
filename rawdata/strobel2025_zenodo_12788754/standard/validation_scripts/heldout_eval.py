"""Robustness and held-out evaluation of coupled ZnBr2 parameter sets (section 15).

For each parameter set (a json written by joint_sip_transport_zn_v3.py):
  * Delta-sigma'' at the top, mid and bottom pairs at 0.1, 0.316, 1, 3.16 and 10 Hz. Only 1 Hz entered
    any fit; the other frequencies are held out for every set. A pair not in the set's "fit_pairs" is
    held out at all frequencies; its b is the fitted pairs' mean b (as for the bottom pair).
  * The paper's posterior median Delta-sigma'' (1 Hz) as the independent check.
  * TRANSFER=1: NaBr and CaBr2 outflow with the set's column parameters, species constants refitted.

Calibration per pair uses only that pair's pre-injection sweeps (reference state). Bottom pair: its
Cole-Cole fits do not resolve tau, so tau and c are the mean of the top and mid reference values and m_ref
reproduces its own pre-injection sigma''(1 Hz) (as heldout_coupled.py).

Usage: heldout_eval.py <standard_dir> <out_json> <name>=<set.json> [<name>=<set.json> ...]
"""
import sys, os, json
STD_DIR, OUT_JSON, SET_ARGS = sys.argv[1], sys.argv[2], sys.argv[3:]
sys.argv = [sys.argv[0], STD_DIR, os.path.dirname(os.path.abspath(OUT_JSON))]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
from scipy.optimize import brentq, least_squares
import joint_fit as J
import fluid_only_repeat as F
from tools.sip_column_coupling import calibrate_sip_reference, predict_sip_from_column_state, _cole_cole_imag

X = {"top": 0.0595, "mid": 0.0915, "bot": 0.1215}
K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}
PAPER_IDX = {"top": 0, "mid": 1, "bot": 2}
FREQS = [0.1, 0.316, 1.0, 3.16, 10.0]
REF_FLUID, I0, POROSITY = 808.0, 0.019314887828353448, 0.604
T0 = datetime(2023, 5, 8, 9, 15)
EC = json.load(open(f"{STD_DIR}/fluid_only_v2/fluid_only_v2_summary.json"))["ec_relation_uS_cm"]


def runs(pair):
    """[time], [freq index] sigma'' (uS/cm) from every sweep of the pair, timestamps from filenames' metadata."""
    t, s2 = [], []
    freq = None
    for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        idx = [int(np.argmin(np.abs(np.log(f / fq)))) for fq in FREQS]
        if freq is None:
            freq = [float(f[i]) for i in idx]
        sig = 1.0 / (K_CM[pair] / 100.0 * z) * 1e4
        t.append((datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600)
        s2.append([float(-sig[i] * np.sin(phi[i])) for i in idx])
    o = np.argsort(t)
    return np.asarray(t)[o], np.asarray(s2)[o], freq


import pandas as pd
DATA, CAL = {}, {}
tc = []
for pair in ("top", "mid"):
    fit = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
    fit["sigma0"] = F.sigma0_series(pair)["sigma0_uS_cm"].to_numpy()
    fit["m"] = fit["d_sigma_uS_cm"] / (fit["sigma0"] + fit["d_sigma_uS_cm"])
    pre = fit[fit["peak_in_band"].astype(bool) & np.isfinite(fit["m"]) & (fit["t_h"] < 0)]
    tc.append((float(pre["tau_s"].median()), float(pre["c"].median())))
    CAL[pair] = calibrate_sip_reference(reference_tau_s=tc[-1][0], reference_c=tc[-1][1],
                                        reference_chargeability=float(pre["m"].mean()),
                                        reference_fluid_conductivity_s_m=REF_FLUID * 1e-4, reference_ionic_strength_mol_l=I0,
                                        reference_sigma0_us_cm=float(pre["sigma0"].mean()), porosity=POROSITY)
for pair in X:
    t, s2, freq = runs(pair)
    pre, post = t < 0, t >= 0
    DATA[pair] = dict(th=np.concatenate([[t[pre].mean()], t[post]]),
                      dobs=np.vstack([np.zeros(len(FREQS)), s2[post] - s2[pre].mean(axis=0)]), freq=freq)
# bottom-pair calibration (reference state only)
TAU, C = float(np.mean([a for a, _ in tc])), float(np.mean([b for _, b in tc]))
tb, s2b, _ = runs("bot")
_pre_sig0 = []
for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob("*OM01_ZnBr2-bot_*.csv.meta.json")):
    meta = json.loads(mp.read_text())
    th_ = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
    if th_ < 0:
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        j0 = int(np.argmin(f))
        _pre_sig0.append(float(1.0 / (K_CM["bot"] / 100.0 * z[j0]) * 1e4 * np.cos(phi[j0])))
s0_bot = float(np.mean(_pre_sig0))
s2_bot_1hz = float(s2b[tb < 0, FREQS.index(1.0)].mean())
m_bot = brentq(lambda m: float(_cole_cole_imag(s0_bot, m, TAU, C, 1.0)) - s2_bot_1hz, 1e-6, 0.5)
CAL["bot"] = calibrate_sip_reference(reference_tau_s=TAU, reference_c=C, reference_chargeability=m_bot,
                                     reference_fluid_conductivity_s_m=REF_FLUID * 1e-4, reference_ionic_strength_mol_l=I0,
                                     reference_sigma0_us_cm=s0_bot, porosity=POROSITY)

po = J.po
t_post_h = po["time"].values / 3600
paper_med = {pair: np.nanmedian(po["delta_sigma"].sel(experiment=2).stack(s=("chain", "draw")).values[:, PAPER_IDX[pair], :], axis=1)
             for pair in X}


def rmse(a, b, th):
    m = th >= 0
    return float(np.sqrt(np.mean((a[m] - b[m]) ** 2)))


def evaluate(name, path):
    j = json.load(open(path))
    p = {**json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"], **j["params"]}
    fit_pairs = j.get("fit_pairs", ["top", "mid"])
    q = float(j.get("tau_salinity_exponent", 0.0))   # sets before v3 held tau fixed
    b_fit = {pp: p[f"b_{pp}"] for pp in fit_pairs}
    b = {pp: (b_fit[pp] if pp in b_fit else float(np.mean(list(b_fit.values())))) for pp in X}
    times = sorted(set(np.round(np.concatenate([np.maximum(DATA[pp]["th"][1:] * 3600 + 240, 1.0) for pp in X]), 3)))
    r = J.simulate_cation_exchange(J.build(J.EXPS["ZnBr2"], p, times).model_copy(
        update={"observation_positions_m": [X[pp] for pp in X], "max_wall_time_s": 300.0}))
    if r.solver_status != "ok":
        raise RuntimeError(f"{name}: {r.solver_status}")
    times = np.asarray(times)
    res = {"fit_pairs": fit_pairs, "b_used": b, "tau_salinity_exponent": q, "params": j["params"],
           "cost": j.get("cost"), "rmse_uS_cm": {}, "paper_rmse_1hz_uS_cm": {}, "series_1hz": {}}
    scale = REF_FLUID / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)
    for ip, pair in enumerate(X):
        th = DATA[pair]["th"]
        idx = np.searchsorted(times, np.round(np.maximum(th[1:] * 3600 + 240, 1.0), 3))
        g = lambda sp: np.array(r.aqueous_at_positions_mmol_l[sp])[ip][idx]
        br, me, zn = g("Br"), g("Me"), g("Zn")
        szn = np.array(r.sorbed_at_positions_mmol_g["Zn"])[ip][idx]
        fluid = np.concatenate([[REF_FLUID], (EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)) * scale]) * 1e-4
        ionic = np.concatenate([[I0], I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0])
        theta = np.concatenate([[0.0], 2 * szn / p["smax"]])
        row = {}
        for k, fq in enumerate(FREQS):
            pr = predict_sip_from_column_state(CAL[pair], list(th * 3600), list(fluid), list(ionic), {"Zn": list(theta)},
                                               {"Zn": p["kappa_Zn"]}, b[pair], frequency_hz=DATA[pair]["freq"][k],
                                               tau_salinity_exponent=q)
            d = np.asarray(pr.delta_sigma_imag_us_cm)
            row[f"{fq:g}"] = rmse(d, DATA[pair]["dobs"][:, k], th)
            res.setdefault("series", {}).setdefault(pair, {"t_h": th.tolist()})[f"{fq:g}"] = {
                "observed": DATA[pair]["dobs"][:, k].tolist(), "agent": d.tolist()}
            res.setdefault("rms_observed_change_uS_cm", {}).setdefault(pair, {})[f"{fq:g}"] = rmse(
                np.zeros_like(d), DATA[pair]["dobs"][:, k], th)
            if fq == 1.0:
                res.setdefault("state", {})[pair] = {
                    "t_h": th.tolist(), "fluid_s_m": fluid.tolist(), "sigma0_us_cm": pr.sigma0_us_cm,
                    "chargeability": pr.chargeability,
                    "tau_s": (CAL[pair].reference_tau_s * (fluid / CAL[pair].reference_fluid_conductivity_s_m) ** (-q)).tolist(),
                    "d_sigma_us_cm": (np.asarray(pr.chargeability) * np.asarray(pr.sigma0_us_cm)
                                      / (1 - np.asarray(pr.chargeability))).tolist()}
                dp = np.interp(th, t_post_h, paper_med[pair])
                res["paper_rmse_1hz_uS_cm"][pair] = rmse(dp, DATA[pair]["dobs"][:, k], th)
                res["series_1hz"][pair] = {"t_h": th.tolist(), "observed": DATA[pair]["dobs"][:, k].tolist(),
                                           "agent": d.tolist(), "paper": dp.tolist()}
        res["rmse_uS_cm"][pair] = row
    if os.environ.get("TRANSFER"):
        res["transfer"] = transfer(p)
    return res


SPEC = {"NaBr": ["K_Na", "kd_NaCa"], "CaBr2": ["K_Ca", "K_Mg", "kd_NaCa"]}
BND = {"K_Na": (1e-4, 10), "K_Ca": (1e-4, 10), "K_Mg": (1e-4, 10), "kd_NaCa": (1e-7, 0.01)}


def transfer(p):
    """As heldout_transfer.py: column parameters from the set, species constants refitted."""
    col = {k: p[k] for k in ("porosity", "dispersivity", "smax", "K_Me", "kd_Me")}
    out = {}
    for exp, free in SPEC.items():
        cfg = J.EXPS[exp]
        own = json.load(open(f"{STD_DIR}/transport_fit/single_fit_{exp}_indep.json"))["params"]

        def sim(lx):
            r = J.simulate_cation_exchange(J.build(cfg, dict(col, **dict(zip(free, np.exp(lx)))), cfg["t"]).model_copy(
                update={"max_wall_time_s": 60.0}))
            if r.solver_status != "ok":
                raise RuntimeError(r.solver_status)
            return {sp: np.array(r.outflow_mmol_l[sp]) for sp in cfg["obs"]}

        def res(lx):
            try:
                s = sim(lx)
            except RuntimeError:
                return np.full(sum(len(y) for y in cfg["obs"].values()), 1e3)
            return np.concatenate([(s[sp] - y) / J.SD[sp] for sp, y in cfg["obs"].items()])
        lo = np.log([BND[k][0] for k in free]); hi = np.log([BND[k][1] for k in free])
        sol = least_squares(res, np.clip(np.log([own[k] for k in free]), lo, hi), bounds=(lo, hi), method="trf",
                            max_nfev=20, x_scale="jac", diff_step=1e-3)
        s = sim(sol.x)
        out[exp] = {sp: round(float(np.sqrt(np.mean((s[sp] - y) ** 2))), 3) for sp, y in cfg["obs"].items()}
    return out


out = json.load(open(OUT_JSON)) if os.path.exists(OUT_JSON) else {}
out["_frequencies_hz_used"] = {pp: DATA[pp]["freq"] for pp in X}
for arg in SET_ARGS:
    name, path = arg.split("=", 1)
    out[name] = evaluate(name, path)
    e = out[name]
    print(name, {pp: {k: round(v, 3) for k, v in e["rmse_uS_cm"][pp].items()} for pp in X},
          e.get("transfer", ""), flush=True)
    json.dump(out, open(OUT_JSON, "w"), indent=1, default=float)
