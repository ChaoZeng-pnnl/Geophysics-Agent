"""ZnBr2 OM01, version 7: per-pair tau law, all three pairs fitted (section 19).
At equal fluid and no Zn (10-35 h) mid and bottom show tau shifts of 0.25 and 0.65, so no tau law shared by the pairs
can fit both. Each pair gets its own salinity exponents above (q_pair) and below (qdn_pair) the reference fluid and
its own b; lambda_Zn and the tau lag stay shared. The bottom pair is therefore fitted, not held out.
Held out instead: the flush window HOLD (default 48-62 h, every pair) and the frequencies not in FIT_F.
Env: TIE_QDN=1 (q_pair on both sides of the reference), E0_JSON (start values of the electrical parameters, JSON), HOLD ("" to fit all times).

Version 6 docstring follows.
ZnBr2 OM01, version 6: as version 5, with the tau law the spectra themselves show (section 18):
  tau factor = relax_{t_tau}[ (sigma_w / sigma_w,ref)^-q * exp(lambda_Zn * theta_Zn) ]
i.e. Zn on the exchange sites shortens the relaxation times, and tau follows its equilibrium value with a
lag t_tau (the 2-3 h flush lag). Two new free parameters: lambda_Zn, t_tau.
FLUID=transport (default): sigma_0 and sigma_w from the transport model (forward prediction).
FLUID=measured: sigma_0 from each pair's measured sigma' (lowest frequency), sigma_w = F sigma_0; the transport
model then supplies the exchange-site state and ionic strength only (fluid confounder removed).

Version 5 docstring follows.
ZnBr2 OM01, version 5: the spectral pore-scale model, fitted to sigma'' at several frequencies.

Changes from version 3 (point, 1 Hz only):
  * sigma'' comes from a sum of Debye relaxations over a lognormal relaxation-time distribution
    (calibrate_sip_reference_spectrum / predict_sip_spectrum_from_column_state), not one Cole-Cole term.
    Median radius, ln-width and Sigma_s,ref are calibrated per pair on that pair's pre-injection spectrum
    (0.1-50 Hz) only.
  * The SIP blocks hold Delta-sigma'' at FIT_F = 0.1, 0.316, 1, 3.16, 10, 31.6 Hz. The other measured
    frequencies up to 50 Hz are held out. Above 50 Hz (top, mid) and 5 Hz (bottom) the spectra are
    dominated by instrument / cable coupling; those bands are excluded and listed in the output (QC).
  * q (all relaxation times scale as (sigma_w / sigma_w,ref)^-q) is free, since the spectra now constrain it.
Free, as before: porosity, s_max, K_Me, K_Zn, kd_Me, kd_Zn, kprecip_Zn, kappa_Zn, b_top, b_mid; plus q.
Each data block (Me, Br, Zn, SIP top, SIP mid) weighted equally. No posterior value of the paper's model
is used; it is the independent check, as published (1 Hz, frequency-independent) and with its structure
refitted at each frequency (paper_spectrum.py).

Held out after the fit: the frequencies not in FIT_F; the bottom pair (median radius and width from the
top and mid calibrations, Sigma_s,ref from its own pre-injection spectrum up to 5 Hz, b = mean of top and mid).

Env: START_JSON (default the v3 point fit), Q0 (start q, default from tau_salinity.json), MAX_NFEV (25),
TAG (default "spectral"), REPLOT (saved json: redraw without refitting).
Usage: joint_sip_transport_zn_v5.py <standard_dir> <out_dir>
"""
import sys, os, json, time
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np
from scipy.optimize import least_squares
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J
import fluid_only_repeat as F
from tools.sip_column_coupling import calibrate_sip_reference_spectrum, predict_sip_spectrum_from_column_state, _debye_spectrum

