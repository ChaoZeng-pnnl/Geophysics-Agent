"""Held-out checks for the coupled ZnBr2 fits (no data used here entered those fits).

Parameter sets compared:
  outflow_only : agent's independent ZnBr2 outflow fit (transport_fit/single_fit_ZnBr2_indep.json)
  joint_v1     : section 11 (electrical_model/sip_coupled_zn_joint.json)
  joint_v2     : b per pair, porosity, s_max free, blocks weighted equally (sip_coupled_zn_joint_v2.json)
  v3_point / v3_segment : tau follows salinity (section 13)
  v4_relax     : v3 point plus a surface relaxation time (section 14)

1. ZnBr2 bottom pair (x = 12.15 cm, never fitted): Delta-sigma'' at 1 Hz predicted from the transport
   model at that electrode, kappa_Zn from the set, b = mean of the top and mid values. The bottom
   pair's own Cole-Cole fits do not resolve tau (peak above the band in every sweep), so tau and c are
   the mean of the top and mid pre-injection values; m_ref is solved so the model reproduces the
   bottom pair's own pre-injection sigma''(1 Hz) and sigma_0 (calibration at the reference only).
   The paper's posterior for the bottom pair is the independent check.
2. NaBr and CaBr2 outflow: column parameters (porosity, dispersivity, s_max, K_Me, kd_Me) from the
   set; Na, Ca, Mg constants from the agent's own independent NaBr / CaBr2 fits (no paper values).

Usage: heldout_coupled.py <standard_dir> <out_dir>
"""
import sys, os, json
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from datetime import datetime, timedelta
from pathlib import Path
import numpy as np, pandas as pd
from scipy.optimize import brentq
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import joint_fit as J
import fluid_only_repeat as F
from tools.sip_column_coupling import (calibrate_sip_reference, predict_sip_from_column_state, _cole_cole_imag,
                                       electrode_segment_positions, predict_sip_over_electrode_segment)

X_BOT, K_BOT_CM = 0.1215, 2.28
REF_FLUID, I0, POROSITY = 808.0, 0.019314887828353448, 0.604
T0 = datetime(2023, 5, 8, 9, 15)
v2s = json.load(open(f"{STD_DIR}/fluid_only_v2/fluid_only_v2_summary.json"))
B_V2 = {p: v2s["pairs"][p]["calibrations"]["first_front_0_13h"]["exponent_b"] for p in ("top", "mid")}
EC = v2s["ec_relation_uS_cm"]
base = json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"]
SETS = {"outflow_only": dict(base, kappa_Zn=None)}
MODE = {}
for name, f in [("joint_v1", "sip_coupled_zn_joint.json"), ("joint_v2", "sip_coupled_zn_joint_v2.json"),
                ("v3_point", "sip_coupled_zn_joint_v3_q_point.json"), ("v3_segment", "sip_coupled_zn_joint_v3_q_geometric.json"),
                ("v4_relax", "sip_coupled_zn_joint_v4_relax.json")]:
    path = f"{STD_DIR}/electrical_model/{f}"
    if os.path.exists(path):
        j = json.load(open(path))
        SETS[name] = {**base, **j["params"]}
        MODE[name] = (j.get("segment", "point"), float(j.get("tau_salinity_exponent", 0.0)))
# outflow_only has no kappa of its own: use the one fitted with those transport parameters (section 10)
SETS["outflow_only"]["kappa_Zn"] = json.load(open(f"{STD_DIR}/electrical_model/sip_coupled_zn.json"))["kappa_fit"]["sensitivity"]["Zn"]
INDEP = {e: json.load(open(f"{STD_DIR}/transport_fit/single_fit_{e}_indep.json")) for e in ("NaBr", "CaBr2")}


