#!/usr/bin/env python3
"""Run the inverse loop end to end on the digitized column data.

Pipeline: sigma''(f) spectra -> tau and chargeability with standard errors ->
an observation timeline carrying measured effluent chemistry -> forward-model
parameter estimation -> what the data did and did not constrain.

Usage: python3 run_inverse.py <sip_csv> <effluent_csv>
"""
from __future__ import annotations

import collections
import csv
import sys
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Modeling-tool"))
sys.path.insert(0, str(ROOT / "Characterization-tool" / "src"))

from drt.sigma_imag import cole_cole_sigma_imag, fit_sigma_imag_spectrum  # noqa: E402
from tools.inverse import (  # noqa: E402
    build_observation_timeline,
    estimate_forward_parameters,
)

STAGE_DAYS = {"pre": 0.0, "day7": 7.0, "day12": 12.0,
              "day30": 30.0, "day40": 40.0, "day70": 70.0}


def load(sip_csv: str, effluent_csv: str):
    sip = collections.defaultdict(list)
    for row in csv.DictReader(open(sip_csv)):
        sip[(row["pair"], row["stage"])].append(row)

    effluent = collections.defaultdict(list)
    for row in csv.DictReader(open(effluent_csv)):
        effluent[row["series"]].append(row)
    return sip, effluent


def fit_stage(rows):
    """Fit one spectrum; return tau, chargeability and their standard errors."""
    freq = [float(r["frequency_Hz"]) for r in rows]
    sig = [float(r["sigma_imag_uScm"]) for r in rows]
    sigma_real = float(rows[0]["sigma_real_level_uScm"])
    fit = fit_sigma_imag_spectrum(freq, sig)

    # Chargeability as the loss ratio at the relaxation peak. The forward model's
    # m is a ratio of surface to total conduction, and sigma''_peak/sigma' is the
    # measurable with the same meaning. The peak scales linearly with d_sigma,
    # so its standard error carries across in proportion.
    peak = float(cole_cole_sigma_imag(
        np.array([fit.peak_frequency_hz]), fit.d_sigma, fit.tau_s, fit.c)[0])
    m = peak / sigma_real
    m_std = None
    if fit.d_sigma_std is not None and fit.d_sigma > 0:
        m_std = m * (fit.d_sigma_std / fit.d_sigma)
    return fit, sigma_real, m, m_std


def align_axes(sip, effluent):
    """Recover PV-per-day by matching bulk sigma' decay to effluent conductivity."""
    rows = effluent["solution_conductivity_uScm"]
    pv = np.array([float(r["pore_volumes"]) for r in rows])
    ec = np.array([float(r["value"]) for r in rows])
    order = np.argsort(pv)
    pv, ec = pv[order], ec[order]

    days, bulk = [], []
    for (_pair, stage), rows_ in sip.items():
        if stage == "pre":
            continue
        days.append(STAGE_DAYS[stage])
        bulk.append(float(rows_[0]["sigma_real_level_uScm"]))
    days, bulk = np.array(days), np.array(bulk)

    def resid(theta):
        pv_per_day, pv0, log_f = theta
        return np.log(np.interp(pv0 + pv_per_day * days, pv, ec) / np.exp(log_f)) - np.log(bulk)

    out = least_squares(resid, x0=[0.08, 1.8, np.log(9.0)],
                        bounds=([0.01, 0.0, np.log(2)], [1.0, 5.0, np.log(50)]))
    return out.x[0], out.x[1], float(np.exp(out.x[2])), float(np.sqrt(np.mean(out.fun ** 2))), pv, ec


