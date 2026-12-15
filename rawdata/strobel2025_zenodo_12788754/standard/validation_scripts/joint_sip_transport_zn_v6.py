"""ZnBr2 OM01, version 6: as version 5, with the tau law the spectra themselves show (section 18):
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
from tools.sip_column_coupling import calibrate_sip_reference_spectrum, predict_sip_spectrum_from_column_state

X = {"top": 0.0595, "mid": 0.0915, "bot": 0.1215}
K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}
FIT_PAIRS = ["top", "mid"]
F_MAX = {"top": 50.0, "mid": 50.0, "bot": 5.0}
FIT_F = [0.1, 0.316, 1.0, 3.16, 10.0, 31.6]
REF_FLUID, I0 = 808.0, 0.019314887828353448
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
for pair in FIT_PAIRS:
    CAL[pair] = calibrate_sip_reference_spectrum(list(S[pair]["f_all"]), list(S[pair]["pre_spec"]),
                                                 reference_sigma0_us_cm=S[pair]["s0_pre"],
                                                 reference_fluid_conductivity_s_m=REF_FLUID * 1e-4,
                                                 reference_ionic_strength_mol_l=I0, max_frequency_hz=F_MAX[pair])
CAL["bot"] = calibrate_sip_reference_spectrum(
    list(S["bot"]["f_all"]), list(S["bot"]["pre_spec"]), reference_sigma0_us_cm=S["bot"]["s0_pre"],
    reference_fluid_conductivity_s_m=REF_FLUID * 1e-4, reference_ionic_strength_mol_l=I0, max_frequency_hz=F_MAX["bot"],
    fixed_median_radius_m=float(np.exp(np.mean([np.log(CAL[p].median_pore_radius_m) for p in FIT_PAIRS]))),
    fixed_ln_width=float(np.mean([CAL[p].ln_width for p in FIT_PAIRS])))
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


def unpack(x):
    p = dict(P0)
    p.update({n: float(np.exp(v)) for n, v in zip(FREE, x[:NF])})
    return (p, float(x[NF]), {"top": float(x[NF + 1]), "mid": float(x[NF + 2])}, float(x[NF + 3]),
            float(x[NF + 4]), float(np.exp(x[NF + 5])))


def run(p):
    r = J.simulate_cation_exchange(J.build(cfg, p, list(t_all)).model_copy(
        update={"observation_positions_m": POS, "max_wall_time_s": WALL}))
    if r.solver_status != "ok":
        N_FAIL[0] += 1
        raise RuntimeError(r.solver_status)
    return r


def predict(r, p, kappa, b, q, lam, ttau_h, pair, freqs):
    ip = list(X).index(pair)
    g = lambda sp: np.array(r.aqueous_at_positions_mmol_l[sp])[ip][i_sip[pair]]
    br, me, zn = g("Br"), g("Me"), g("Zn")
    szn = np.array(r.sorbed_at_positions_mmol_g["Zn"])[ip][i_sip[pair]]
    scale = REF_FLUID / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)
    fluid = np.concatenate([[REF_FLUID], (EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)) * scale]) * 1e-4
    ionic = np.concatenate([[I0], I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0])
    theta = np.concatenate([[0.0], 2 * szn / p["smax"]])
    pr = predict_sip_spectrum_from_column_state(CAL[pair], list(S[pair]["th"] * 3600), list(freqs), list(fluid), list(ionic),
                                                {"Zn": list(theta)}, {"Zn": kappa}, b, tau_salinity_exponent=q,
                                                tau_site_sensitivity={"Zn": lam}, tau_relaxation_time_s=ttau_h * 3600,
                                                measured_sigma0_us_cm=list(S[pair]["s0_series"]) if FLUID == "measured" else None)
    STATE[pair] = {"fluid_s_m": fluid.tolist(), "ionic_mol_l": ionic.tolist(), "theta_zn": theta.tolist(),
                   "sigma_s_ratio": (np.asarray(pr.surface_conductance_s) / CAL[pair].surface_conductance_ref_s).tolist(),
                   "sigma0_us_cm": pr.sigma0_us_cm}
    return np.asarray(pr.delta_sigma_imag_us_cm), theta


n_res = sum(len(y) for y in cfg["obs"].values()) + sum(S[p]["dobs"][1::SIP_STRIDE].shape[0] * len(S[p]["ifit"]) for p in FIT_PAIRS)


def resid(x):
    p, kappa, b, q, lam, ttau_h = unpack(x)
    try:
        r = run(p)
        parts = [(np.array(r.outflow_mmol_l[sp])[i_out] - y) / J.SD[sp] / np.sqrt(len(y)) for sp, y in cfg["obs"].items()]
        for pair in FIT_PAIRS:
            fi = S[pair]["ifit"]
            d, _ = predict(r, p, kappa, b[pair], q, lam, ttau_h, pair, S[pair]["f"][fi])
            blk = ((d - S[pair]["dobs"][:, fi]) / SIP_SD)[1::SIP_STRIDE].ravel()
            parts.append(blk / np.sqrt(len(blk)))
        return np.concatenate(parts)
    except (RuntimeError, ValueError):
        return np.full(n_res, 1e3)


start = json.load(open(os.environ.get("START_JSON", f"{STD_DIR}/electrical_model/sip_coupled_zn_joint_v5_spectral.json")))["params"]
P0 = {**base, **{k: v for k, v in start.items() if k in FREE}}
q0 = float(os.environ.get("Q0", start.get("tau_q", json.load(open(f"{STD_DIR}/electrical_model/tau_salinity.json"))["pooled_primary"])))
x0 = np.array([np.log(np.clip(P0[n], LO[n], HI[n])) for n in FREE] + [start["kappa_Zn"], start["b_top"], start["b_mid"], q0,
               float(os.environ.get("LAM0", start.get("tau_lambda_Zn", -0.8))), np.log(float(os.environ.get("TTAU0_H", start.get("tau_lag_h", 3.0))))])
lo = np.array([np.log(LO[n]) for n in FREE] + [-1.9, 0.0, 0.0, 0.0, -5.0, np.log(0.05)])
hi = np.array([np.log(HI[n]) for n in FREE] + [5.0, 1.5, 1.5, 3.0, 5.0, np.log(30.0)])
NAMES = FREE + ["kappa_Zn", "b_top", "b_mid", "tau_q", "tau_lambda_Zn", "tau_lag_h"]
t0 = time.time()
REPLOT = os.environ.get("REPLOT")
if REPLOT:
    sv = json.load(open(REPLOT))
    x0 = np.array([np.log(sv["params"][n]) for n in FREE] + [sv["params"][n] for n in NAMES[NF:-1]] + [np.log(sv["params"]["tau_lag_h"])])
c0 = 0.5 * float(np.sum(resid(x0) ** 2))
print(f"start cost {c0:.2f} ({time.time() - t0:.0f} s per simulation)", flush=True)
if REPLOT:
    from types import SimpleNamespace
    sol = SimpleNamespace(x=x0, cost=sv["cost"], nfev=sv["nfev"]); c0 = sv["cost_start"]
else:
    sol = least_squares(resid, x0, bounds=(lo, hi), method="trf", max_nfev=int(os.environ.get("MAX_NFEV", "25")),
                        x_scale="jac", diff_step=1e-3)
p, kappa, b, q, lam, ttau_h = unpack(sol.x)
b["bot"] = float(np.mean([b["top"], b["mid"]]))
r = run(p)

# paper: as published (1 Hz, frequency-independent) and its structure refitted per frequency
pj = json.load(open(f"{STD_DIR}/electrical_model/robustness/paper_spectrum_compare.json"))
pf = np.asarray(pj["frequency_hz"])
out = {"version": 6, "fluid": FLUID, "free": NAMES, "params": {**{n: p[n] for n in FREE}, "kappa_Zn": kappa, "b_top": b["top"], "b_mid": b["mid"], "tau_q": q,
                                                         "tau_lambda_Zn": lam, "tau_lag_h": ttau_h},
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
    d, theta = predict(r, p, kappa, b[pair], q, lam, ttau_h, pair, fr)
    m = S[pair]["th"] >= 0
    err = np.sqrt(np.mean((d[m] - S[pair]["dobs"][m]) ** 2, axis=0))
    pidx = [int(np.argmin(np.abs(np.log(pf / x)))) for x in fr]
    held = np.ones(len(fr), bool); held[S[pair]["ifit"] if pair in FIT_PAIRS else []] = False
    band = lambda e, sel: float(np.sqrt(np.mean(np.asarray(e)[sel] ** 2)))
    pub = np.asarray(pj["rmse_uS_cm"][pair]["paper_published"])[pidx]
    ref = np.asarray(pj["rmse_uS_cm"][pair]["paper_refit_per_f"])[pidx]
    out["pairs"][pair] = {
        "fitted": pair in FIT_PAIRS, "frequency_hz": fr.tolist(), "held_out_frequency": held.tolist(),
        "rmse_uS_cm": {"agent_v6": err.tolist(), "paper_published": pub.tolist(), "paper_refit_per_f": ref.tolist()},
        "band_rmse_uS_cm": {k: {"all": band(v, slice(None)), "held_out_freqs": band(v, held)} for k, v in
                            (("agent_v6", err), ("paper_published", pub), ("paper_refit_per_f", ref))},
        "rmse_1hz_uS_cm": float(err[int(np.argmin(np.abs(np.log(fr))))]),
        "series": {"t_h": S[pair]["th"].tolist(), "observed": S[pair]["dobs"].tolist(), "agent": d.tolist(),
                   "zn_site_fraction": theta.tolist()}, "state": STATE[pair]}
    print(pair, {k: {kk: round(vv, 3) for kk, vv in v.items()} for k, v in out["pairs"][pair]["band_rmse_uS_cm"].items()},
          "1 Hz %.3f" % out["pairs"][pair]["rmse_1hz_uS_cm"], flush=True)
json.dump(out, open(f"{OUT_DIR}/sip_coupled_zn_joint_v6_{TAG}.json", "w"), indent=1, default=float)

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
    ax[i, 0].set_title(f"{pair} pair{'' if o['fitted'] else ' (held out)'}: Δσ″ vs time; dots measured, lines agent v6",
                       loc="left", fontsize=10)
    ax[i, 0].set_xlabel("Time since injection start (h)"); ax[i, 0].set_ylabel("Δσ″ (µS/cm)"); ax[i, 0].grid(alpha=.3)
    ax[i, 0].legend(fontsize=7, loc="lower left")
    for j, (tc, col) in enumerate(((10.0, "#E45756"), (30.0, "#F58518"), (80.0, "#4C78A8"))):
        a = ax[i, 1 + j]; sel = np.abs(th - tc) <= 1.0
        a.semilogx(fr, obs[sel].mean(0), "o", ms=4, color=col, label="measured")
        a.semilogx(fr, ag[sel].mean(0), "-", color="#F58518", lw=2.2, label="agent v6")
        a.semilogx([1.0], [np.interp(tc, th, paper1)], "D", ms=9, mfc="none", mec="#4C78A8", mew=2, label="paper (1 Hz only)")
        fit_mask = np.isin(np.arange(len(fr)), S[pair]["ifit"]) if pair in FIT_PAIRS else np.zeros(len(fr), bool)
        a.semilogx(fr[fit_mask], obs[sel].mean(0)[fit_mask], "s", ms=8, mfc="none", mec="k", label="frequencies fitted")
        a.axhline(0, color="0.6", lw=0.8); a.grid(alpha=.3, which="both")
        a.set_title(f"{pair}, {tc:g} h: Δσ″ spectrum", loc="left", fontsize=10); a.set_xlabel("Frequency (Hz)")
        if i == 0 and j == 0:
            a.legend(fontsize=7)
fig.suptitle(f"ZnBr2 on OM01, agent v6 ({FLUID} fluid; λ_Zn = {lam:+.2f}, τ lag {ttau_h:.1f} h): fitted at {', '.join(f'{x:g}' for x in FIT_F)} Hz (top, mid); "
             f"other frequencies and the bottom pair held out. q = {q:.2f}, κ_Zn = {kappa:+.2f}", fontsize=12)
fig.tight_layout(rect=(0, 0, 1, 0.96))
fig.savefig(f"{OUT_DIR}/sip_coupled_zn_joint_v6_{TAG}.png", dpi=110)
print(json.dumps({k: v for k, v in out.items() if k not in ("pairs", "calibration")}, indent=1, default=float))