def runs(pair, k_cm):
    rows = []
    for mp in sorted((Path(STD_DIR) / "ZnBr2_OM01").glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        t_h = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        f, phi, z = F.read_run(Path(str(mp)[: -len(".meta.json")]))
        sig = 1.0 / (k_cm / 100.0 * z) * 1e4
        j1, j0 = int(np.argmin(np.abs(np.log(f)))), int(np.argmin(f))
        rows.append((t_h, float(-sig[j1] * np.sin(phi[j1])), float(sig[j0] * np.cos(phi[j0]))))
    rows.sort()
    return pd.DataFrame(rows, columns=["t_h", "s2", "sigma0"])


# tau, c from top and mid pre-injection fits
tc = []
for pair in ("top", "mid"):
    fit = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv")
    pre = fit[fit["peak_in_band"].astype(bool) & (fit["t_h"] < 0)]
    tc.append((float(pre["tau_s"].median()), float(pre["c"].median())))
TAU, C = float(np.mean([a for a, _ in tc])), float(np.mean([b for _, b in tc]))
bot = runs("bot", K_BOT_CM)
pre = bot[bot["t_h"] < 0]; post = bot[bot["t_h"] >= 0].reset_index(drop=True)
s0_ref, s2_ref = float(pre["sigma0"].mean()), float(pre["s2"].mean())
m_ref = brentq(lambda m: float(_cole_cole_imag(s0_ref, m, TAU, C, 1.0)) - s2_ref, 1e-6, 0.5)
cal = calibrate_sip_reference(reference_tau_s=TAU, reference_c=C, reference_chargeability=m_ref,
                              reference_fluid_conductivity_s_m=REF_FLUID * 1e-4, reference_ionic_strength_mol_l=I0,
                              reference_sigma0_us_cm=s0_ref, porosity=POROSITY)
th = np.concatenate([[float(pre["t_h"].mean())], post["t_h"].to_numpy()])
dobs = np.concatenate([[0.0], post["s2"].to_numpy() - s2_ref])
t_s = np.maximum(post["t_h"].to_numpy() * 3600 + 240, 1.0)
po = J.po
t_post_h = po["time"].values / 3600
draws = po["delta_sigma"].sel(experiment=2).stack(s=("chain", "draw")).values[:, 2, :]
plo, pmid, phi_ = np.nanpercentile(draws, [5, 50, 95], axis=1)
dpaper = np.interp(th, t_post_h, pmid)
m_ = th >= 0
rm = lambda a: float(np.sqrt(np.mean((a[m_] - dobs[m_]) ** 2)))

out = {"bottom_pair": {"calibration": cal.model_dump(), "m_ref_from_sigma_imag": m_ref,
                       "rmse_uS_cm": {"paper": rm(dpaper)}, "after65h_mean_uS_cm": {"observed": float(dobs[th > 65].mean()),
                                                                                   "paper": float(dpaper[th > 65].mean())}},
       "outflow": {}}
pred_bot = {}
for name, p in SETS.items():
    seg_mode, q = MODE.get(name, ("point", 0.0))
    ts_s = float(p.get("surface_relaxation_time_h", 0.0)) * 3600
    pos = [X_BOT] if seg_mode == "point" else electrode_segment_positions(X_BOT, K_BOT_CM, 0.0175, 13)
    r = J.simulate_cation_exchange(J.build(J.EXPS["ZnBr2"], p, list(t_s)).model_copy(
        update={"observation_positions_m": pos, "max_wall_time_s": 120.0}))
    if r.solver_status != "ok":
        raise RuntimeError(f"{name}: {r.solver_status}")
    g = lambda sp: np.array(r.aqueous_at_positions_mmol_l[sp])
    br, me, zn = g("Br"), g("Me"), g("Zn")
    szn = np.array(r.sorbed_at_positions_mmol_g["Zn"])
    n = br.shape[0]
    scale = REF_FLUID / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)
    fluid = np.hstack([np.full((n, 1), REF_FLUID), (EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)) * scale]) * 1e-4
    ionic = np.hstack([np.full((n, 1), I0), I0 + 0.5 * (br + 4 * (me - 5.1) + 4 * zn) / 1000.0])
    theta = np.hstack([np.zeros((n, 1)), 2 * szn / p["smax"]])
    b = float(np.mean([p["b_top"], p["b_mid"]])) if "b_top" in p else float(np.mean(list(B_V2.values())))
    if n == 1:
        pr = predict_sip_from_column_state(cal, list(th * 3600), list(fluid[0]), list(ionic[0]), {"Zn": list(theta[0])},
                                           {"Zn": p["kappa_Zn"]}, b, tau_salinity_exponent=q,
                                           surface_relaxation_time_s=ts_s)
    else:
        pr = predict_sip_over_electrode_segment(cal, list(th * 3600), pos, fluid.tolist(), ionic.tolist(),
                                                {"Zn": theta.tolist()}, {"Zn": p["kappa_Zn"]}, b, tau_salinity_exponent=q,
                                                surface_relaxation_time_s=ts_s)
    d = np.array(pr.delta_sigma_imag_us_cm)
    pred_bot[name] = d
    out["bottom_pair"]["rmse_uS_cm"][name] = rm(d)
    out["bottom_pair"]["after65h_mean_uS_cm"][name] = float(d[th > 65].mean())

    # NaBr / CaBr2 outflow with this set's column parameters
    for exp in ("NaBr", "CaBr2"):
        own = INDEP[exp]["params"]
        q = {k: p[k] for k in ("porosity", "dispersivity", "smax", "K_Me", "kd_Me")}
        q.update({k: v for k, v in own.items() if k in ("K_Na", "K_Ca", "K_Mg", "kd_NaCa")})
        cfg = J.EXPS[exp]
        rr = J.simulate_cation_exchange(J.build(cfg, q, cfg["t"]).model_copy(update={"max_wall_time_s": 120.0}))
        row = out["outflow"].setdefault(exp, {"own_fit_in_sample": INDEP[exp]["rmse"]})
        row[name] = ({sp: round(float(np.sqrt(np.mean((np.array(rr.outflow_mmol_l[sp]) - y) ** 2))), 3)
                      for sp, y in cfg["obs"].items()} if rr.solver_status == "ok" else rr.solver_status)