X = {"top": 0.0595, "mid": 0.0915, "bot": 0.1215}
K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}
FIT_PAIRS = ["top", "mid", "bot"]
SHAPE_PAIRS = ["top", "mid"]
HOLD = [float(v) for v in os.environ.get("HOLD", "48,62").split(",")] if os.environ.get("HOLD", "48,62") else None
F_MAX = {"top": 50.0, "mid": 50.0, "bot": 5.0}
FIT_F = [0.1, 0.316, 1.0, 3.16, 10.0, 31.6]
METER = float(os.environ.get("METER", "1.0"))       # effluent-EC meter factor (VALIDATION_SUMMARY 22b: 1.357)
REF_FLUID, I0 = 808.0 * METER, 0.019314887828353448
SIP_SD, SIP_STRIDE, WALL = 0.05, 2, 40.0
FLUID = os.environ.get("FLUID", "transport")
TAG = os.environ.get("TAG", FLUID)
T0 = datetime(2023, 5, 8, 9, 15)
v2s = json.load(open(f"{STD_DIR}/fluid_only_v2/fluid_only_v2_summary.json"))
EC = v2s["ec_relation_uS_cm"]
cfg = J.EXPS["ZnBr2"]
base = json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"]
FREE = ["porosity", "smax", "K_Me", "K_Zn", "kd_Me", "kd_Zn", "kprecip_Zn"]
LO = {"porosity": 0.45, "smax": 0.02, "K_Me": 1e-4, "K_Zn": 1e-5, "kd_Me": 1e-7, "kd_Zn": 1e-6, "kprecip_Zn": 1e-8}
HI = {"porosity": 0.75, "smax": 0.6, "K_Me": 10, "K_Zn": 10, "kd_Me": 0.01, "kd_Zn": 0.05, "kprecip_Zn": 1e-3}
NF = len(FREE)


