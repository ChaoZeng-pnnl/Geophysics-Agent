#!/usr/bin/env python3
"""Background figure for the report (Section 2): what the SIP observables are, and why
the pore fluid confounds them.

Illustration only, not a result. Every curve is computed with the modeling service's own
functions (no physics is re-implemented here):
  (a) Cole-Cole sigma'' spectra, `_cole_cole_sigma_imag`, varying tau, the polarization
      magnitude and c one at a time;
  (b) mean chargeability of a pore population, `estimate_sip_parameters`, as the pore fluid
      gets saltier with the solid unchanged, for Sigma_s independent of salinity (b = 0)
      and Sigma_s ~ I^0.5 (b = 0.5).

Run with the Modeling-tool venv:
    LD_LIBRARY_PATH=/share/apps/python/3.11.13/lib \
      ../../../Modeling-tool/.venv/bin/python make_background_figure.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "Modeling-tool"))
from tools.openpnm_tools import _cole_cole_sigma_imag, estimate_sip_parameters  # noqa: E402

# NaCl-equivalent: sigma_w [S/m] ~ 12.6 * I [mol/L] in dilute solution. Only used to give
# each fluid an ionic strength for the illustration; the tools use PHREEQC for this.
_NACL_S_M_PER_MOL_L = 12.6
INK, MUTED, A, B, C = "#1F2A37", "#6B7280", "#1F5A99", "#C2571A", "#3C8D5A"


def panel_a(ax) -> None:
    f = np.logspace(-2, 4, 400)
    w = 2 * np.pi * f
    base = dict(d_sigma=1.0, tau=0.05, c=0.6)
    ax.plot(f, _cole_cole_sigma_imag(w, **base), color=INK, lw=2, label="reference")
    ax.plot(f, _cole_cole_sigma_imag(w, **{**base, "tau": 0.5}), color=A, lw=1.6, ls="--",
            label="τ × 10 (larger length scale)")
    ax.plot(f, _cole_cole_sigma_imag(w, **{**base, "d_sigma": 1.6}), color=B, lw=1.6, ls="-.",
            label="Δσ × 1.6 (stronger polarization)")
    ax.plot(f, _cole_cole_sigma_imag(w, **{**base, "c": 0.3}), color=C, lw=1.6, ls=":",
            label="c = 0.3 (broader distribution)")
    ax.axvspan(1e-2, 1e3, color="#E5E7EB", alpha=0.5, lw=0)
    ax.text(1.2e-2, 0.97, "typical laboratory band", fontsize=8, color=MUTED, va="top",
            transform=ax.get_xaxis_transform())
    ax.set_xscale("log")
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("σ″ (relative)")
    ax.set_ylim(0, 0.62)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    ax.set_title("(a) Cole-Cole observables in σ″", loc="left", fontsize=10)


def panel_b(ax) -> None:
    sigma_w_us = np.logspace(np.log10(100), np.log10(3000), 25)   # µS/cm
    sigma_w = sigma_w_us * 1e-4                                   # S/m
    ionic = sigma_w / _NACL_S_M_PER_MOL_L
    r, spread, sigma_s0 = 10e-6, 0.3, 2e-9
    for b, color, ls in ((0.0, A, "-"), (0.5, B, "--")):
        sigma_s = sigma_s0 * (ionic / ionic[0]) ** b
        m = [estimate_sip_parameters(mean_pore_radius_m=r, std_pore_radius_m=r * spread,
                                     fluid_conductivity_sm=sw, ionic_strength_mol_l=i,
                                     surface_conductance_s=s).chargeability_mean
             for sw, i, s in zip(sigma_w, ionic, sigma_s)]
        ax.plot(sigma_w_us, m, color=color, lw=2, ls=ls,
                label=f"Σs ∝ I$^{{{b:g}}}$" + (" (constant)" if b == 0 else ""))
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel("Pore-fluid conductivity σw (µS/cm)")
    ax.set_ylabel("Chargeability m")
    ax.legend(frameon=False, fontsize=8, title="Solid unchanged; fluid only",
              title_fontsize=8, loc="lower left")
    ax.set_title("(b) The pore fluid moves m on its own", loc="left", fontsize=10)


def main() -> int:
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": MUTED, "axes.labelcolor": INK,
                         "xtick.color": MUTED, "ytick.color": MUTED})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.5, 3.6), constrained_layout=True)
    panel_a(ax1)
    panel_b(ax2)
    out = HERE / "fig_background_observables.png"
    fig.savefig(out, dpi=220)
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
