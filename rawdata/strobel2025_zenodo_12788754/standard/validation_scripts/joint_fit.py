"""Joint least-squares fit of one transport parameter set to ZnBr2, NaBr and CaBr2 on OM01.

Shared: porosity, dispersivity, s_max, sorption constants per cation, kinetics, precipitation.
Per experiment (fixed from the paper): flow, inflow and initial concentrations, injection duration.
Free per experiment: inflow bromide for ZnBr2 only (paper prior centred at 20.3 mmol/L).
Residuals: observation / paper's stated sd (Br 1, cations 0.5 mmol/L).
"""
import sys, json, os
sys.path.insert(0, "/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/Modeling-tool")
import numpy as np, xarray as xr
from scipy.optimize import least_squares
from src.schema import CationExchangeInput, InflowSegment
from tools.cation_exchange_transport import simulate_cation_exchange

DP = "/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/DataPublication"
STORE = f"{DP}/RTM_output/reduced_data_sets/2024-06-27T18_39_30__with_sip__sparse_chem_data.zarr"
OUT = "/tmp/claude-278571/-rcfs-projects-DVZ-XCT-Chao-AGENT-Chao-TEST/ebf1fc39-e679-4e1e-9320-33919be5db7c/scratchpad"
ob = xr.open_zarr(STORE, group="observed_data", consolidated=True)
po = xr.open_zarr(STORE, group="posterior", consolidated=True)
med = lambda k: float(po[k].median())

EXPS = {
 "ZnBr2": dict(idx=2, t=ob["chem_time_2"].values,
    obs={"Me": ob["y_chem_Me_2"].values, "Zn": ob["y_chem_Zn_2"].values, "Br": ob["y_tracer_2"].values},
    species=["Br", "Me", "Zn"], charges={"Br": 0, "Me": 2, "Zn": 2}, sorbing=["Me", "Zn"],
    init={"Br": 0.0, "Me": 5.1, "Zn": 0.0}, inj={"Br": None, "Me": 5.1, "Zn": 10.2}, inj_h=47.8833,
    bg={"Br": 0.0, "Me": 5.1, "Zn": 0.0}, Q=11.3),
 "NaBr": dict(idx=0, t=ob["chem_time_0"].values,
    obs={"Na": ob["y_chem_Na_0"].values, "Me": ob["y_chem_Me_0"].values, "Br": ob["y_tracer_0"].values},
    species=["Br", "Na", "Me"], charges={"Br": 0, "Na": 1, "Me": 2}, sorbing=["Na", "Me"],
    init={"Br": 0.0, "Na": 0.0, "Me": 5.1}, inj={"Br": 8.8, "Na": 8.8, "Me": 5.1}, inj_h=72.1,
    bg={"Br": 0.0, "Na": 0.0, "Me": 5.1}, Q=11.9),
 "CaBr2": dict(idx=1, t=ob["chem_time_1"].values,
    obs={"Ca": ob["y_chem_Ca_1"].values, "Mg": ob["y_chem_Mg_1"].values, "Br": ob["y_tracer_1"].values},
    species=["Br", "Ca", "Mg"], charges={"Br": 0, "Ca": 2, "Mg": 2}, sorbing=["Ca", "Mg"],
    init={"Br": 0.0, "Ca": 3.4, "Mg": 1.8}, inj={"Br": 16.0, "Ca": 11.4, "Mg": 1.8}, inj_h=46.383,
    bg={"Br": 0.0, "Ca": 3.4, "Mg": 1.8}, Q=11.5),
}
SD = {"Br": 1.0, "Me": 0.5, "Zn": 0.5, "Na": 0.5, "Ca": 0.5, "Mg": 0.5}
NAMES = ["porosity", "dispersivity", "smax", "K_Me", "K_Zn", "K_Na", "K_Ca", "K_Mg",
         "kd_Me", "kd_Zn", "kd_NaCa", "kprecip_Zn", "cin_Br_Zn"]
START = [0.57689, 0.0119, 0.155, 0.0437, 0.00403, med("K_sorb_Na+"), med("K_sorb_Ca2+"), med("K_sorb_Mg2+"),
         1e-5, med("k_desorb_Zn"), med("k_desorb_Na_Ca"), med("k_precip_Zn2+"), 20.4]
