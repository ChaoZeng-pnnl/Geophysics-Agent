"""Held-out test: apply the Zn-calibrated transport parameters to the NaBr and CaBr2 experiments.

Only the column-level parameters (porosity, dispersivity, s_max, Me sorption constants) come from
the ZnBr2 calibration. Everything experiment-specific (flow, inflow concentrations, injection
duration) comes from the paper's fixed_params and workbook. Cation constants for Na, Ca, Mg use the
paper's posterior medians, because the calibration never saw those species.
"""
import sys, json
sys.path.insert(0, "/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/Modeling-tool")
import numpy as np, xarray as xr
from src.schema import CationExchangeInput, InflowSegment
from tools.cation_exchange_transport import simulate_cation_exchange

DP = "/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/DataPublication"
STORE = f"{DP}/RTM_output/reduced_data_sets/2024-06-27T18_39_30__with_sip__sparse_chem_data.zarr"
CAL = dict(K_Me=0.00847, smax=0.2, k_desorb_Me=1e-5, porosity=0.57689, dispersivity=0.0119)
CEC_MEASURED = 0.120029  # Columns_general: OM01 CEC [mmol_e/g]

po = xr.open_zarr(STORE, group="posterior", consolidated=True)
ob = xr.open_zarr(STORE, group="observed_data", consolidated=True)
med = lambda k: float(po[k].median())

def base(species, charges, sorbing, init, inj_conc, inj_h, bg, Q, K, kd, smax):
    return CationExchangeInput(
        species=species, charges=charges, sorbing=sorbing,
        initial_concentrations_mmol_l=init,
        background=InflowSegment(duration_s=1e12, concentrations_mmol_l=bg),
        injection=[InflowSegment(duration_s=inj_h * 3600.0, concentrations_mmol_l=inj_conc)],
        flow_ml_h=Q, column_length_m=0.18, column_radius_m=0.0175,
        porosity=CAL["porosity"], dispersivity_m=CAL["dispersivity"], molecular_diffusion_m2_s=1e-9,
        solid_density_g_cm3=2.46, smax_mmol_g=smax, half_saturation_mmol_l=K, k_desorb_s=kd,
        n_cells=180, observation_times_s=[])

def run(name, species, cfg, obs_t, obs):
    res = {}
    out = {}
    for smax_label, smax in [("calibrated_smax", CAL["smax"]), ("measured_CEC", CEC_MEASURED)]:
        p = base(species=cfg["species"], charges=cfg["charges"], sorbing=cfg["sorbing"], init=cfg["init"],
                 inj_conc=cfg["inj"], inj_h=cfg["inj_h"], bg=cfg["bg"], Q=cfg["Q"],
                 K=cfg["K"], kd=cfg["kd"], smax=smax).model_copy(update={"observation_times_s": list(obs_t)})
        r = simulate_cation_exchange(p)
        row = {"solver_status": r.solver_status, "mass_balance": r.mass_balance_error}
        for sp in cfg["compare"]:
            pred = np.array(r.outflow_mmol_l[sp]); y = obs[sp]
            row[sp] = {"rmse": round(float(np.sqrt(np.mean((pred - y) ** 2))), 3),
                       "pred_max": round(float(pred.max()), 2), "obs_max": round(float(y.max()), 2),
                       "pred": [round(float(v), 2) for v in pred]}
        out[smax_label] = row
    return out

if __name__ == "__main__":
    # NaBr: Na and Br inflow 8.8, Me inflow 5.1, Q 11.9 mL/h, injection 72.1 h.
    t_na = ob["chem_time_0"].values
    obs_na = {"Na": ob["y_chem_Na_0"].values, "Me": ob["y_chem_Me_0"].values, "Br": ob["y_tracer_0"].values}
    cfg_na = dict(species=["Br", "Na", "Me"], charges={"Br": 0, "Na": 1, "Me": 2}, sorbing=["Na", "Me"],
                  init={"Br": 0.0, "Na": 0.0, "Me": 5.1}, inj={"Br": 8.8, "Na": 8.8, "Me": 5.1}, inj_h=72.1,
                  bg={"Br": 0.0, "Na": 0.0, "Me": 5.1}, Q=11.9,
                  K={"Na": med("K_sorb_Na+"), "Me": CAL["K_Me"]},
                  kd={"Na": med("k_desorb_Na_Ca"), "Me": CAL["k_desorb_Me"]},
                  compare=["Na", "Me", "Br"])
    # CaBr2: Br 16.0, Ca 11.4, Mg 1.8, Q 11.5 mL/h, injection 46.38 h (2023-05-03 09:15 to 05-05 07:38).
    t_ca = ob["chem_time_1"].values
    obs_ca = {"Ca": ob["y_chem_Ca_1"].values, "Mg": ob["y_chem_Mg_1"].values, "Br": ob["y_tracer_1"].values}
    cfg_ca = dict(species=["Br", "Ca", "Mg"], charges={"Br": 0, "Ca": 2, "Mg": 2}, sorbing=["Ca", "Mg"],
                  init={"Br": 0.0, "Ca": 3.4, "Mg": 1.8}, inj={"Br": 16.0, "Ca": 11.4, "Mg": 1.8}, inj_h=46.383,
                  bg={"Br": 0.0, "Ca": 3.4, "Mg": 1.8}, Q=11.5,
                  K={"Ca": med("K_sorb_Ca2+"), "Mg": med("K_sorb_Mg2+")},
                  kd={"Ca": med("k_desorb_Na_Ca"), "Mg": med("k_desorb_Na_Ca")},
                  compare=["Ca", "Mg", "Br"])
    results = {"NaBr": {"obs_times_h": (t_na / 3600).round(2).tolist(), **run("NaBr", None, cfg_na, t_na, obs_na)},
               "CaBr2": {"obs_times_h": (t_ca / 3600).round(2).tolist(), **run("CaBr2", None, cfg_ca, t_ca, obs_ca)}}
    obs_all = {"NaBr": {k: v.round(2).tolist() for k, v in obs_na.items()},
               "CaBr2": {k: v.round(2).tolist() for k, v in obs_ca.items()}}
    results["observed"] = obs_all
    json.dump(results, open("/tmp/claude-278571/-rcfs-projects-DVZ-XCT-Chao-AGENT-Chao-TEST/ebf1fc39-e679-4e1e-9320-33919be5db7c/scratchpad/heldout_na_ca.json", "w"), indent=1, default=float)
    for exp in ["NaBr", "CaBr2"]:
        for lab in ["calibrated_smax", "measured_CEC"]:
            row = results[exp][lab]
            summ = {k: v["rmse"] for k, v in row.items() if isinstance(v, dict)}
            print(exp, lab, row["solver_status"], "mb", round(row["mass_balance"], 4), summ)
