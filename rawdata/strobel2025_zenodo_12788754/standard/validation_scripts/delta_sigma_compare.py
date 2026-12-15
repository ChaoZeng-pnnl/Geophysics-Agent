"""Compare Δσ″ from the standard ZnBr2 OM01 runs with the paper's ZnPhys.csv.

sigma = 1/(k * Z) (S/m) with k in m, as in readSIPdata.m; sigma'' = -sigma*sin(phase).
Times: file stamps are GMT; experiment time is GMT+2h (CET/CEST correction in readSIPdata.m),
relative to the ZnBr2 start 2023-05-08 09:15 (T0 in readSIPdata.m).
Δσ″ is taken relative to the mean of pre-injection sweeps, at each frequency, in µS/cm.
"""
import csv, glob, io, json, re
from pathlib import Path
from datetime import datetime, timedelta
import numpy as np, pandas as pd

ST = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/standard/ZnBr2_OM01")
PAPER = Path("/rcfs/projects/DVZ-XCT/Chao/AGENT/Chao_TEST/rawdata/strobel2025_zenodo_12788754/DataPublication/ionex_sip_src/data/ZnPhys.csv")
T0 = datetime(2023, 5, 8, 9, 15)
K_CM = {"top": 2.00, "mid": 2.14, "bot": 2.28}

def read_run(path: Path):
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    i = next(k for k, l in enumerate(lines) if l.startswith("X_Value"))
    df = pd.read_csv(io.StringIO("\n".join(lines[i:])))
    df = df.dropna(axis=1, how="all")
    return df["Frequency[Hz]"].to_numpy(float), df["Phase_Shift[rad]"].to_numpy(float), df["Impedance[Ohms]"].to_numpy(float)

def sigma_imag(pair):
    rows = []
    for meta_path in sorted(ST.glob(f"*OM01_ZnBr2-{pair}_*.csv.meta.json")):
        meta = json.loads(meta_path.read_text())
        t_gmt = datetime.fromisoformat(meta["measured_at"])
        t_h = (t_gmt + timedelta(hours=2) - T0).total_seconds() / 3600.0
        f, phi, z = read_run(Path(str(meta_path)[: -len(".meta.json")]))
        k_m = K_CM[pair] / 100.0
        sig = 1.0 / (k_m * z)                      # S/m
        sig_imag = -sig * np.sin(phi) * 1e4        # µS/cm, sign as in readSIPdata.m
        rows.append((t_h, f, sig_imag))
    rows.sort(key=lambda r: r[0])
    return rows

def main():
    paper = pd.read_csv(PAPER, sep=",")
    paper.columns = ["t_h", "d6", "d9", "d12"]
    out = {}
    for pair in ["top", "mid", "bot"]:
        rows = sigma_imag(pair)
        f = rows[0][1]
        t = np.array([r[0] for r in rows])
        S = np.array([r[2] for r in rows])          # n_t x n_f
        base = S[t < 0].mean(axis=0)
        dS = S - base
        out[pair] = (t, f, dS)
        print(f"{pair}: {len(t)} sweeps, t from {t.min():.2f} to {t.max():.2f} h, f {f.min():.3g}-{f.max():.3g} Hz")
    # Pick the frequency that best matches each paper column (by least squares on the overlapping times).
    results = []
    for pair, col in [("top", "d6"), ("mid", "d9"), ("bot", "d12")]:
        t, f, dS = out[pair]
        ref = paper[["t_h", col]].dropna()
        best = None
        for j, fj in enumerate(f):
            ys = np.interp(ref["t_h"].to_numpy(), t, dS[:, j], left=np.nan, right=np.nan)
            m = ~np.isnan(ys)
            if m.sum() < 10:
                continue
            x = ys[m]; y = ref[col].to_numpy()[m]
            r = np.corrcoef(x, y)[0, 1]
            if best is None or r > best[1]:
                best = (fj, r, m.sum())
        results.append((pair, col, best))
        print(f"{pair} vs paper {col}: best frequency {best[0]:.4g} Hz, Pearson r={best[1]:.3f}, n={best[2]}")
    pd.DataFrame([{"pair": p, "paper_col": c, "best_f_Hz": b[0], "pearson_r": b[1], "n": b[2]} for p, c, b in results]).to_csv(
        ST.parent / "validation_delta_sigma_pairs.csv", index=False)

if __name__ == "__main__":
    main()
