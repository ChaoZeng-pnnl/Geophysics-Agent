"""q in tau = tau_ref (sigma_w/sigma_w,ref)^-q from the measured tau series (top and mid, ZnBr2), using the
agent's transport model (joint v2 parameters) for the fluid at each electrode. Sweeps with the
relaxation peak outside the band are dropped; front passages (0-8 h, 48-62 h) are excluded in the
primary fit and kept in a sensitivity fit.  Usage: tau_salinity.py <standard_dir> <out_dir>"""
import sys, os, json
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import joint_fit as J
from tools.sip_column_coupling import fit_tau_salinity_exponent
X = {"top": 0.0595, "mid": 0.0915}
REF = 808.0
v2s = json.load(open(f"{STD_DIR}/fluid_only_v2/fluid_only_v2_summary.json")); EC = v2s["ec_relation_uS_cm"]
p = {**json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"],
     **json.load(open(f"{STD_DIR}/electrical_model/sip_coupled_zn_joint_v2.json"))["params"]}
out = {}
allx = {"primary": ([], []), "all": ([], [])}
for pair in X:
    f = pd.read_csv(f"{STD_DIR}/agent_fit_{pair}.csv").sort_values("t_h")
    f = f[f["peak_in_band"].astype(bool)].reset_index(drop=True)
    pre = f[f["t_h"] < 0]; post = f[f["t_h"] >= 0].reset_index(drop=True)
    t_s = np.maximum(post["t_h"].to_numpy() * 3600 + 240, 1.0)
    order = np.argsort(t_s); inv = np.empty_like(order); inv[order] = np.arange(len(order))
    r = J.simulate_cation_exchange(J.build(J.EXPS["ZnBr2"], p, list(t_s)).model_copy(update={"observation_positions_m": [X[pair]]}))
    br, me, zn = (np.array(r.aqueous_at_positions_mmol_l[s][0])[inv] for s in ("Br", "Me", "Zn"))
    scale = REF / (EC["e0"] + EC["e_divalent_per_mmolL"] * 5.1)
    fl = (EC["e0"] + EC["e_Br_per_mmolL"] * br + EC["e_divalent_per_mmolL"] * (me + zn)) * scale * 1e-4
    tau_ref = float(pre["tau_s"].median())
    tau = np.concatenate([pre["tau_s"].to_numpy(), post["tau_s"].to_numpy()])
    fluid = np.concatenate([np.full(len(pre), REF * 1e-4), fl])
    th = np.concatenate([pre["t_h"].to_numpy(), post["t_h"].to_numpy()])
    keep = ~(((th >= 0) & (th < 8)) | ((th >= 48) & (th < 62)))
    res = {}
    for name, m in (("primary", keep), ("all", np.ones_like(keep))):
        fit = fit_tau_salinity_exponent(list(tau[m]), list(fluid[m]), tau_ref, REF * 1e-4)
        res[name] = fit.model_dump()
        allx[name][0].extend(np.log(tau[m] / tau_ref)); allx[name][1].extend(np.log(fluid[m] / (REF * 1e-4)))
    late = th > 65
    res["tau_ref_s"] = tau_ref
    res["after65h_tau_over_ref"] = float(np.median(tau[late]) / tau_ref)
    out[pair] = res
    print(pair, {k: (round(v["exponent_q"], 3), round(v["exponent_q_std"], 3), v["n_sweeps"], round(v["rms_log_residual"], 3)) for k, v in res.items() if isinstance(v, dict)}, "after65h tau/ref", round(res["after65h_tau_over_ref"], 3))
for name, (yl, xl) in allx.items():
    yl, xl = np.array(yl), np.array(xl)
    q = float(-np.sum(xl * yl) / np.sum(xl * xl))
    out[f"pooled_{name}"] = q
    print("pooled", name, round(q, 3))
json.dump(out, open(f"{OUT_DIR}/tau_salinity.json", "w"), indent=1)
