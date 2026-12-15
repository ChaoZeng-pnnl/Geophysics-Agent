"""Run the agent's σ″ Cole-Cole fit (Characterization-tool) on each standard ZnBr2 OM01 sweep.

σ″ = -σ sin φ with σ = 1/(k Z), in S/m, as in the standard runs (k in m).
Output: per pair, time (h since 8 May 09:15 CEST), fitted d_sigma (µS/cm), tau, c, rmse, warnings.
"""
import sys, json
sys.path.insert(0, "/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/Characterization-tool")
from pathlib import Path
from datetime import datetime, timedelta
import io
import numpy as np, pandas as pd
from src.drt.sigma_imag import fit_sigma_imag_spectrum

ST = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/standard/ZnBr2_OM01")
T0 = datetime(2023, 5, 8, 9, 15)

def read(path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("X_Value"))
    df = pd.read_csv(io.StringIO("\n".join(lines[i:]))).dropna(axis=1, how="all")
    return df["Frequency[Hz]"].to_numpy(float), df["Phase_Shift[rad]"].to_numpy(float), df["Impedance[Ohms]"].to_numpy(float)

def run(pair):
    rows = []
    for mp in sorted(ST.glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(mp.read_text())
        t_h = (datetime.fromisoformat(meta["measured_at"]) + timedelta(hours=2) - T0).total_seconds() / 3600
        f, phi, z = read(Path(str(mp)[:-len(".meta.json")]))
        sig_imag = -(1.0 / ((meta["geometric_factor_cm"] / 100) * z)) * np.sin(phi)  # S/m
        order = np.argsort(f)
        fit = fit_sigma_imag_spectrum(f[order], sig_imag[order])
        rows.append({"t_h": t_h, "d_sigma_uS_cm": fit.d_sigma * 1e4, "tau_s": fit.tau_s, "c": fit.c,
                     "peak_in_band": fit.peak_in_band, "rmse": fit.rmse, "n_terms": fit.n_terms,
                     "warnings": "; ".join(fit.warnings)})
    df = pd.DataFrame(rows).sort_values("t_h")
    df.to_csv(ST.parent / f"agent_fit_{pair}.csv", index=False)
    return df

if __name__ == "__main__":
    for pair in ["top", "mid", "bot"]:
        df = run(pair)
        print(pair, len(df), "fits; d_sigma uS/cm median %.4g; c median %.3f; warnings in %d fits" % (
            df.d_sigma_uS_cm.median(), df.c.median(), (df.warnings != "").sum()))