def sweeps(pair):
    t, s2, s0 = [], [], []
    for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        sig = 1.0 / (K_CM[pair] / 100.0 * z) * 1e4
        t.append((datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600)
        s2.append(-sig * np.sin(phi))
        j0 = int(np.argmin(f)); s0.append(sig[j0] * np.cos(phi[j0]))
    o = np.argsort(t)
    return np.asarray(t)[o], np.asarray(s2)[o], np.asarray(s0)[o], f


S, CAL = {}, {}
for pair in X:
    t, s2, s0, f = sweeps(pair)
    pre, post = t < 0, t >= 0
    band = f <= F_MAX[pair]
    S[pair] = dict(f=f[band], th=np.concatenate([[t[pre].mean()], t[post]]),
                   dobs=np.vstack([np.zeros(band.sum()), s2[post][:, band] - s2[pre][:, band].mean(axis=0)]),
                   pre_spec=s2[pre].mean(axis=0), f_all=f, s0_pre=float(s0[pre].mean()),
                   excluded=f[~band].tolist(), s0_series=np.concatenate([[s0[pre].mean()], s0[post]]))
    S[pair]["ifit"] = [int(np.argmin(np.abs(np.log(S[pair]["f"] / x)))) for x in FIT_F if x <= F_MAX[pair]]
NPOP = int(os.environ.get("NPOP", "1"))             # 2: two pore populations, each pair calibrated on its own
DIST = os.environ.get("DIST", "lognormal")          # cole_cole: Cole-Cole-shaped radius distribution (one population)
for pair in (list(X) if NPOP == 2 else SHAPE_PAIRS):
    CAL[pair] = calibrate_sip_reference_spectrum(list(S[pair]["f_all"]), list(S[pair]["pre_spec"]),
                                                 reference_sigma0_us_cm=S[pair]["s0_pre"],
                                                 reference_fluid_conductivity_s_m=REF_FLUID * 1e-4,
                                                 reference_ionic_strength_mol_l=I0, max_frequency_hz=F_MAX[pair],
                                                 n_populations=NPOP, distribution=DIST)
if NPOP == 1:
  CAL["bot"] = calibrate_sip_reference_spectrum(
    list(S["bot"]["f_all"]), list(S["bot"]["pre_spec"]), reference_sigma0_us_cm=S["bot"]["s0_pre"],
      reference_fluid_conductivity_s_m=REF_FLUID * 1e-4, reference_ionic_strength_mol_l=I0, max_frequency_hz=F_MAX["bot"],
      fixed_median_radius_m=float(np.exp(np.mean([np.log(CAL[p].median_pore_radius_m) for p in SHAPE_PAIRS]))),
      fixed_ln_width=float(np.mean([CAL[p].ln_width for p in SHAPE_PAIRS])), distribution=DIST)
for p in X:
    print(p, "calibration: median r %.3g m, ln-width %.2f, Sigma_s %.3g S, RMSE %.3f uS/cm %s" % (
        CAL[p].median_pore_radius_m, CAL[p].ln_width, CAL[p].surface_conductance_ref_s, CAL[p].rmse_us_cm, CAL[p].warnings), flush=True)

t_out = np.asarray(cfg["t"], float)
t_sip = {p: np.maximum(S[p]["th"][1:] * 3600 + 240, 1.0) for p in X}
t_all = np.unique(np.round(np.concatenate([t_out] + list(t_sip.values())), 3))
i_out = np.searchsorted(t_all, np.round(t_out, 3))
i_sip = {p: np.searchsorted(t_all, np.round(t_sip[p], 3)) for p in X}
POS = [X[p] for p in X]
STATE = {}
N_FAIL = [0]


ENAMES = ["kappa_Zn", "b_top", "b_mid", "b_bot", "q_top", "q_mid", "q_bot", "qdn_top", "qdn_mid", "qdn_bot",
          "tau_lambda_Zn", "tau_lag_h"]
TIE_QDN = os.environ.get("TIE_QDN") == "1"          # one exponent per pair on both sides of the reference
if TIE_QDN:
    ENAMES = [n for n in ENAMES if not n.startswith("qdn_")]
ELO = {"kappa_Zn": -1.9, "tau_lambda_Zn": -5.0, "tau_lag_h": 0.05}
EHI = {"kappa_Zn": 5.0, "tau_lambda_Zn": 5.0, "tau_lag_h": 30.0}
for n in ENAMES:
    ELO.setdefault(n, 0.0); EHI.setdefault(n, 1.5 if n.startswith("b_") else 4.0)
LOGE = {"tau_lag_h"}
# FREE_SHAPE=1: the reference shape (shared median radius and ln-width, Sigma_s,ref per pair) is fitted jointly with the
# transport and change spectra; the pre-injection spectrum enters as one more data block (VALIDATION_SUMMARY 24).
FREE_SHAPE = os.environ.get("FREE_SHAPE") == "1"
CAL0 = dict(CAL)
if FREE_SHAPE:
    SHAPE_N = ["cal_ln_r", "cal_width"] + [f"cal_ln_ss_{k}" for k in X]
    ENAMES = ENAMES + SHAPE_N
    ELO.update({"cal_ln_r": np.log(1e-6), "cal_width": 0.3, **{f"cal_ln_ss_{k}": np.log(1e-12) for k in X}})
    EHI.update({"cal_ln_r": np.log(1e-1), "cal_width": 4.0, **{f"cal_ln_ss_{k}": np.log(1e-4) for k in X}})


def set_cal(E):
    """Point CAL at the current shape when it is fitted; otherwise leave the separately calibrated one."""
    if not FREE_SHAPE:
        return
    for k in X:
        CAL[k] = CAL0[k].model_copy(update={"median_pore_radius_m": float(np.exp(E["cal_ln_r"])), "ln_width": E["cal_width"],
                                            "surface_conductance_ref_s": float(np.exp(E[f"cal_ln_ss_{k}"]))})


def ref_block(pair):
    c, fb = CAL[pair], S[pair]["f"]
    m = _debye_spectrum([c.reference_sigma0_us_cm], [c.reference_fluid_conductivity_s_m], [c.surface_conductance_ref_s], [1.0],
                        c.median_pore_radius_m, c.ln_width, c.surface_diffusivity_m2_s, fb)[0]
    y = S[pair]["pre_spec"][S[pair]["f_all"] <= F_MAX[pair]]
    return (m - y) / SIP_SD / np.sqrt(len(y))


def unpack(x):
    p = dict(P0)
    p.update({n: float(np.exp(v)) for n, v in zip(FREE, x[:NF])})
    E = {n: float(np.exp(v)) if n in LOGE else float(v) for n, v in zip(ENAMES, x[NF:])}
    if TIE_QDN:
        E.update({f"qdn_{k}": E[f"q_{k}"] for k in X})
    return p, E


def run(p):
    r = J.simulate_cation_exchange(J.build(cfg, p, list(t_all)).model_copy(
        update={"observation_positions_m": POS, "max_wall_time_s": WALL}))
    if r.solver_status != "ok":
        N_FAIL[0] += 1
        raise RuntimeError(r.solver_status)
    return r


def predict(r, p, E, pair, freqs):
    ip = list(X).index(pair)
    g = lambda sp: np.array(r.aqueous_at_positions_mmol_l[sp])[ip][i_sip[pair]]
    br, me, zn = g("Br"), g("Me"), g("Zn")
    szn = np.array(r.sorbed_at_positions_mmol_g["Zn"])[ip][i_sip[pair]]
    scale = REF_FLUID / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)
    fluid = np.concatenate([[REF_FLUID], (EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)) * scale]) * 1e-4
    ionic = np.concatenate([[I0], I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0])
    theta = np.concatenate([[0.0], 2 * szn / p["smax"]])
    pr = predict_sip_spectrum_from_column_state(CAL[pair], list(S[pair]["th"] * 3600), list(freqs), list(fluid), list(ionic),
                                                {"Zn": list(theta)}, {"Zn": E["kappa_Zn"]}, E[f"b_{pair}"], tau_salinity_exponent=E[f"q_{pair}"],
                                                tau_salinity_exponent_below=E[f"qdn_{pair}"],
                                                tau_site_sensitivity={"Zn": E["tau_lambda_Zn"]}, tau_relaxation_time_s=E["tau_lag_h"] * 3600,
                                                tau_shift_population=int(os.environ["TAU_POP"]) if os.environ.get("TAU_POP") else None,
                                                measured_sigma0_us_cm=list(S[pair]["s0_series"]) if FLUID == "measured" else None)
    STATE[pair] = {"fluid_s_m": fluid.tolist(), "ionic_mol_l": ionic.tolist(), "theta_zn": theta.tolist(),
                   "sigma_s_ratio": (np.asarray(pr.surface_conductance_s) / CAL[pair].surface_conductance_ref_s).tolist(),
                   "sigma0_us_cm": pr.sigma0_us_cm}
    return np.asarray(pr.delta_sigma_imag_us_cm), theta


