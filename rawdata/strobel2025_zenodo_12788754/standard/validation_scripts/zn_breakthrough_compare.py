"""Compare the ZnBr2 OM01 outflow chemistry with the paper's model posterior.

(a) Data check: standard outflow sheet (Geochem ZnBr2_OUT_OM01) against the paper's ZnChem.csv.
(b) Model check: posterior predictive of outflow Zn (c, species inj), Me (c, species bg) and tracer,
    at the observed sampling times, with 5-95 % bands and the fraction of observations inside them.
Experiment index 2 = ZnBr2 (matches observed_data 'y_*_2').
"""
from pathlib import Path
import numpy as np, pandas as pd, xarray as xr

BASE = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/DataPublication")
ST = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/standard")
STORE = BASE / "RTM_output/reduced_data_sets/2024-06-27T18_39_30__with_sip__sparse_chem_data.zarr"
T0 = pd.Timestamp("2023-05-08 09:11:00")  # first outflow sample, the paper's chem time zero

def data_check():
    sheet = pd.read_excel(BASE / "Geochem_data.xlsx", sheet_name="ZnBr2_OUT_OM01", header=2).iloc[1:]
    sheet = sheet[sheet["Sample Name"].notna()]
    t_h = (pd.to_datetime(sheet["Sampling Start"]) - T0).dt.total_seconds() / 3600.0
    geo = pd.DataFrame({"t_h": t_h.to_numpy(), "Br": sheet["Br"].astype(float).to_numpy(),
                        "Zn": sheet["Zn"].astype(float).to_numpy(),
                        "MeCa_Mg": (sheet["Ca"].astype(float) + sheet["Mg"].astype(float)).to_numpy()})
    paper = pd.read_csv(BASE / "ionex_sip_src/data/ZnChem.csv", sep=";")
    paper.columns = ["t_h", "Br", "Me", "Zn"]
    out = {}
    for col_geo, col_p in [("Br", "Br"), ("Zn", "Zn"), ("MeCa_Mg", "Me")]:
        g = geo[["t_h", col_geo]].dropna()
        p = paper[["t_h", col_p]].dropna()
        if g.empty:
            out[col_p] = {"n_matched": 0, "note": f"no {col_geo} values in workbook outflow sheet"}
            continue
        # match each paper sample to the nearest-in-time workbook sample within 1 h
        pairs = []
        for _, row in p.iterrows():
            idx = (g["t_h"] - row["t_h"]).abs().idxmin()
            if abs(g.loc[idx, "t_h"] - row["t_h"]) <= 1.0:
                pairs.append((row[col_p], g.loc[idx, col_geo]))
        arr = np.array(pairs)
        if len(arr) >= 3:
            rel = np.abs(arr[:, 0] - arr[:, 1]) / np.maximum(np.abs(arr[:, 1]), 1e-9)
            out[col_p] = {"n_matched": len(arr), "median_rel_diff": float(np.median(rel)),
                          "max_rel_diff": float(np.max(rel))}
        else:
            out[col_p] = {"n_matched": len(arr)}
    return out

def model_check():
    ob = xr.open_zarr(STORE, group="observed_data", consolidated=True)
    po = xr.open_zarr(STORE, group="posterior", consolidated=True)
    c = po["c"].sel(experiment=2)              # chain, draw, time, species
    tr = po["tracer"].sel(experiment=2)        # chain, draw, time
    tt = po["time"].values                     # seconds since injection start
    res = {}
    for name, da, obs_key, time_key, t_obs_key in [
        ("Zn", c.sel(species="inj"), "y_chem_Zn_2", None, "chem_time_2"),
        ("Me", c.sel(species="bg"), "y_chem_Me_2", None, "chem_time_2"),
        ("Br_tracer", tr, "y_tracer_2", None, "chem_time_2"),
    ]:
        t_obs = ob[t_obs_key].values
        y_obs = ob[obs_key].values
        arr = da.stack(s=("chain", "draw")).transpose("s", "time").values  # samples x time
        lo, med, hi = np.percentile(arr, [5, 50, 95], axis=0)
        lo_i = np.array([np.interp(t_obs, tt, lo)])[0]
        med_i = np.array([np.interp(t_obs, tt, med)])[0]
        hi_i = np.array([np.interp(t_obs, tt, hi)])[0]
        inside = (y_obs >= lo_i) & (y_obs <= hi_i)
        rmse = float(np.sqrt(np.mean((y_obs - med_i) ** 2)))
        res[name] = {"n_obs": int(len(y_obs)), "rmse_median": rmse,
                     "fraction_in_90pct_band": float(inside.mean()),
                     "obs_max": float(np.max(y_obs)), "median_max": float(np.max(med_i))}
    return res

if __name__ == "__main__":
    print("data check (standard sheet vs paper ZnChem.csv):", data_check())
    print("model check (posterior predictive vs observed):")
    for k, v in model_check().items():
        print(" ", k, v)