fig, ax = plt.subplots(figsize=(8, 5))
ax.fill_between(t_post_h, plo, phi_, color="#4C78A8", alpha=0.2, lw=0, label="Paper's model, 90 % band (check)")
ax.plot(t_post_h, pmid, "--", color="#4C78A8", lw=1.8, label=f"Paper's model, median (check), RMSE {rm(dpaper):.3f}")
ax.plot(th, dobs, ".", ms=3, color="black", label="Measured Δσ″ (1 Hz), never fitted")
sty = {"outflow_only": ("0.6", ":"), "joint_v1": ("#E45756", ":"), "joint_v2": ("#F58518", "--"),
       "v3_point": ("#54A24B", "-"), "v3_segment": ("#B279A2", "-"), "v4_relax": ("#E45756", "-")}
for name, d in pred_bot.items():
    ax.plot(th, d, sty[name][1], color=sty[name][0], lw=2, label=f"Agent, {name.replace('_', ' ')}, RMSE {rm(d):.3f}")
ax.set_xlim(-14, 96); ax.grid(alpha=0.3)
ax.set_xlabel("Time since injection start (h)"); ax.set_ylabel("Δσ″ at 1 Hz (µS/cm)")
ax.set_title("ZnBr2 on OM01, bottom pair (x = 12.15 cm): held-out prediction", loc="left", fontsize=11)
ax.legend(fontsize=8, loc="lower left")
fig.tight_layout()
fig.savefig(f"{OUT_DIR}/heldout_bottom_pair.png", dpi=150)
json.dump(out, open(f"{OUT_DIR}/heldout_coupled.json", "w"), indent=1, default=float)
print(json.dumps({k: (v if k == "outflow" else {kk: vv for kk, vv in v.items() if kk != "calibration"}) for k, v in out.items()},
                 indent=1, default=float))