for pair in X:
    keep = np.ones(len(S[pair]["th"]), bool)
    if HOLD:
        keep &= ~((S[pair]["th"] >= HOLD[0]) & (S[pair]["th"] < HOLD[1]))
    keep[0] = False
    S[pair]["rows"] = np.flatnonzero(keep)[::SIP_STRIDE]
n_res = sum(len(y) for y in cfg["obs"].values()) + sum(len(S[p]["rows"]) * len(S[p]["ifit"]) for p in FIT_PAIRS)
n_res += sum(len(S[p]["f"]) for p in X) if FREE_SHAPE else 0


def resid(x, with_reference=True):
    p, E = unpack(x)
    set_cal(E)
    try:
        r = run(p)
        parts = [(np.array(r.outflow_mmol_l[sp])[i_out] - y) / J.SD[sp] / np.sqrt(len(y)) for sp, y in cfg["obs"].items()]
        for pair in FIT_PAIRS:
            fi = S[pair]["ifit"]
            d, _ = predict(r, p, E, pair, S[pair]["f"][fi])
            blk = ((d - S[pair]["dobs"][:, fi]) / SIP_SD)[S[pair]["rows"]].ravel()
            parts.append(blk / np.sqrt(len(blk)))
        if FREE_SHAPE and with_reference:
            parts += [ref_block(k) for k in X]
        return np.concatenate(parts)
    except (RuntimeError, ValueError):
        return np.full(n_res if with_reference else n_res - (sum(len(S[k]["f"]) for k in X) if FREE_SHAPE else 0), 1e3)


