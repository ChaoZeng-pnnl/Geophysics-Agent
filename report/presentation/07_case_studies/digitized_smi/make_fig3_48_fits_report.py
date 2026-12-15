#!/usr/bin/env python3
"""Report-size version of the SMI digitizing figure (report Figure 13).

pnnl_smi/build_spectra.py draws a diagnostic of its polynomial fits at 16 in wide,
which is unreadable at page width. This script runs build_spectra.main() unchanged,
into a temporary folder, captures the fits it hands to its own diagnostic plot,
checks that the spectra it wrote match the committed ones in pnnl_smi/out/, and
draws the same panels at page size with legible labels.

Run with the Modeling-tool venv (it has numpy and matplotlib):
    LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib \
      ../../../../Modeling-tool/.venv/bin/python make_fig3_48_fits_report.py
"""
from __future__ import annotations

import contextlib
import filecmp
import io
import sys
import tempfile
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
SMI = HERE.parents[2] / "pnnl_smi"
sys.path.insert(0, str(SMI))
import build_spectra  # noqa: E402

KEPT, REJECTED, FIT, SIGMA2 = "#2a78d6", "#e34948", "#1F2A37", "#1baf7a"


def capture_fits() -> dict:
    captured = {}
    with tempfile.TemporaryDirectory() as tmp:
        build_spectra.OUT = Path(tmp)
        build_spectra._diagnostic = lambda fits: captured.update(fits)
        with contextlib.redirect_stdout(io.StringIO()):
            build_spectra.main()
        for name in ("fig3_48_spectra.csv", "fig3_48_spectra_fullband.csv"):
            if not filecmp.cmp(Path(tmp) / name, SMI / "out" / name, shallow=False):
                raise RuntimeError(f"{name} differs from pnnl_smi/out/{name}: the fits changed")
    return captured


def main() -> int:
    fits = capture_fits()
    stages = list(fits)
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 7.5,
                         "axes.titlesize": 8.5, "xtick.labelsize": 6.5, "ytick.labelsize": 6.5,
                         "axes.spines.top": False, "axes.spines.right": False})
    fig, axes = plt.subplots(3, len(stages), figsize=(7.5, 5.2), sharex=True)
    for j, st in enumerate(stages):
        f = fits[st]
        g = np.logspace(np.log10(f["grid"][0]), np.log10(f["grid"][-1]), 200)
        a, b, c = axes[:, j]
        a.plot(f["pf"][f["keepp"]], f["pv"][f["keepp"]], "o", ms=2.2, color=KEPT)
        a.plot(f["pf"][~f["keepp"]], f["pv"][~f["keepp"]], "x", ms=4, mew=1.2, color=REJECTED)
        a.plot(g, np.polyval(f["cp"], np.log10(g)), color=FIT, lw=0.9)
        b.plot(f["sf"][f["keeps"]], f["sv"][f["keeps"]], "o", ms=2.2, color=KEPT)
        b.plot(f["sf"][~f["keeps"]], f["sv"][~f["keeps"]], "x", ms=4, mew=1.2, color=REJECTED)
        b.plot(g, np.polyval(f["cs"], np.log10(g)), color=FIT, lw=0.9)
        c.plot(f["grid"], f["s2"], "o-", ms=1.8, lw=0.8, color=SIGMA2)
        a.set_title(st.replace("day", "Day "))
        for ax in (a, b, c):
            ax.set_xscale("log")
            ax.set_xticks([1e-2, 1, 1e2])
            ax.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(3))
    axes[0, 0].set_ylabel("Phase (mrad)")
    axes[1, 0].set_ylabel(f"σ′ (µS/cm, ×{build_spectra.SIGMA_REAL_SCALE:g})")
    axes[2, 0].set_ylabel("σ″ = σ′ tan φ (µS/cm)")
    for ax in axes[2]:
        ax.set_xlabel("f (Hz)")
    handles = [plt.Line2D([], [], marker="o", ls="", ms=4, color=KEPT, label="digitized point kept"),
               plt.Line2D([], [], marker="x", ls="", ms=5, mew=1.2, color=REJECTED, label="point rejected"),
               plt.Line2D([], [], color=FIT, lw=1, label="polynomial fit"),
               plt.Line2D([], [], marker="o", ms=3, lw=0.8, color=SIGMA2, label="σ″ passed to the Cole-Cole fit")]
    fig.legend(handles=handles, loc="lower center", ncol=4, frameon=False, fontsize=7.5)
    fig.tight_layout(rect=(0, 0.05, 1, 1), w_pad=0.6, h_pad=0.6)
    out = HERE / "fig3_48_fits.png"
    fig.savefig(out, dpi=400)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
