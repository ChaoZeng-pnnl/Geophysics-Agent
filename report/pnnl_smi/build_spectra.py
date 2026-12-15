#!/usr/bin/env python3
"""Fig 3.48 (a) phase and (b) sigma' -> sigma''(f) spectra on one frequency grid.

The external digitizer gives each day's phase and sigma' at different
frequencies and different counts, so they cannot be combined point by point.
Each day's phase and sigma' are fitted separately as polynomials in log10(f),
then evaluated on one log-spaced grid inside the range BOTH curves cover (no
extrapolation), and combined:

    sigma''(f) = sigma'(f) * tan(phi(f))

Fitting is robust: points more than 3.5 MAD from the current fit are rejected
and the fit repeated (at most 10 passes), and the degree is chosen by BIC among
2..MAX_DEGREE on the retained points. Every rejected point and every fit's
residual scatter is recorded in the outputs, per CLAUDE.md's rule that no
exclusion is silent.

sigma' scale: the digitized panel (b) values are 4.9-5.0x smaller than the
figure's 0-250 uS/cm axis shows (day 3 ~197 on the figure, 39.4 digitized; later
days 50-60 against 10.6-12.3) -- consistent with the y axis calibrated as 0-50.
SIGMA_REAL_SCALE corrects it and is written into every output row. It does not
affect Seigel chargeability or tau (sigma'' scales with sigma', and m and tau are
ratios / positions), only absolute sigma'' and any fluid derived from sigma'.

Run with the Modeling-tool venv (numpy, matplotlib):
  python -I build_spectra.py
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
RAW = HERE / "data" / "fig3_48ab_digitized_raw.csv"
OUT = HERE / "out"

SIGMA_REAL_SCALE = 5.0        # see module docstring; PENDING confirmation by the digitizer
MAX_DEGREE = {"phase": 8, "sigma_real": 4}
CLIP_MAD = 3.5
POINTS_PER_DECADE = 8
# The band handed to the Cole-Cole fit. Below 0.01 Hz a second, low-frequency rise
# appears (and day 3's sigma' dips from ~197 to ~80); above ~300 Hz the instrument
# rolls off. 0.01-100 Hz holds the main relaxation and matches the apatite data.
ANALYSIS_BAND_HZ = (0.01, 100.0)
LAYER = "sed_after_100SMI"


def read_blocks():
    rows = list(csv.reader(open(RAW, encoding="utf-8-sig")))
    days = [c for c in rows[1] if c]
    starts = [i for i, r in enumerate(rows) if r and r[0].strip().lower().startswith("frequency")]
    if len(starts) != 2:
        raise ValueError(f"expected two blocks (phase, sigma'), found header rows {starts}")
    ends = [starts[1] - 1, len(rows)]

    def block(i):
        out = {}
        for k, d in enumerate(days):
            pts = [(float(r[3 * k]), float(r[3 * k + 1])) for r in rows[starts[i] + 1:ends[i]]
                   if len(r) > 3 * k + 1 and r[3 * k].strip() and r[3 * k + 1].strip()]
            out[d] = np.array(sorted(pts))
        return out
    return days, block(0), block(1)


def robust_polyfit(logf, y, max_degree):
    """Return (coeffs, degree, keep_mask, rms) for the BIC-best degree after clipping."""
    best = None
    for deg in range(2, max_degree + 1):
        if len(y) < deg + 3:
            break
        keep = np.ones(len(y), bool)
        for _ in range(10):
            c = np.polyfit(logf[keep], y[keep], deg)
            r = y - np.polyval(c, logf)
            mad = np.median(np.abs(r[keep] - np.median(r[keep]))) * 1.4826
            new = np.abs(r) <= CLIP_MAD * max(mad, 1e-12)
            if np.array_equal(new, keep):
                break
            keep = new
        n = int(keep.sum())
        rss = float(np.sum((y[keep] - np.polyval(c, logf[keep])) ** 2))
        bic = n * math.log(max(rss / n, 1e-300)) + (deg + 1) * math.log(n)
        if best is None or bic < best[0]:
            best = (bic, c, deg, keep.copy(), math.sqrt(rss / n))
    if best is None:
        raise ValueError("too few points to fit")
    return best[1], best[2], best[3], best[4]


def main() -> int:
    OUT.mkdir(exist_ok=True)
    days, phase, sreal = read_blocks()
    rows, report = [], {"sigma_real_scale": SIGMA_REAL_SCALE, "layer": LAYER, "days": {}}
    fits = {}
    for d in days:
        stage = "day" + d.lower().replace("day", "").strip()
        pf, pv = phase[d][:, 0], phase[d][:, 1]
        sf, sv = sreal[d][:, 0], sreal[d][:, 1] * SIGMA_REAL_SCALE
        cp, degp, keepp, rmsp = robust_polyfit(np.log10(pf), pv, MAX_DEGREE["phase"])
        cs, degs, keeps, rmss = robust_polyfit(np.log10(sf), sv, MAX_DEGREE["sigma_real"])
        lo = max(pf[keepp].min(), sf[keeps].min())
        hi = min(pf[keepp].max(), sf[keeps].max())
        n = int(math.floor(math.log10(hi / lo) * POINTS_PER_DECADE)) + 1
        grid = 10 ** np.linspace(math.log10(lo), math.log10(lo) + (n - 1) / POINTS_PER_DECADE, n)
        phi = np.polyval(cp, np.log10(grid))                      # mrad
        s1 = np.polyval(cs, np.log10(grid))                       # uS/cm
        s2 = s1 * np.tan(phi / 1000.0)
        # sigma' level: median of the fitted sigma' over the analysis band. The
        # lowest-frequency value is not used: day 3 dips to ~80 there against a
        # ~197 plateau, a low-frequency artefact visible in the figure itself.
        band = (grid >= ANALYSIS_BAND_HZ[0]) & (grid <= ANALYSIS_BAND_HZ[1])
        level = float(np.median(s1[band]))
        for f, p, a, b in zip(grid, phi, s1, s2):
            rows.append({"pair": LAYER, "stage": stage, "frequency_Hz": float(f),
                         "sigma_imag_uScm": float(b), "sigma_real_level_uScm": level,
                         "phase_mrad": float(p), "sigma_real_uScm": float(a),
                         "method": "polyfit_interpolated", "sigma_real_scale": SIGMA_REAL_SCALE})
        fits[stage] = dict(pf=pf, pv=pv, keepp=keepp, cp=cp, sf=sf, sv=sv, keeps=keeps, cs=cs, grid=grid, s2=s2)
        report["days"][stage] = {
            "phase": {"n": len(pv), "rejected_frequencies_hz": [float(x) for x in pf[~keepp]],
                      "degree": degp, "rms_mrad": round(rmsp, 4)},
            "sigma_real": {"n": len(sv), "rejected_frequencies_hz": [float(x) for x in sf[~keeps]],
                           "degree": degs, "rms_uScm": round(rmss, 4)},
            "grid_hz": [float(lo), float(grid[-1])], "n_grid": int(n), "sigma_real_level_uScm": level,
        }
        print(f"{stage:6s} phase deg {degp} rms {rmsp:.3f} mrad, rejected {int((~keepp).sum())}/{len(pv)} | "
              f"sigma' deg {degs} rms {rmss:.2f}, rejected {int((~keeps).sum())}/{len(sv)} | "
              f"grid {lo:.3g}-{grid[-1]:.3g} Hz ({n}) | sigma'_0 {level:.1f}")

    for name, sel in (("fig3_48_spectra_fullband.csv", rows),
                      ("fig3_48_spectra.csv", [r for r in rows
                                               if ANALYSIS_BAND_HZ[0] <= r["frequency_Hz"] <= ANALYSIS_BAND_HZ[1]])):
        with open(OUT / name, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(sel[0].keys()))
            w.writeheader()
            w.writerows(sel)
    (OUT / "fig3_48_fit_report.json").write_text(json.dumps(report, indent=1))
    _diagnostic(fits)
    print(f"wrote {len(rows)} rows (full band) and the {ANALYSIS_BAND_HZ[0]:g}-{ANALYSIS_BAND_HZ[1]:g} Hz "
          f"analysis file -> {OUT}")
    return 0


def _diagnostic(fits):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    stages = list(fits)
    fig, axes = plt.subplots(3, len(stages), figsize=(2.3 * len(stages), 6.4), sharex=True)
    for j, st in enumerate(stages):
        f = fits[st]
        g = np.logspace(np.log10(f["grid"][0]), np.log10(f["grid"][-1]), 200)
        a, b, c = axes[0, j], axes[1, j], axes[2, j]
        a.plot(f["pf"][f["keepp"]], f["pv"][f["keepp"]], "o", ms=2.5, color="#2a78d6")
        a.plot(f["pf"][~f["keepp"]], f["pv"][~f["keepp"]], "x", ms=4, color="#e34948")
        a.plot(g, np.polyval(f["cp"], np.log10(g)), color="#0b0b0b", lw=1)
        b.plot(f["sf"][f["keeps"]], f["sv"][f["keeps"]], "o", ms=2.5, color="#2a78d6")
        b.plot(f["sf"][~f["keeps"]], f["sv"][~f["keeps"]], "x", ms=4, color="#e34948")
        b.plot(g, np.polyval(f["cs"], np.log10(g)), color="#0b0b0b", lw=1)
        c.plot(f["grid"], f["s2"], "o-", ms=2.5, lw=0.8, color="#1baf7a")
        a.set_title(st, fontsize=8)
        for ax in (a, b, c):
            ax.set_xscale("log")
            ax.tick_params(labelsize=6)
    axes[0, 0].set_ylabel("phase (mrad)", fontsize=7)
    axes[1, 0].set_ylabel("σ′ (µS/cm, ×%g)" % SIGMA_REAL_SCALE, fontsize=7)
    axes[2, 0].set_ylabel("σ″ = σ′ tan φ", fontsize=7)
    fig.suptitle("Fig 3.48 polynomial fits: points kept (blue), rejected (red ×)", fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT / "fig3_48_fits.png", dpi=170)


if __name__ == "__main__":
    raise SystemExit(main())