start = json.load(open(os.environ.get("START_JSON", f"{STD_DIR}/electrical_model/v6_diagnosis/sip_coupled_zn_joint_v6_transport.json")))["params"]
P0 = {**base, **{k: v for k, v in start.items() if k in FREE}}
E0 = {"kappa_Zn": start["kappa_Zn"], "b_top": start["b_top"], "b_mid": start["b_mid"],
      "b_bot": start.get("b_bot", 0.5 * (start["b_top"] + start["b_mid"])),
      "tau_lambda_Zn": start.get("tau_lambda_Zn", -0.3), "tau_lag_h": start.get("tau_lag_h", 3.0)}
for pr_ in X:
    E0[f"q_{pr_}"] = start.get(f"q_{pr_}", start.get("tau_q", 1.5))
    E0[f"qdn_{pr_}"] = start.get(f"qdn_{pr_}", E0[f"q_{pr_}"])
if FREE_SHAPE:
    E0.update({"cal_ln_r": float(np.mean([np.log(CAL0[k].median_pore_radius_m) for k in X])),
               "cal_width": float(np.mean([CAL0[k].ln_width for k in X])),
               **{f"cal_ln_ss_{k}": float(np.log(CAL0[k].surface_conductance_ref_s)) for k in X}})
E0.update({k: float(v) for k, v in json.loads(os.environ.get("E0_JSON", "{}")).items()})
enc = lambda n, v: np.log(v) if n in LOGE else v
x0 = np.array([np.log(np.clip(P0[n], LO[n], HI[n])) for n in FREE] + [enc(n, np.clip(E0[n], ELO[n], EHI[n])) for n in ENAMES])
lo = np.array([np.log(LO[n]) for n in FREE] + [enc(n, ELO[n]) for n in ENAMES])
hi = np.array([np.log(HI[n]) for n in FREE] + [enc(n, EHI[n]) for n in ENAMES])
NAMES = FREE + ENAMES
t0 = time.time()
REPLOT = os.environ.get("REPLOT")
if REPLOT:
    sv = json.load(open(REPLOT))
    x0 = np.array([np.log(sv["params"][n]) for n in FREE] + [enc(n, sv["params"][n]) for n in ENAMES])
c0 = 0.5 * float(np.sum(resid(x0) ** 2))
print(f"start cost {c0:.2f} ({time.time() - t0:.0f} s per simulation)", flush=True)
if REPLOT:
    from types import SimpleNamespace
    sol = SimpleNamespace(x=x0, cost=sv["cost"], nfev=sv["nfev"]); c0 = sv["cost_start"]
else:
    sol = least_squares(resid, x0, bounds=(lo, hi), method="trf", max_nfev=int(os.environ.get("MAX_NFEV", "25")),
                        x_scale="jac", diff_step=1e-3)
p, E = unpack(sol.x)
set_cal(E)
r = run(p)
COST_NO_REF = 0.5 * float(np.sum(resid(sol.x, with_reference=False) ** 2))
set_cal(E)
REF_RMSE = {k: float(np.sqrt(np.mean((ref_block(k) * SIP_SD * np.sqrt(len(S[k]["f"]))) ** 2))) for k in X}
print("cost without reference block %.3f; reference RMSE %s" % (COST_NO_REF, {k: round(v, 3) for k, v in REF_RMSE.items()}), flush=True)

