"""Rerun the agent's fluid-only test on ZnBr2 OM01 with chargeability errors from sweep repeatability.

The first run (fluid_only_stages_<pair>.csv) took each stage's chargeability m and its error from one
sigma'' spectrum fit; those errors are 20-80 % of m, so the test could hardly reject anything.
Here:
  - m per sweep = d_sigma / (sigma_0 + d_sigma) (Seigel, as in the agent's characterization tool),
    with d_sigma from the agent's sigma'' fit (agent_fit_<pair>.csv) and sigma_0 = sigma' at the
    lowest measured frequency of that sweep;
  - per-sweep noise = standard deviation of m over the pre-injection sweeps (t < 0, stable column);
  - stage m = mean over sweeps within +/- 0.5 h of the outflow sample; stage error = per-sweep noise /
    sqrt(n) and, as a conservative alternative, the per-sweep noise itself.
Fluid conductivity and ionic strength per stage are the same as in the first run. Same six settings.

Usage: fluid_only_repeat.py <standard_dir> <out_dir>
"""
import sys, json, io
from pathlib import Path
from datetime import datetime, timedelta
import numpy as np, pandas as pd

STD = Path(sys.argv[1]); OUT = Path(sys.argv[2])
sys.path.insert(0, "/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/Modeling-tool")
from tools.fluid_correction import fluid_only_chargeability  # noqa: E402

RUNS = STD / "ZnBr2_OM01"
T0 = datetime(2023, 5, 8, 9, 15)
K_CM = {"top": 2.00, "mid": 2.14}
WINDOW_H = 0.5


def read_run(path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("X_Value"))
    df = pd.read_csv(io.StringIO("\n".join(lines[i:]))).dropna(axis=1, how="all")
    return df["Frequency[Hz]"].to_numpy(float), df["Phase_Shift[rad]"].to_numpy(float), df["Impedance[Ohms]"].to_numpy(float)


def sigma0_series(pair):
    rows = []
    for meta_path in sorted(RUNS.glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(meta_path.read_text())
        t_h = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        f, phi, z = read_run(Path(str(meta_path)[: -len(".meta.json")]))
        sig = 1.0 / (K_CM[pair] / 100.0 * z) * 1e4          # µS/cm
        j = int(np.argmin(f))
        rows.append((t_h, float(sig[j] * np.cos(phi[j]))))
    rows.sort()
    return pd.DataFrame(rows, columns=["t_h", "sigma0_uS_cm"])


def run(pair):
    fit = pd.read_csv(STD / f"agent_fit_{pair}.csv").sort_values("t_h").reset_index(drop=True)
    s0 = sigma0_series(pair)
    if len(s0) != len(fit) or np.max(np.abs(s0["t_h"].to_numpy() - fit["t_h"].to_numpy())) > 0.02:
        raise RuntimeError(f"{pair}: sweep times in agent_fit and run files do not line up")
    fit["sigma0"] = s0["sigma0_uS_cm"].to_numpy()
    fit["m"] = fit["d_sigma_uS_cm"] / (fit["sigma0"] + fit["d_sigma_uS_cm"])
    ok = fit["peak_in_band"].astype(bool) & np.isfinite(fit["m"])
    pre = fit[ok & (fit["t_h"] < 0)]
    noise = float(pre["m"].std(ddof=1))
    fit_err_median = float((fit["d_sigma_std_uS_cm"] * fit["sigma0"] / (fit["sigma0"] + fit["d_sigma_uS_cm"]) ** 2)[ok].median())

    st = pd.read_csv(STD / f"fluid_only_stages_{pair}.csv")
    m_st, n_st = [], []
    for t in st["t_h"]:
        w = fit[ok & (np.abs(fit["t_h"] - t) <= WINDOW_H)]
        if len(w) == 0:
            w = fit[ok].iloc[[int(np.argmin(np.abs(fit.loc[ok, "t_h"] - t)))]]
        m_st.append(float(w["m"].mean())); n_st.append(len(w))
    st["m_rep"] = m_st; st["n_sweeps"] = n_st

    rows, points = [], {}
    for err_mode in ["noise_over_sqrt_n", "noise_per_sweep"]:
        m_std = [noise / np.sqrt(n) if err_mode == "noise_over_sqrt_n" else noise for n in n_st]
        for ferr in [0.01, 0.05]:
            for r_pore in [1e-5, 1e-4, 1e-3]:
                res = fluid_only_chargeability(
                    labels=list(st["label"]), fluid_conductivity_sm=list(st["fluid_S_m"]),
                    ionic_strength_mol_l=list(st["I_mol_L"]), observed_chargeability=m_st,
                    observed_chargeability_std=m_std, mean_pore_radius_m=r_pore,
                    fluid_conductivity_std_sm=[ferr * x for x in st["fluid_S_m"]])
                pts = res.points
                worst = max(pts[1:], key=lambda p: min(abs(p.residual_sigma_constant or 0), abs(p.residual_sigma_scaled or 0)))
                n_fail = sum(1 for p in pts[1:] if min(abs(p.residual_sigma_constant or 0), abs(p.residual_sigma_scaled or 0)) > 2)
                rows.append({"pair": pair, "m_error": err_mode, "fluid_error_frac": ferr, "pore_radius_m": r_pore,
                             "verdict": res.verdict, "stages_beyond_2sigma_both_readings": n_fail,
                             "worst_stage": worst.label,
                             "worst_residual_constant": worst.residual_sigma_constant,
                             "worst_residual_scaled": worst.residual_sigma_scaled})
                if err_mode == "noise_over_sqrt_n" and ferr == 0.05 and r_pore == 1e-4:
                    points = [p.model_dump() for p in pts]
    pd.DataFrame(points).to_csv(OUT / f"fluid_only_repeat_points_{pair}_r1e-4_fluid5pct.csv", index=False)
    st.to_csv(OUT / f"fluid_only_repeat_stages_{pair}.csv", index=False)
    return {"pair": pair, "m_noise_per_sweep": noise, "n_pre_sweeps": int(len(pre)),
            "median_single_fit_m_error": fit_err_median,
            "median_first_run_stage_m_std": float(st["m_std"].median())}, rows


if __name__ == "__main__":
    info, allrows = [], []
    for pair in ["top", "mid"]:
        i, rows = run(pair); info.append(i); allrows += rows
    pd.DataFrame(allrows).to_csv(OUT / "fluid_only_repeat_sensitivity.csv", index=False)
    print(json.dumps(info, indent=1))
    print(pd.DataFrame(allrows)[["pair", "m_error", "fluid_error_frac", "pore_radius_m", "verdict",
                                 "stages_beyond_2sigma_both_readings", "worst_stage",
                                 "worst_residual_constant", "worst_residual_scaled"]].to_string(index=False))
