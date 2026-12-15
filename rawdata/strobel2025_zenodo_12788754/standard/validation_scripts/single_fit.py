"""Fit one experiment at a time; only parameters that experiment constrains are free."""
import sys, json, os, time, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from scipy.optimize import least_squares
import joint_fit as J

EXP = sys.argv[1]
FREE = {"ZnBr2": ["porosity", "dispersivity", "smax", "K_Me", "K_Zn", "kd_Me", "kd_Zn", "kprecip_Zn", "cin_Br_Zn"],
        "NaBr": ["porosity", "dispersivity", "smax", "K_Na", "K_Me", "kd_NaCa", "kd_Me"],
        "CaBr2": ["porosity", "dispersivity", "smax", "K_Ca", "K_Mg", "kd_NaCa"]}[EXP]
cfg = J.EXPS[EXP]
# ZN_SD: Zn outflow was never detected (all zeros). With the paper's cation sd of 0.5 mmol/L the fit
# cannot see a 0.05 mmol/L leak, so optionally treat Zn as a below-detection observation with a tight sd.
SD = dict(J.SD)
if os.environ.get("ZN_SD"):
    SD["Zn"] = float(os.environ["ZN_SD"])
TAG = os.environ.get("TAG", "")
base = dict(zip(J.NAMES, np.clip(J.START, J.LO, J.HI)))
idx = [J.NAMES.index(n) for n in FREE]
lo = np.log([J.LO[i] for i in idx]); hi = np.log([J.HI[i] for i in idx])


SIM_LIMIT_S = int(os.environ.get("SIM_LIMIT_S", "0"))   # 0 = no limit
N_TIMEOUTS = [0]


def _alarm(signum, frame):
    raise TimeoutError("simulation exceeded SIM_LIMIT_S")


signal.signal(signal.SIGALRM, _alarm)


def sim(logx):
    p = dict(base); p.update(dict(zip(FREE, np.exp(logx))))
    signal.alarm(SIM_LIMIT_S)
    try:
        r = J.simulate_cation_exchange(J.build(cfg, p, cfg["t"]))
    except TimeoutError:
        N_TIMEOUTS[0] += 1
        raise RuntimeError("timeout")
    finally:
        signal.alarm(0)
    if r.solver_status != "ok":
        raise RuntimeError(r.solver_status)
    return {sp: np.array(r.outflow_mmol_l[sp]) for sp in cfg["obs"]}


def rmse(s):
    return {sp: round(float(np.sqrt(np.mean((s[sp] - y) ** 2))), 3) for sp, y in cfg["obs"].items()}


def resid(logx):
    try:
        s = sim(logx)
    except (RuntimeError, ValueError):
        return np.full(len(cfg["t"]) * len(cfg["obs"]), 1e3)
    return np.concatenate([(s[sp] - y) / SD[sp] for sp, y in cfg["obs"].items()])


KD_MAX = float(os.environ.get("KD_MAX", "0.1"))
if os.environ.get("INDEPENDENT"):
    # Independent of the paper's model: no posterior values. Start from the measured column
    # properties (Geochem_data.xlsx, Columns_general, OM01: porosity 0.604, CEC 0.120 mmol/g) and
    # generic values; bounds are broad physical ranges.
    base = {"porosity": 0.604, "dispersivity": 0.005, "smax": 0.120,
            "K_Me": 0.05, "K_Zn": 0.05, "K_Na": 0.05, "K_Ca": 0.05, "K_Mg": 0.05,
            "kd_Me": 1e-3, "kd_Zn": 1e-3, "kd_NaCa": 1e-3, "kprecip_Zn": 1e-5, "cin_Br_Zn": 20.3}
    BROAD = {"porosity": (0.3, 0.8), "dispersivity": (1e-4, 0.1), "smax": (0.02, 0.5),
             "K_Me": (1e-4, 10), "K_Zn": (1e-4, 10), "K_Na": (1e-4, 10), "K_Ca": (1e-4, 10), "K_Mg": (1e-4, 10),
             "kd_Me": (1e-7, KD_MAX), "kd_Zn": (1e-7, KD_MAX), "kd_NaCa": (1e-7, KD_MAX),
             "kprecip_Zn": (1e-8, 1e-2), "cin_Br_Zn": (15.0, 30.0)}
    lo = np.log([BROAD[n][0] for n in FREE]); hi = np.log([BROAD[n][1] for n in FREE])
if os.environ.get("START_FROM"):
    keys = os.environ.get("START_KEYS")
    src = json.load(open(os.environ["START_FROM"]))["params"]
    base.update({k: v for k, v in src.items() if not keys or k in keys.split(",")})
x0 = np.clip(np.log([base[n] for n in FREE]), lo, hi)
t0 = time.time()
s0 = sim(x0)
res = least_squares(resid, x0, bounds=(lo, hi), method="trf", max_nfev=30, x_scale="jac", diff_step=1e-3)
s = sim(res.x)
out = {"experiment": EXP, "sd": SD, "sim_timeouts": N_TIMEOUTS[0], "sim_limit_s": SIM_LIMIT_S, "params": {n: float(v) for n, v in zip(FREE, np.exp(res.x))},
       "at_bound": [n for n, v, l, h in zip(FREE, res.x, lo, hi) if min(v - l, h - v) < 0.01],
       "cost": float(res.cost), "nfev": int(res.nfev), "message": res.message,
       "minutes": round((time.time() - t0) / 60, 1),
       "rmse_start": rmse(s0), "rmse": rmse(s),
       "pred": {sp: [round(float(v), 2) for v in s[sp]] for sp in cfg["obs"]},
       "obs": {sp: [round(float(v), 2) for v in y] for sp, y in cfg["obs"].items()}}
json.dump(out, open(f"{J.OUT}/single_fit_{EXP}{TAG}.json", "w"), indent=1)
print(json.dumps({k: out[k] for k in ["experiment", "sim_timeouts", "params", "at_bound", "cost", "nfev", "minutes", "rmse_start", "rmse"]}, indent=1))