# paper: as published (1 Hz, frequency-independent) and its structure refitted per frequency
pj = json.load(open(f"{STD_DIR}/electrical_model/robustness/paper_spectrum_compare.json"))
pf = np.asarray(pj["frequency_hz"])
out = {"version": 7, "meter_factor": METER, "n_populations": NPOP, "distribution": DIST, "free_shape": FREE_SHAPE, "cost_without_reference": COST_NO_REF, "reference_rmse_uS_cm": REF_RMSE, "tau_shift_population": os.environ.get("TAU_POP"), "fluid": FLUID, "hold_window_h": HOLD, "free": NAMES, "params": {**{n: p[n] for n in FREE}, **E},
       "fixed_from_independent_outflow_fit": {k: base[k] for k in base if k not in FREE},
       "at_bound": [n for n, v, l, h in zip(NAMES, sol.x, lo, hi) if min(v - l, h - v) < 0.01],
       "cost_start": c0, "cost": float(sol.cost), "nfev": int(sol.nfev), "sim_failures": N_FAIL[0],
       "minutes": round((time.time() - t0) / 60, 1), "fit_frequencies_hz": FIT_F, "sip_sd_uS_cm": SIP_SD, "sip_stride": SIP_STRIDE,
       "calibration": {k: v.model_dump() for k, v in CAL.items()},
       "qc_excluded_frequencies_hz": {k: S[k]["excluded"] for k in X},
       "rmse_outflow_mmol_l": {sp: float(np.sqrt(np.mean((np.array(r.outflow_mmol_l[sp])[i_out] - y) ** 2))) for sp, y in cfg["obs"].items()},
       "pairs": {}}
for pair in X:
    fr = S[pair]["f"]
    d, theta = predict(r, p, E, pair, fr)
    m = S[pair]["th"] >= 0
    err = np.sqrt(np.mean((d[m] - S[pair]["dobs"][m]) ** 2, axis=0))
    pidx = [int(np.argmin(np.abs(np.log(pf / x)))) for x in fr]
    held = np.ones(len(fr), bool); held[S[pair]["ifit"] if pair in FIT_PAIRS else []] = False
    band = lambda e, sel: float(np.sqrt(np.mean(np.asarray(e)[sel] ** 2)))
    pub = np.asarray(pj["rmse_uS_cm"][pair]["paper_published"])[pidx]
    ref = np.asarray(pj["rmse_uS_cm"][pair]["paper_refit_per_f"])[pidx]
    out["pairs"][pair] = {
        "fitted": pair in FIT_PAIRS, "frequency_hz": fr.tolist(), "held_out_frequency": held.tolist(),
        "rmse_uS_cm": {"agent_v7": err.tolist(), "paper_published": pub.tolist(), "paper_refit_per_f": ref.tolist()},
        "band_rmse_uS_cm": {k: {"all": band(v, slice(None)), "held_out_freqs": band(v, held)} for k, v in
                            (("agent_v7", err), ("paper_published", pub), ("paper_refit_per_f", ref))},
        "rmse_1hz_uS_cm": float(err[int(np.argmin(np.abs(np.log(fr))))]),
        "series": {"t_h": S[pair]["th"].tolist(), "observed": S[pair]["dobs"].tolist(), "agent": d.tolist(),
                   "zn_site_fraction": theta.tolist()}, "state": STATE[pair]}
    print(pair, {k: {kk: round(vv, 3) for kk, vv in v.items()} for k, v in out["pairs"][pair]["band_rmse_uS_cm"].items()},
          "1 Hz %.3f" % out["pairs"][pair]["rmse_1hz_uS_cm"], flush=True)
json.dump(out, open(f"{OUT_DIR}/sip_coupled_zn_joint_v7_{TAG}.json", "w"), indent=1, default=float)

