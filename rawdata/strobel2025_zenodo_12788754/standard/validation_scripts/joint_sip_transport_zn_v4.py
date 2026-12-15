"""ZnBr2 OM01, version 4: as version 3 (point, tau ~ sigma_w^-q), plus one free parameter, the surface
relaxation time t_s: Sigma_s relaxes toward its equilibrium value as dSigma_s/dt = (Sigma_s,eq - Sigma_s)/t_s.
Tests whether the 2-3 h lag of sigma'' behind the fluid on the flush is a slow surface. Start: v3 point fit.

Version 3: as version 2, but each pair's sigma'' is the series average over the segment
it measures (L = A / k from the measured geometric factor; SEGMENT=point reverts to version 2,
SEGMENT=<metres> sets L by hand). No new fit parameter.

Version 2: as joint_sip_transport_zn.py, plus porosity, s_max and a salinity exponent b
per pair free, and each data block (Me, Br, Zn, SIP top, SIP mid) weighted equally (residuals divided
by sqrt(block size)) so the ~200 SIP points do not swamp the 11 outflow samples per species.
Version 1 text follows.


Why: Zn never reaches the outflow, so the outflow alone cannot place the Zn exchange front in the
column; the SIP at the top and mid pairs can. Porosity, dispersivity, s_max and inflow Br are held at
the agent's independent outflow fit (constrained by Br and Me); free: K_Me, K_Zn, kd_Me, kd_Zn,
kprecip_Zn (log space) and kappa_Zn. No posterior value of the paper's model is used; its
Delta-sigma'' is the independent check (in sip_coupled_zn_joint_v4_{TAG}.png).

Usage: joint_sip_transport_zn.py <standard_dir> <out_dir>
"""
import sys, os, json, time
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import least_squares
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J
import fluid_only_repeat as F
from tools.sip_column_coupling import (calibrate_sip_reference, predict_sip_from_column_state,
                                       electrode_segment_positions, predict_sip_over_electrode_segment)

X = {"top": 0.0595, "mid": 0.0915}
K_GEOM_CM = {"top": 2.00, "mid": 2.14}
SEGMENT = os.environ.get("SEGMENT", "point")
TAG = os.environ.get("TAG", "relax")
TS_LO_H, TS_HI_H = 0.05, 12.0
N_SEG = 13
# q in tau = tau_ref (sigma_w/sigma_w,ref)^-q, estimated from the measured tau series (tau_salinity.py),
# not from sigma''. TAU_Q=0 holds tau fixed as in version 2.
TAU_Q = float(os.environ.get("TAU_Q", json.load(open(f"{STD_DIR}/electrical_model/tau_salinity.json"))["pooled_primary"]))
if SEGMENT == "point":
    SEG = {p: [X[p]] for p in X}
elif SEGMENT == "geometric":
    SEG = {p: electrode_segment_positions(X[p], K_GEOM_CM[p], 0.0175, N_SEG) for p in X}
else:
    SEG = {p: list(np.linspace(X[p] - float(SEGMENT) / 2, X[p] + float(SEGMENT) / 2, N_SEG)) for p in X}
POS = SEG["top"] + SEG["mid"]
SLICE = {"top": slice(0, len(SEG["top"])), "mid": slice(len(SEG["top"]), len(POS))}
PI = {"top": 0, "mid": 1}
REF_FLUID, I0, POROSITY = 808.0, 0.019314887828353448, 0.604
SIP_SD = 0.05            # uS/cm; weight of a Delta-sigma'' point (repeatability ~0.02 plus model error)
SIP_STRIDE = 2           # every second sweep (consecutive sweeps are correlated)
WALL = 40.0
T0 = datetime(2023, 5, 8, 9, 15)
v2 = json.load(open(f"{STD_DIR}/fluid_only_v2/fluid_only_v2_summary.json"))
B = {p: v2["pairs"][p]["calibrations"]["first_front_0_13h"]["exponent_b"] for p in X}
EC = v2["ec_relation_uS_cm"]
cfg = J.EXPS["ZnBr2"]
p0 = json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"]
FREE = ["porosity", "smax", "K_Me", "K_Zn", "kd_Me", "kd_Zn", "kprecip_Zn"]
LO = {"porosity": 0.45, "smax": 0.02, "K_Me": 1e-4, "K_Zn": 1e-5, "kd_Me": 1e-7, "kd_Zn": 1e-6, "kprecip_Zn": 1e-8}
HI = {"porosity": 0.75, "smax": 0.6, "K_Me": 10, "K_Zn": 10, "kd_Me": 0.01, "kd_Zn": 0.05, "kprecip_Zn": 1e-3}
KAPPA_LO, KAPPA_HI = -1.9, 5.0
po = J.po
t_post_h = po["time"].values / 3600


