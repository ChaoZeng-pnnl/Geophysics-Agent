"""Compare the agent's σ″ fits with the paper's Δσ″ data and posterior decomposition (ZnBr2 OM01)."""
from pathlib import Path
import numpy as np, pandas as pd, xarray as xr
import sys
sys.path.insert(0, "/tmp/claude-278571/-rcfs-projects-DVZ-XCT-Chao-AGENT-Chao-TEST/ebf1fc39-e679-4e1e-9320-33919be5db7c/scratchpad/scripts")
from delta_sigma_compare import PAPER
BASE = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/DataPublication")

ST = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/standard")
STORE = BASE / "RTM_output/reduced_data_sets/2024-06-27T18_39_30__with_sip__sparse_chem_data.zarr"
paper = pd.read_csv(PAPER); paper.columns = ["t_h", "d6", "d9", "d12"]
PCOL = {"top": "d6", "mid": "d9", "bot": "d12"}

def agent_vs_paper_delta(pair):
    fit = pd.read_csv(ST / f"agent_fit_{pair}.csv")
    base = fit[fit.t_h < 0].d_sigma_uS_cm.mean()
    fit["delta_agent"] = fit.d_sigma_uS_cm - base
    p = paper[["t_h", PCOL[pair]]].dropna()
    ys = np.interp(p.t_h.values, fit.t_h.values, fit.delta_agent.values)
    x = p[PCOL[pair]].values
    r = np.corrcoef(ys, x)[0, 1]
    return r, np.polyfit(x, ys, 1)[0]

def posterior_decomposition():
    po = xr.open_zarr(STORE, group="posterior", consolidated=True)
    ob = xr.open_zarr(STORE, group="observed_data", consolidated=True)
    e = 2  # ZnBr2
    tot = po["delta_sigma"].sel(experiment=e).median(dim=("chain", "draw"))
    srb = po["delta_sigma_sorbed"].sel(experiment=e).median(dim=("chain", "draw"))
    trc = po["delta_sigma_tracer"].sel(experiment=e).median(dim=("chain", "draw"))
    t = po["time"].values / 3600.0
    out = {}
    for j in range(3):
        xs = ob["x_sip"].values[j]
        s_at = srb.sel(x_sip=xs).values; t_at = trc.sel(x_sip=xs).values; tot_at = tot.sel(x_sip=xs).values
        peak = np.argmax(np.abs(tot_at))
        out[f"pair_x{xs:.4f}"] = {"max_total_uS_cm": float(np.max(tot_at)), "t_at_max_h": float(t[peak]),
                                  "sorbed_at_max": float(s_at[peak]), "tracer_at_max": float(t_at[peak])}
    return out

if __name__ == "__main__":
    for pair in ["top", "mid", "bot"]:
        r, slope = agent_vs_paper_delta(pair)
        print(f"agent Δd_sigma vs paper Δσ″ ({pair}): Pearson r={r:.3f}, slope={slope:.3f}")
    print("paper posterior decomposition (median, µS/cm):")
    for k, v in posterior_decomposition().items():
        print(" ", k, {kk: round(vv, 4) for kk, vv in v.items()})