# figure: rows = pairs; columns = Delta-sigma'' vs time at 0.1, 1, 10 Hz, and change spectra at 10, 30, 80 h
po = J.po; tp = po["time"].values / 3600
fig, ax = plt.subplots(3, 4, figsize=(21, 13))
for i, pair in enumerate(X):
    o = out["pairs"][pair]; fr = np.asarray(o["frequency_hz"]); th = np.asarray(o["series"]["t_h"])
    obs = np.asarray(o["series"]["observed"]); ag = np.asarray(o["series"]["agent"])
    paper1 = np.interp(th, tp, np.nanmedian(po["delta_sigma"].sel(experiment=2).stack(s=("chain", "draw")).values[:, i, :], axis=1))
    for j, (fx, col) in enumerate(((0.1, "#4C78A8"), (1.0, "#F58518"), (10.0, "#E45756"))):
        if fx > F_MAX[pair]:
            continue
        k = int(np.argmin(np.abs(np.log(fr / fx))))
        ax[i, 0].plot(th, obs[:, k] + 0.8 * j, ".", ms=2.5, color=col)
        ax[i, 0].plot(th, ag[:, k] + 0.8 * j, "-", color=col, lw=2, label=f"{fx:g} Hz (offset +{0.8 * j:.1f})")
    ax[i, 0].plot(th, paper1 + 0.8, "--", color="0.3", lw=1.5, label="Paper's model, 1 Hz (offset +0.8)")
    ax[i, 0].set_title(f"{pair} pair{'' if o['fitted'] else ' (held out)'}: Δσ″ vs time; dots measured, lines agent v7",
                       loc="left", fontsize=10)
    ax[i, 0].set_xlabel("Time since injection start (h)"); ax[i, 0].set_ylabel("Δσ″ (µS/cm)"); ax[i, 0].grid(alpha=.3)
    ax[i, 0].legend(fontsize=7, loc="lower left")
    if HOLD:
        ax[i, 0].axvspan(HOLD[0], HOLD[1], color="0.85", zorder=0)
    for j, (tc, col) in enumerate(((10.0, "#E45756"), (30.0, "#F58518"), (80.0, "#4C78A8"))):
        a = ax[i, 1 + j]; sel = np.abs(th - tc) <= 1.0
        a.semilogx(fr, obs[sel].mean(0), "o", ms=4, color=col, label="measured")
        a.semilogx(fr, ag[sel].mean(0), "-", color="#F58518", lw=2.2, label="agent v7")
        a.semilogx([1.0], [np.interp(tc, th, paper1)], "D", ms=9, mfc="none", mec="#4C78A8", mew=2, label="paper (1 Hz only)")
        fit_mask = np.isin(np.arange(len(fr)), S[pair]["ifit"]) if pair in FIT_PAIRS else np.zeros(len(fr), bool)
        a.semilogx(fr[fit_mask], obs[sel].mean(0)[fit_mask], "s", ms=8, mfc="none", mec="k", label="frequencies fitted")
        a.axhline(0, color="0.6", lw=0.8); a.grid(alpha=.3, which="both")
        a.set_title(f"{pair}, {tc:g} h: Δσ″ spectrum", loc="left", fontsize=10); a.set_xlabel("Frequency (Hz)")
        if i == 0 and j == 0:
            a.legend(fontsize=7)
fig.suptitle(f"ZnBr2 on OM01, agent v7 (per-pair τ law; q = {E['q_top']:.2f}/{E['q_mid']:.2f}/{E['q_bot']:.2f} above, "
             f"{E['qdn_top']:.2f}/{E['qdn_mid']:.2f}/{E['qdn_bot']:.2f} below ref; λ_Zn {E['tau_lambda_Zn']:+.2f}, lag {E['tau_lag_h']:.1f} h). "
             f"Fitted at {', '.join(f'{x:g}' for x in FIT_F)} Hz, all pairs; " + (f"{HOLD[0]:g}–{HOLD[1]:g} h (shaded) and " if HOLD else "") + "other frequencies held out", fontsize=11)
fig.tight_layout(rect=(0, 0, 1, 0.96))
fig.savefig(f"{OUT_DIR}/sip_coupled_zn_joint_v7_{TAG}.png", dpi=110)
print(json.dumps({k: v for k, v in out.items() if k not in ("pairs", "calibration")}, indent=1, default=float))