def sigma_imag_1hz(pair):
    rows = []
    for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        t_h = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        j = int(np.argmin(np.abs(np.log(f))))
        rows.append((t_h, -(1.0 / (F.K_CM[pair] / 100.0 * z[j]) * 1e4) * np.sin(phi[j])))
    rows.sort()
    return pd.DataFrame(rows, columns=["t_h", "s2"])


S = {}
for pair in X:
    fit = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
    fit["sigma0"] = F.sigma0_series(pair)["sigma0_uS_cm"].to_numpy()
    fit["m"] = fit["d_sigma_uS_cm"] / (fit["sigma0"] + fit["d_sigma_uS_cm"])
    fit["s2"] = sigma_imag_1hz(pair)["s2"].to_numpy()
    good = fit["peak_in_band"].astype(bool) & np.isfinite(fit["m"])
    pre = fit[good & (fit["t_h"] < 0)]
    post = fit[fit["t_h"] >= 0].reset_index(drop=True)
    cal = calibrate_sip_reference(reference_tau_s=float(pre["tau_s"].median()), reference_c=float(pre["c"].median()),
                                  reference_chargeability=float(pre["m"].mean()),
                                  reference_fluid_conductivity_s_m=REF_FLUID * 1e-4, reference_ionic_strength_mol_l=I0,
                                  reference_sigma0_us_cm=float(pre["sigma0"].mean()), porosity=POROSITY)
    S[pair] = dict(cal=cal, th=np.concatenate([[float(pre["t_h"].mean())], post["t_h"].to_numpy()]),
                   dobs=np.concatenate([[0.0], post["s2"].to_numpy() - float(pre["s2"].mean())]))
# one simulation serves outflow and both electrodes
t_out = np.asarray(cfg["t"], float)
t_sip = np.maximum(S["top"]["th"][1:] * 3600 + 240, 1.0)
if np.max(np.abs(S["top"]["th"] - S["mid"]["th"])) > 0.05:
    t_sip_mid = np.maximum(S["mid"]["th"][1:] * 3600 + 240, 1.0)
else:
    t_sip_mid = t_sip
t_all = np.unique(np.concatenate([t_out, t_sip, t_sip_mid]))
i_out = np.searchsorted(t_all, t_out)
i_sip = {"top": np.searchsorted(t_all, t_sip), "mid": np.searchsorted(t_all, t_sip_mid)}
N_FAIL = [0]


NF = len(FREE)


def unpack(x):
    p = dict(p0)
    p.update({n: float(np.exp(v)) for n, v in zip(FREE, x[:NF])})
    b = {"top": float(x[NF + 1]), "mid": float(x[NF + 2])}
    return p, float(x[NF]), b, float(np.exp(x[NF + 3]))


def run(p):
    inp = J.build(cfg, p, list(t_all)).model_copy(update={"observation_positions_m": POS,
                                                          "max_wall_time_s": WALL})
    r = J.simulate_cation_exchange(inp)
    if r.solver_status != "ok":
        N_FAIL[0] += 1
        raise RuntimeError(r.solver_status)
    return r


def electrode(r, pair, p):
    """[position][time] fluid, ionic strength and Zn site share over the pair's segment."""
    sl = SLICE[pair]
    g = lambda sp: np.array(r.aqueous_at_positions_mmol_l[sp])[sl][:, i_sip[pair]]
    br, me, zn = g("Br"), g("Me"), g("Zn")
    szn = np.array(r.sorbed_at_positions_mmol_g["Zn"])[sl][:, i_sip[pair]]
    n = br.shape[0]
    scale = REF_FLUID / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)
    fluid = np.hstack([np.full((n, 1), REF_FLUID), (EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)) * scale]) * 1e-4
    ionic = np.hstack([np.full((n, 1), I0), I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0])
    theta = np.hstack([np.zeros((n, 1)), 2 * szn / p["smax"]])
    return fluid, ionic, theta