def main() -> int:
    sip_csv, effluent_csv = sys.argv[1], sys.argv[2]
    sip, effluent = load(sip_csv, effluent_csv)

    print("=" * 78)
    print("1. SPECTRA -> tau AND chargeability, WITH WHAT THEY CAN CONSTRAIN")
    print("=" * 78)
    fits = {}
    print(f"{'pair':5s} {'stage':6s} {'tau_s':>10s} {'rel.err':>8s} {'c':>6s} "
          f"{'sigma_r':>8s} {'m_obs':>9s} {'tau usable':>11s}")
    for key in sorted(sip, key=lambda k: (k[0], STAGE_DAYS[k[1]])):
        fit, sigma_real, m, m_std = fit_stage(sip[key])
        fits[key] = (fit, sigma_real, m, m_std)
        rel = fit.relative_tau_error
        print(f"{key[0]:5s} {key[1]:6s} {fit.tau_s:10.4g} "
              f"{rel * 100 if rel else float('nan'):7.0f}% {fit.c:6.3f} "
              f"{sigma_real:8.0f} {m:9.5f} {str(fit.tau_is_identifiable):>11s}")
    usable = sum(1 for f, *_ in fits.values() if f.tau_is_identifiable)
    print(f"\n  tau identifiable in {usable} of {len(fits)} spectra")

    print()
    print("=" * 78)
    print("2. RECONCILING THE TWO TIME AXES")
    print("=" * 78)
    pv_per_day, pv0, formation_factor, rms, pv, ec = align_axes(sip, effluent)
    print(f"  SIP stages are in days; effluent samples in pore volumes, and neither")
    print(f"  file records the flow rate that relates them. Recovered by matching the")
    print(f"  bulk sigma' decay to the effluent conductivity decay:")
    print(f"      PV = {pv0:.3f} + {pv_per_day:.4f} x day")
    print(f"      implied formation factor F = {formation_factor:.2f}")
    print(f"      rms log residual = {rms:.3f}  (about +/-{(np.exp(rms) - 1) * 100:.0f}%)")
    print(f"  This is an inference from the data, not a recorded flow rate.")

    print()
    print("=" * 78)
    print("3./4. TIMELINE AND PARAMETER ESTIMATION, PER COLUMN PAIR")
    print("=" * 78)
    eff_rows = effluent["solution_conductivity_uScm"]
    eff_pv = [float(r["pore_volumes"]) for r in eff_rows]
    eff_ec = [float(r["value"]) for r in eff_rows]

    for pair in sorted({k[0] for k in sip}):
        stages = sorted([k[1] for k in sip if k[0] == pair], key=lambda s: STAGE_DAYS[s])
        timeline = build_observation_timeline(
            column=f"pair{pair}",
            stage_labels=stages,
            stage_time_days=[STAGE_DAYS[s] for s in stages],
            observed_tau_s=[fits[(pair, s)][0].tau_s for s in stages],
            observed_tau_s_std=[fits[(pair, s)][0].tau_s_std for s in stages],
            tau_identifiable=[fits[(pair, s)][0].tau_is_identifiable for s in stages],
            sigma_real_us_cm=[fits[(pair, s)][1] for s in stages],
            observed_chargeability=[fits[(pair, s)][2] for s in stages],
            observed_chargeability_std=[fits[(pair, s)][3] for s in stages],
            effluent_pore_volumes=eff_pv,
            effluent_conductivity_us_cm=eff_ec,
            pore_volumes_per_day=pv_per_day,
            pore_volumes_at_day_zero=pv0,
        )
        print(f"\n--- pair {pair} ---")
        print(f"  {timeline.n_points} stages, {timeline.n_with_fluid_chemistry} with fluid "
              f"chemistry, {timeline.n_with_identifiable_tau} with usable tau")
        for p in timeline.points:
            sw = f"{p.fluid_conductivity_s_m:.4f}" if p.fluid_conductivity_s_m else "   --  "
            print(f"    {p.label:6s} day {p.time_days:5.0f}  PV {p.pore_volumes:5.2f}  "
                  f"sigma_w {sw} S/m  m {p.observed_chargeability:.5f}  "
                  f"tau {'OK ' if p.tau_is_identifiable else 'n/a'}")
        try:
            est = estimate_forward_parameters(timeline)
        except ValueError as exc:
            print(f"  estimation refused: {exc}")
            continue
        print(f"  chi2 = {est.chi_square:.2f} over {est.n_residuals} residuals, "
              f"converged={est.converged}")
        for q in est.parameters:
            s = f" +/- {q.std:.3g}" if q.std is not None else ""
            flag = "" if q.identifiable else "   <-- NOT separately identifiable"
            print(f"    {q.name:26s} {q.value:.4g}{s} {q.units}{flag}")
        for d in est.degenerate_combinations:
            print(f"    degenerate: {d}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
