"""Column-parameter transfer: hold porosity, dispersivity, s_max, K_Me, kd_Me from each ZnBr2 parameter
set; refit only the species constants of NaBr (K_Na, kd_NaCa) and CaBr2 (K_Ca, K_Mg, kd_NaCa) to their own
outflow. A column description that transfers should fit those experiments with species constants alone.
Usage: heldout_transfer.py <standard_dir> <out_dir>"""
import sys, os, json
STD_DIR, OUT_DIR = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, OUT_DIR]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from scipy.optimize import least_squares
import joint_fit as J
base = json.load(open(f"{STD_DIR}/transport_fit/single_fit_ZnBr2_indep.json"))["params"]
SETS = {"outflow_only": base,
        "joint_v1": {**base, **json.load(open(f"{STD_DIR}/electrical_model/sip_coupled_zn_joint.json"))["params"]},
        "joint_v2": {**base, **json.load(open(f"{STD_DIR}/electrical_model/sip_coupled_zn_joint_v2.json"))["params"]}}
for _n, _f in (("v3_point", "sip_coupled_zn_joint_v3_q_point.json"), ("v3_segment", "sip_coupled_zn_joint_v3_q_geometric.json"),
               ("v4_relax", "sip_coupled_zn_joint_v4_relax.json"),
               ("v5_spectral", "sip_coupled_zn_joint_v5_spectral.json"),
               ("v7_tied_hold", "v7_per_pair_tau/sip_coupled_zn_joint_v7_tied_hold.json"),
               ("v7_tied_all", "v7_per_pair_tau/sip_coupled_zn_joint_v7_tied_all.json")):
    if os.path.exists(f"{STD_DIR}/electrical_model/{_f}"):
        SETS[_n] = {**base, **json.load(open(f"{STD_DIR}/electrical_model/{_f}"))["params"]}
ONLY = os.environ.get("ONLY")
if ONLY:
    SETS = {k: v for k, v in SETS.items() if k in ONLY.split(",")}
_prev = f"{OUT_DIR}/heldout_transfer.json"
SPEC = {"NaBr": ["K_Na", "kd_NaCa"], "CaBr2": ["K_Ca", "K_Mg", "kd_NaCa"]}
BND = {"K_Na": (1e-4, 10), "K_Ca": (1e-4, 10), "K_Mg": (1e-4, 10), "kd_NaCa": (1e-7, 0.01)}
out = json.load(open(_prev)) if (ONLY and os.path.exists(_prev)) else {}
for name, p in SETS.items():
    col = {k: p[k] for k in ("porosity", "dispersivity", "smax", "K_Me", "kd_Me")}
    for exp, free in SPEC.items():
        cfg = J.EXPS[exp]
        own = json.load(open(f"{STD_DIR}/transport_fit/single_fit_{exp}_indep.json"))["params"]
        def sim(lx):
            q = dict(col, **dict(zip(free, np.exp(lx))))
            r = J.simulate_cation_exchange(J.build(cfg, q, cfg["t"]).model_copy(update={"max_wall_time_s": 60.0}))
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
        x0 = np.clip(np.log([own[k] for k in free]), lo, hi)
        sol = least_squares(res, x0, bounds=(lo, hi), method="trf", max_nfev=20, x_scale="jac", diff_step=1e-3)
        s = sim(sol.x)
        out.setdefault(exp, {})[name] = {"rmse": {sp: round(float(np.sqrt(np.mean((s[sp] - y) ** 2))), 3) for sp, y in cfg["obs"].items()},
                                         "species_constants": {k: float(v) for k, v in zip(free, np.exp(sol.x))}}
        print(exp, name, out[exp][name]["rmse"], flush=True)
for exp in SPEC:
    out[exp]["own_fit_all_free_in_sample"] = json.load(open(f"{STD_DIR}/transport_fit/single_fit_{exp}_indep.json"))["rmse"]
json.dump(out, open(f"{OUT_DIR}/heldout_transfer.json", "w"), indent=1)