def predict(r, p, kappa, pair, b, ts_h):
    fluid, ionic, theta = electrode(r, pair, p)
    t = list(S[pair]["th"] * 3600)
    if fluid.shape[0] == 1:
        pr = predict_sip_from_column_state(S[pair]["cal"], t, list(fluid[0]), list(ionic[0]), {"Zn": list(theta[0])},
                                           {"Zn": kappa}, b[pair], tau_salinity_exponent=TAU_Q,
                                           surface_relaxation_time_s=ts_h * 3600)
    else:
        pr = predict_sip_over_electrode_segment(S[pair]["cal"], t, SEG[pair], fluid.tolist(), ionic.tolist(),
                                                {"Zn": theta.tolist()}, {"Zn": kappa}, b[pair],
                                                tau_salinity_exponent=TAU_Q, surface_relaxation_time_s=ts_h * 3600)
    return np.array(pr.delta_sigma_imag_us_cm), theta.mean(axis=0)


n_res = sum(len(y) for y in cfg["obs"].values()) + sum(len(S[p]["th"][1::SIP_STRIDE]) for p in X)


def resid(x):
    p, kappa, b, ts_h = unpack(x)
    try:
        r = run(p)
        parts = [(np.array(r.outflow_mmol_l[sp])[i_out] - y) / J.SD[sp] / np.sqrt(len(y)) for sp, y in cfg["obs"].items()]
        for pair in X:
            d, _ = predict(r, p, kappa, pair, b, ts_h)
            blk = ((d - S[pair]["dobs"]) / SIP_SD)[1::SIP_STRIDE]
            parts.append(blk / np.sqrt(len(blk)))
        return np.concatenate(parts)
    except (RuntimeError, ValueError):
        return np.full(n_res, 1e3)


# start: independent outflow fit and the kappa from sip_coupled_zn.py
v1 = json.load(open(os.environ.get("START_JSON", f"{OUT_DIR}/sip_coupled_zn_joint_v3_q_point.json")))["params"]
v1 = {**v1, **{"kappa_Zn": v1["kappa_Zn"]}}
p0 = {**p0, **{k: v for k, v in v1.items() if k != "kappa_Zn"}}
x0 = np.array([np.log(np.clip(p0[n], LO[n], HI[n])) for n in FREE] + [v1["kappa_Zn"], v1.get("b_top", B["top"]), v1.get("b_mid", B["mid"]), np.log(float(os.environ.get("TS0_H", "2.0")))])
lo = np.array([np.log(LO[n]) for n in FREE] + [KAPPA_LO, 0.0, 0.0, np.log(TS_LO_H)])
hi = np.array([np.log(HI[n]) for n in FREE] + [KAPPA_HI, 1.5, 1.5, np.log(TS_HI_H)])
t0 = time.time()
REPLOT = os.environ.get("REPLOT")          # path of a saved result: redraw without refitting
if REPLOT:
    _saved = json.load(open(REPLOT))
    _pv = _saved["params"]
    x0 = np.array([np.log(_pv[n]) for n in FREE] + [_pv["kappa_Zn"], _pv["b_top"], _pv["b_mid"], np.log(_pv["surface_relaxation_time_h"])])
c0 = 0.5 * float(np.sum(resid(x0) ** 2))
print(f"start cost {c0:.1f}  ({time.time()-t0:.0f} s per simulation)", flush=True)
if REPLOT:
    from types import SimpleNamespace
    sol = SimpleNamespace(x=x0, cost=_saved["cost"], nfev=_saved["nfev"])
    c0 = _saved["cost_start"]
else:
    sol = least_squares(resid, x0, bounds=(lo, hi), method="trf", max_nfev=int(os.environ.get("MAX_NFEV", "25")), x_scale="jac", diff_step=1e-3, verbose=0)
p, kappa, b, ts_h = unpack(sol.x)
r = run(p)
NAMES_ALL = FREE + ["kappa_Zn", "b_top", "b_mid", "surface_relaxation_time_h"]
out = {"free": NAMES_ALL, "params": {**{n: p[n] for n in FREE}, "kappa_Zn": kappa, "b_top": b["top"], "b_mid": b["mid"], "surface_relaxation_time_h": ts_h},
       "segment": SEGMENT, "tau_salinity_exponent": TAU_Q, "segment_positions_m": SEG, "weighting": "each block (Me, Br, Zn, SIP top, SIP mid) divided by sqrt(n)",
       "fixed_from_independent_outflow_fit": {k: p0[k] for k in p0 if k not in FREE},
       "at_bound": [n for n, v, l, h in zip(NAMES_ALL, sol.x, lo, hi) if min(v - l, h - v) < 0.01],
       "cost_start": c0, "cost": float(sol.cost), "nfev": int(sol.nfev), "sim_failures": N_FAIL[0],
       "minutes": round((time.time() - t0) / 60, 1), "sip_sd_uS_cm": SIP_SD, "sip_stride": SIP_STRIDE,
       "rmse_outflow_mmol_l": {sp: float(np.sqrt(np.mean((np.array(r.outflow_mmol_l[sp])[i_out] - y) ** 2)))
                               for sp, y in cfg["obs"].items()},
       "pairs": {}}

fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharex=True, gridspec_kw={"height_ratios": [3, 1.3]})
for col, pair in enumerate(X):
    d, theta = predict(r, p, kappa, pair, b, ts_h)
    th, dobs = S[pair]["th"], S[pair]["dobs"]
    draws = po["delta_sigma"].sel(experiment=2).stack(s=("chain", "draw")).values[:, PI[pair], :]
    plo, pmid, phi_ = np.nanpercentile(draws, [5, 50, 95], axis=1)
    dp = np.interp(th, t_post_h, pmid)
    m = th >= 0; late = th > 65; flush = (th > 48) & (th < 62)
    rm = lambda a: float(np.sqrt(np.mean((a[m] - dobs[m]) ** 2)))
    out["pairs"][pair] = {"rmse_uS_cm": {"agent_joint": rm(d), "paper": rm(dp)},
                          "rmse_flush_48_62h_uS_cm": {"agent_joint": float(np.sqrt(np.mean((d[flush] - dobs[flush]) ** 2))),
                                                                 "paper": float(np.sqrt(np.mean((dp[flush] - dobs[flush]) ** 2)))},
                          "agent_vs_paper_rms_uS_cm": float(np.sqrt(np.mean((d[m] - dp[m]) ** 2))),
                          "after65h_mean_uS_cm": {"observed": float(dobs[late].mean()), "agent_joint": float(d[late].mean()),
                                                  "paper": float(dp[late].mean())},
                          "max_zn_site_fraction": float(theta.max()),
                          "series": {"t_h": th.tolist(), "observed": dobs.tolist(), "agent": d.tolist(), "paper": dp.tolist(),
                                     "zn_site_fraction": theta.tolist()}}
    ax = axes[0, col]
    ax.fill_between(t_post_h, plo, phi_, color="#4C78A8", alpha=0.2, lw=0, label="Paper's model, 90 % band (check)")
    ax.plot(t_post_h, pmid, "--", color="#4C78A8", lw=1.8, label="Paper's model, median (check)")
    ax.plot(th, dobs, ".", ms=3, color="black", label="Measured Δσ″ (1 Hz)")
    ax.plot(th, d, "-", color="#F58518", lw=2.2, label=f"Agent: transport → exchange sites → pore-scale model (κ_Zn = {kappa:+.2f}, t_s = {ts_h:.2f} h)")
    e = out["pairs"][pair]["rmse_uS_cm"]
    ax.text(0.98, 0.97, f"RMSE vs data (µS/cm)\nagent {e['agent_joint']:.3f}\npaper {e['paper']:.3f}",
            transform=ax.transAxes, ha="right", va="top", fontsize=9, bbox=dict(boxstyle="round", fc="white", ec="0.8"))
    ax.set_title(f"{pair} pair (x = {X[pair]*100:.2f} cm)", loc="left", fontsize=11)
    ax.set_ylabel("Δσ″ at 1 Hz (µS/cm)"); ax.grid(alpha=0.3); ax.set_xlim(-14, 96)
    ax = axes[1, col]
    ax.plot(th, theta, color="0.3", lw=1.5)
    ax.set_ylabel("Zn share of\nexchange sites"); ax.set_xlabel("Time since injection start (h)"); ax.grid(alpha=0.3)
h, l = axes[0, 0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=2, frameon=False, fontsize=9)
fig.suptitle(f"ZnBr2 on OM01: agent's coupled model fitted to outflow and Δσ″ together (v4: tau ~ sigma_w^-{TAU_Q:.2f}, surface relaxation t_s = {ts_h:.2f} h)\n"
             "b per pair, porosity and s_max free; data blocks weighted equally; paper's model as independent check",
             fontsize=11)
fig.tight_layout(rect=(0, 0.08, 1, 0.96))
fig.savefig(f"{OUT_DIR}/sip_coupled_zn_joint_v4_{TAG}.png", dpi=150)
json.dump(out, open(f"{OUT_DIR}/sip_coupled_zn_joint_v4_{TAG}.json", "w"), indent=1, default=float)
print(json.dumps(out, indent=1, default=float))