LO = [0.3, 1e-4, 0.08, 0.001, 0.0005, 0.05, 0.01, 0.001, 1e-6, 1e-6, 1e-5, 1e-7, 15.0]
HI = [0.8, 0.1, 0.2, 0.1, 0.1, 5.0, 1.0, 0.1, 1e-2, 1e-2, 1e-2, 1e-3, 30.0]

def build(cfg, p, t):
    inj = dict(cfg["inj"])
    if inj.get("Br") is None:
        inj["Br"] = p["cin_Br_Zn"]
    K = {s: p[k] for s, k in [("Me", "K_Me"), ("Zn", "K_Zn"), ("Na", "K_Na"), ("Ca", "K_Ca"), ("Mg", "K_Mg")]
         if s in cfg["sorbing"]}
    kd = {}
    for s in cfg["sorbing"]:
        kd[s] = p[{"Me": "kd_Me", "Zn": "kd_Zn", "Na": "kd_NaCa", "Ca": "kd_NaCa", "Mg": "kd_NaCa"}[s]]
    return CationExchangeInput(
        species=cfg["species"], charges=cfg["charges"], sorbing=cfg["sorbing"], initial_concentrations_mmol_l=cfg["init"],
        background=InflowSegment(duration_s=1e12, concentrations_mmol_l=cfg["bg"]),
        injection=[InflowSegment(duration_s=cfg["inj_h"] * 3600.0, concentrations_mmol_l=inj)],
        flow_ml_h=cfg["Q"], column_length_m=0.18, column_radius_m=0.0175,
        porosity=p["porosity"], dispersivity_m=p["dispersivity"], molecular_diffusion_m2_s=1e-9,
        solid_density_g_cm3=2.46, smax_mmol_g=p["smax"], half_saturation_mmol_l=K, k_desorb_s=kd,
        k_precip_s={"Zn": p["kprecip_Zn"]} if "Zn" in cfg["sorbing"] else {},
        n_cells=180, observation_times_s=list(t))

def simulate_all(x):
    p = dict(zip(NAMES, x))
    out = {}
    for name, cfg in EXPS.items():
        r = simulate_cation_exchange(build(cfg, p, cfg["t"]))
        if r.solver_status != "ok":
            raise RuntimeError(f"{name}: {r.solver_status}")
        out[name] = {sp: np.array(r.outflow_mmol_l[sp]) for sp in cfg["obs"]}
    return out

def residuals(logx):
    x = np.exp(logx)
    try:
        sim = simulate_all(x)
    except Exception:
        return np.full(sum(len(c["t"]) * len(c["obs"]) for c in EXPS.values()), 1e3)
    res = []
    for name, cfg in EXPS.items():
        for sp, y in cfg["obs"].items():
            res.append((sim[name][sp] - y) / SD[sp])
    return np.concatenate(res)

if __name__ == "__main__":
    x0 = np.clip(START, LO, HI)
    print("start cost", 0.5 * np.sum(residuals(np.log(x0)) ** 2), flush=True)
    res = least_squares(residuals, np.log(x0), bounds=(np.log(LO), np.log(HI)), method="trf",
                        max_nfev=40, x_scale="jac", diff_step=1e-3)
    x = np.exp(res.x)
    sim = simulate_all(x)
    summary = {"params": dict(zip(NAMES, [float(v) for v in x])), "cost": float(res.cost), "nfev": int(res.nfev),
               "message": res.message, "rmse": {}}
    for name, cfg in EXPS.items():
        summary["rmse"][name] = {sp: round(float(np.sqrt(np.mean((sim[name][sp] - y) ** 2))), 3)
                                 for sp, y in cfg["obs"].items()}
    summary["pred"] = {name: {sp: [round(float(v), 2) for v in sim[name][sp]] for sp in cfg["obs"]}
                       for name, cfg in EXPS.items()}
    json.dump(summary, open(f"{OUT}/joint_fit.json", "w"), indent=1)
    print(json.dumps({"params": summary["params"], "rmse": summary["rmse"], "cost": summary["cost"],
                      "nfev": summary["nfev"], "message": summary["message"]}, indent=1))
