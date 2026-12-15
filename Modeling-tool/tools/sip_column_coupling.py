"""Couple the column state (pore fluid and exchange sites) to sigma'' with the pore-scale model.

The pore-scale electrical model (estimate_sip_parameters, Revil & Florsch 2010) predicts
chargeability from fluid conductivity and a surface conductance Sigma_s. On its own, Sigma_s
follows salinity only, so a change of the solid -- e.g. Zn replacing Ca/Mg on exchange sites --
cannot appear. This module adds that link:

    Sigma_s(t) = Sigma_s,ref * (I / I_ref)^b * (1 + sum_j kappa_j * d_theta_j(t))

where d_theta_j is the change in the fraction of exchange sites occupied by cation j (from the
cation-exchange transport tool at the electrode position) and kappa_j the relative change in
surface conductance per unit site fraction. kappa = 0 is the fluid-only prediction.

Three steps, each a tool:
  calibrate_sip_reference         -- pore radius from the measured tau, Sigma_s,ref from the
                                     measured chargeability, formation factor, at one reference state;
  predict_sip_from_column_state   -- sigma''(f) and its change from the reference over time;
  fit_sorbed_surface_sensitivity  -- kappa_j by least squares on an observed Delta-sigma'' series.

sigma'' uses the Cole-Cole conductivity form with tau and c held at the reference values (pore
geometry unchanged) and sigma_0 = sigma_w / F (surface term in sigma_0 neglected).
No LLM calls; inputs and outputs are Pydantic models (src/schema.py).
"""
from __future__ import annotations

import math
from typing import Annotated, Dict, List, Optional, Sequence

import numpy as np
from scipy.optimize import brentq, least_squares

from src.schema import (
    SipColumnPrediction,
    SipSpectralCalibration,
    SipSpectrumPrediction,
    TauSalinityFit,
    SipReferenceCalibration,
    SorbedSurfaceSensitivityFit,
)
from tools.openpnm_tools import _D_EFF_M2_S, _lognormal_params, estimate_sip_parameters


def _radius_grid(mean_r: float, std_frac: float):
    """The pore-radius sample and weights estimate_sip_parameters uses (kept identical)."""
    mu_ln, sigma_ln = _lognormal_params(mean_r, std_frac * mean_r)
    r = np.exp(np.linspace(mu_ln - 3 * sigma_ln, mu_ln + 3 * sigma_ln, 200))
    w = np.exp(-0.5 * ((np.log(r) - mu_ln) / sigma_ln) ** 2)
    return r, w / w.sum()


def _chargeability(sigma_s: np.ndarray, sigma_w_sm: np.ndarray, mean_r: float, std_frac: float) -> np.ndarray:
    """Weighted mean of Sigma_s / (sigma_w r / 3 + Sigma_s): estimate_sip_parameters' chargeability_mean."""
    r, w = _radius_grid(mean_r, std_frac)
    ss = np.asarray(sigma_s, float)[:, None]
    sw = np.asarray(sigma_w_sm, float)[:, None]
    return np.sum(w[None, :] * ss / (sw * r[None, :] / 3.0 + ss), axis=1)


def _cole_cole_imag(sigma0, m, tau, c, f_hz):
    s = (1j * 2.0 * math.pi * f_hz * tau) ** c
    d = np.asarray(m) * np.asarray(sigma0) / (1.0 - np.asarray(m))
    return np.imag(np.asarray(sigma0) + d * s / (1.0 + s))


def calibrate_sip_reference(
    reference_tau_s: Annotated[float, "Measured Cole-Cole tau at the reference state (s)."],
    reference_c: Annotated[float, "Measured Cole-Cole c at the reference state."],
    reference_chargeability: Annotated[float, "Measured Seigel chargeability at the reference state."],
    reference_fluid_conductivity_s_m: Annotated[float, "Pore-water conductivity at the reference (S/m)."],
    reference_ionic_strength_mol_l: Annotated[float, "Ionic strength at the reference (mol/L)."],
    reference_sigma0_us_cm: Annotated[float, "Measured bulk sigma_0 at the reference (uS/cm)."],
    pore_radius_std_fraction: float = 0.3,
    surface_diffusivity_m2_s: Annotated[float, "D_eff in tau = r^2/(2 D_eff)."] = _D_EFF_M2_S,
    porosity: float = 0.35,
) -> SipReferenceCalibration:
    """Pin the pore-scale model to one measured state: radius from tau, Sigma_s from m.

    Raises ValueError when no radius in 0.1 um - 10 mm reproduces tau, or no Sigma_s reproduces m.
    """
    for name, v in (("reference_tau_s", reference_tau_s), ("reference_chargeability", reference_chargeability),
                    ("reference_fluid_conductivity_s_m", reference_fluid_conductivity_s_m),
                    ("reference_ionic_strength_mol_l", reference_ionic_strength_mol_l),
                    ("reference_sigma0_us_cm", reference_sigma0_us_cm)):
        if not v > 0:
            raise ValueError(f"{name} must be positive, got {v}.")
    if not 0 < reference_c <= 1:
        raise ValueError(f"reference_c must be in (0, 1], got {reference_c}.")
    if not reference_chargeability < 1:
        raise ValueError("reference_chargeability must be below 1.")

    # tau_peak depends weakly on Sigma_s (the spectrum is weighted by each pore's m), and m on r,
    # so the two are solved alternately until both reproduce the reference.
    def tau_gap(r, ss):
        return estimate_sip_parameters(
            mean_pore_radius_m=r, std_pore_radius_m=pore_radius_std_fraction * r,
            fluid_conductivity_sm=reference_fluid_conductivity_s_m,
            ionic_strength_mol_l=reference_ionic_strength_mol_l, surface_conductance_s=ss,
            porosity=porosity, surface_diffusivity_m2_s=surface_diffusivity_m2_s,
        ).tau_peak_s - reference_tau_s

    def m_gap(ss, r):
        return _chargeability(np.array([ss]), np.array([reference_fluid_conductivity_s_m]), r,
                              pore_radius_std_fraction)[0] - reference_chargeability

    lo, hi = 1e-7, 1e-2
    s_lo, s_hi = 1e-16, 1e-3
    ss_ref, r = 1e-9, None
    for _ in range(8):                       # hard maximum; converges in 2-3 passes
        if tau_gap(lo, ss_ref) * tau_gap(hi, ss_ref) > 0:
            raise ValueError(f"No pore radius between {lo} and {hi} m gives tau = {reference_tau_s} s "
                             f"with D_eff = {surface_diffusivity_m2_s} m2/s.")
        r_new = brentq(lambda x: tau_gap(x, ss_ref), lo, hi, xtol=1e-12, rtol=1e-8)
        if m_gap(s_lo, r_new) * m_gap(s_hi, r_new) > 0:
            raise ValueError(f"No surface conductance reproduces m = {reference_chargeability}.")
        ss_ref = brentq(lambda x: m_gap(x, r_new), s_lo, s_hi, xtol=1e-18, rtol=1e-10)
        if r is not None and abs(r_new - r) <= 1e-6 * r:
            r = r_new
            break
        r = r_new
    else:
        raise ValueError("Radius and surface conductance did not converge in 8 passes.")
    return SipReferenceCalibration(
        mean_pore_radius_m=r, pore_radius_std_fraction=pore_radius_std_fraction,
        surface_diffusivity_m2_s=surface_diffusivity_m2_s, surface_conductance_ref_s=ss_ref,
        reference_fluid_conductivity_s_m=reference_fluid_conductivity_s_m,
        reference_ionic_strength_mol_l=reference_ionic_strength_mol_l,
        reference_tau_s=reference_tau_s, reference_c=reference_c,
        reference_chargeability=reference_chargeability,
        formation_factor=reference_fluid_conductivity_s_m * 1e4 / reference_sigma0_us_cm,
        porosity=porosity)


def _check_series(times_s, fluid, ionic, site_change):
    n = len(times_s)
    if n == 0:
        raise ValueError("times_s must not be empty.")
    for name, seq in (("fluid_conductivity_s_m", fluid), ("ionic_strength_mol_l", ionic)):
        if len(seq) != n:
            raise ValueError(f"{name} has {len(seq)} entries for {n} times.")
        if not np.all(np.asarray(seq, float) > 0):
            raise ValueError(f"{name} must be positive everywhere.")
    for sp, seq in site_change.items():
        if len(seq) != n:
            raise ValueError(f"site_fraction_change[{sp!r}] has {len(seq)} entries for {n} times.")


def _surface_factor(site_change: Dict[str, Sequence[float]], kappa: Dict[str, float], n: int) -> np.ndarray:
    f = np.ones(n)
    for sp, k in kappa.items():
        if sp not in site_change:
            raise ValueError(f"Sensitivity given for {sp!r}, which has no site_fraction_change series.")
        f = f + k * np.asarray(site_change[sp], float)
    return f


def _relax(values: np.ndarray, times_s: np.ndarray, relaxation_time_s: float) -> np.ndarray:
    """First-order lag along the last axis: dy/dt = (x - y) / t_s, y(t_0) = x(t_0).

    Exact for x linear between samples, so the result does not depend on the sampling interval.
    relaxation_time_s = 0 returns x unchanged.
    """
    x = np.asarray(values, float)
    if relaxation_time_s < 0:
        raise ValueError(f"surface_relaxation_time_s must be >= 0, got {relaxation_time_s}.")
    if relaxation_time_s == 0 or x.shape[-1] < 2:
        return x.copy()
    t = np.asarray(times_s, float)
    if np.any(np.diff(t) <= 0):
        raise ValueError("times_s must be strictly increasing for a surface relaxation time.")
    T = float(relaxation_time_s)
    y = np.empty_like(x)
    y[..., 0] = x[..., 0]
    for i in range(1, x.shape[-1]):
        dt = t[i] - t[i - 1]
        a = math.exp(-dt / T)
        slope = (x[..., i] - x[..., i - 1]) / dt
        y[..., i] = x[..., i] - slope * T + (y[..., i - 1] - x[..., i - 1] + slope * T) * a
    return y


def predict_sip_from_column_state(
    calibration: Annotated[SipReferenceCalibration, "From calibrate_sip_reference."],
    times_s: Annotated[List[float], "Times of the prediction (s)."],
    fluid_conductivity_s_m: Annotated[List[float], "Pore-water conductivity at the electrode (S/m)."],
    ionic_strength_mol_l: Annotated[List[float], "Ionic strength at the electrode (mol/L)."],
    site_fraction_change: Annotated[
        Dict[str, List[float]],
        "Per cation, change in the fraction of exchange sites it occupies since the reference "
        "(e.g. (s_j - s_j,ref) * z_j / s_max from simulate_cation_exchange at the electrode).",
    ],
    sorbed_sensitivity: Annotated[Dict[str, float], "kappa_j; empty or zeros for fluid only."],
    salinity_exponent: Annotated[float, "b in Sigma_s ~ I^b (fit_surface_salinity_exponent)."],
    frequency_hz: float = 1.0,
    tau_salinity_exponent: Annotated[float, "q in tau = tau_ref (sigma_w / sigma_w,ref)^-q; 0 holds tau fixed "
                                            "(fit_tau_salinity_exponent)."] = 0.0,
    surface_relaxation_time_s: Annotated[float, "t_s: Sigma_s relaxes toward its equilibrium value with this time "
                                                "constant (s); 0 is instantaneous. Needs increasing times; the first "
                                                "time is taken to be at equilibrium."] = 0.0,
) -> SipColumnPrediction:
    """sigma''(f) over time from the fluid and exchange-site state at an electrode."""
    _check_series(times_s, fluid_conductivity_s_m, ionic_strength_mol_l, site_fraction_change)
    n = len(times_s)
    cal = calibration
    fluid = np.asarray(fluid_conductivity_s_m, float)
    ionic = np.asarray(ionic_strength_mol_l, float)
    factor = _surface_factor(site_fraction_change, sorbed_sensitivity, n)
    if np.any(factor <= 0):
        raise ValueError("sorbed_sensitivity drives the surface conductance to zero or below; "
                         "kappa * site fraction change must stay above -1.")
    ss = cal.surface_conductance_ref_s * (ionic / cal.reference_ionic_strength_mol_l) ** salinity_exponent * factor
    ss = _relax(ss, np.asarray(times_s, float), surface_relaxation_time_s)
    m = _chargeability(ss, fluid, cal.mean_pore_radius_m, cal.pore_radius_std_fraction)
    sigma0 = fluid * 1e4 / cal.formation_factor
    tau = cal.reference_tau_s * (fluid / cal.reference_fluid_conductivity_s_m) ** (-tau_salinity_exponent)
    s2 = _cole_cole_imag(sigma0, m, tau, cal.reference_c, frequency_hz)
    s2_ref = float(_cole_cole_imag(cal.reference_fluid_conductivity_s_m * 1e4 / cal.formation_factor,
                                   cal.reference_chargeability, cal.reference_tau_s, cal.reference_c, frequency_hz))
    return SipColumnPrediction(
        frequency_hz=frequency_hz, times_s=[float(t) for t in times_s],
        surface_conductance_s=[float(v) for v in ss], chargeability=[float(v) for v in m],
        sigma0_us_cm=[float(v) for v in sigma0], sigma_imag_us_cm=[float(v) for v in s2],
        delta_sigma_imag_us_cm=[float(v - s2_ref) for v in s2],
        sorbed_sensitivity={k: float(v) for k, v in sorbed_sensitivity.items()},
        salinity_exponent=salinity_exponent, tau_salinity_exponent=tau_salinity_exponent,
        surface_relaxation_time_s=surface_relaxation_time_s)


def fit_sorbed_surface_sensitivity(
    calibrations: Annotated[List[SipReferenceCalibration], "One per series (e.g. per electrode pair)."],
    times_s: Annotated[List[List[float]], "Per series."],
    fluid_conductivity_s_m: Annotated[List[List[float]], "Per series."],
    ionic_strength_mol_l: Annotated[List[List[float]], "Per series."],
    site_fraction_change: Annotated[List[Dict[str, List[float]]], "Per series; same cations in each."],
    observed_delta_sigma_imag_us_cm: Annotated[List[List[float]], "Per series; NaN entries are skipped."],
    salinity_exponent: Annotated[List[float], "b per series."],
    species: Annotated[List[str], "Cations whose kappa is fitted; shared by all series."],
    frequency_hz: float = 1.0,
    kappa_bounds: Annotated[List[float], "[low, high] for every kappa."] = (-50.0, 50.0),
) -> SorbedSurfaceSensitivityFit:
    """Fit kappa_j, shared across series, to observed Delta-sigma''; report the fluid-only misfit too."""
    k = len(calibrations)
    for name, seq in (("times_s", times_s), ("fluid_conductivity_s_m", fluid_conductivity_s_m),
                      ("ionic_strength_mol_l", ionic_strength_mol_l), ("site_fraction_change", site_fraction_change),
                      ("observed_delta_sigma_imag_us_cm", observed_delta_sigma_imag_us_cm),
                      ("salinity_exponent", salinity_exponent)):
        if len(seq) != k:
            raise ValueError(f"{name} has {len(seq)} series for {k} calibrations.")
    if not species:
        raise ValueError("species must name at least one cation to fit.")
    for i in range(k):
        if len(observed_delta_sigma_imag_us_cm[i]) != len(times_s[i]):
            raise ValueError(f"Series {i}: observed and times differ in length.")
        missing = [s for s in species if s not in site_fraction_change[i]]
        if missing:
            raise ValueError(f"Series {i} has no site_fraction_change for {missing}.")
    obs = [np.asarray(o, float) for o in observed_delta_sigma_imag_us_cm]
    masks = [np.isfinite(o) for o in obs]
    n_pts = int(sum(m.sum() for m in masks))
    if n_pts <= len(species):
        raise ValueError("Too few finite observations to fit.")

    def predict_all(kap):
        out = []
        for i in range(k):
            p = predict_sip_from_column_state(
                calibrations[i], times_s[i], fluid_conductivity_s_m[i], ionic_strength_mol_l[i],
                site_fraction_change[i], dict(zip(species, kap)), salinity_exponent[i], frequency_hz)
            out.append(np.asarray(p.delta_sigma_imag_us_cm))
        return out

    def resid(kap):
        try:
            pr = predict_all(kap)
        except ValueError:
            return np.full(n_pts, 1e3)
        return np.concatenate([(pr[i] - obs[i])[masks[i]] for i in range(k)])

    lo, hi = float(kappa_bounds[0]), float(kappa_bounds[1])
    sol = least_squares(resid, np.zeros(len(species)), bounds=([lo] * len(species), [hi] * len(species)),
                        method="trf", max_nfev=200)
    r = sol.fun
    dof = max(n_pts - len(species), 1)
    s2 = float(np.sum(r ** 2) / dof)
    try:
        cov = s2 * np.linalg.inv(sol.jac.T @ sol.jac)
        std = {sp: float(math.sqrt(cov[j, j])) for j, sp in enumerate(species)}
    except np.linalg.LinAlgError:
        std = {sp: None for sp in species}
    at_bound = [sp for sp, v in zip(species, sol.x) if min(v - lo, hi - v) < 1e-6 * max(1.0, abs(v))]
    rmse = float(np.sqrt(np.mean(r ** 2)))
    rmse0 = float(np.sqrt(np.mean(resid(np.zeros(len(species))) ** 2)))
    kap = {sp: float(v) for sp, v in zip(species, sol.x)}
    text = ("Surface conductance follows "
            + ", ".join(f"kappa_{sp} = {kap[sp]:+.3g}" for sp in species)
            + f" per unit site fraction. RMSE {rmse:.3g} uS/cm against {rmse0:.3g} for the fluid alone"
            + (f"; {', '.join(at_bound)} ran to the bound" if at_bound else "") + ".")
    return SorbedSurfaceSensitivityFit(
        sensitivity=kap, sensitivity_std=std, at_bound=at_bound, rmse_us_cm=rmse,
        rmse_fluid_only_us_cm=rmse0, n_points=n_pts, interpretation=text,
        limitations=[
            "kappa is an empirical link between exchange-site occupancy and surface conductance; "
            "it does not identify the mechanism (Stern-layer mobility, specific adsorption, a "
            "surface precipitate).",
            "Standard errors assume independent residuals; consecutive SIP sweeps are correlated, "
            "so they are too small.",
            "tau and c are held at the reference; a change in pore geometry is not represented.",
        ])


def _complex_conductivity(sigma0, m, tau, c, f_hz):
    s = (1j * 2.0 * math.pi * f_hz * tau) ** c
    d = np.asarray(m) * np.asarray(sigma0) / (1.0 - np.asarray(m))
    return np.asarray(sigma0) + d * s / (1.0 + s)


def electrode_segment_positions(
    center_m: Annotated[float, "Midpoint of the potential-electrode pair (m)."],
    geometric_factor_cm: Annotated[float, "k with rho = k R, for current along the column axis (cm)."],
    column_radius_m: Annotated[float, "Inner radius of the column (m)."],
    n_points: int = 11,
) -> List[float]:
    """Positions spanning the segment a four-electrode pair measures along a column.

    For uniform axial current through cross-section A, k = A / L, so the electrically effective
    segment length is L = A / k. Returns n_points evenly spaced positions over center +/- L/2.
    """
    if geometric_factor_cm <= 0 or column_radius_m <= 0:
        raise ValueError("geometric_factor_cm and column_radius_m must be positive.")
    if n_points < 2:
        raise ValueError("n_points must be at least 2.")
    length_m = math.pi * (column_radius_m * 100.0) ** 2 / geometric_factor_cm / 100.0
    return [float(x) for x in np.linspace(center_m - length_m / 2, center_m + length_m / 2, n_points)]


def predict_sip_over_electrode_segment(
    calibration: Annotated[SipReferenceCalibration, "From calibrate_sip_reference."],
    times_s: Annotated[List[float], "Times of the prediction (s)."],
    positions_m: Annotated[List[float], "Evenly spaced positions over the measured segment (m)."],
    fluid_conductivity_s_m: Annotated[List[List[float]], "[position][time] pore-water conductivity (S/m)."],
    ionic_strength_mol_l: Annotated[List[List[float]], "[position][time] ionic strength (mol/L)."],
    site_fraction_change: Annotated[Dict[str, List[List[float]]], "Per cation, [position][time] change in site share."],
    sorbed_sensitivity: Annotated[Dict[str, float], "kappa_j; empty or zeros for fluid only."],
    salinity_exponent: Annotated[float, "b in Sigma_s ~ I^b."],
    frequency_hz: float = 1.0,
    tau_salinity_exponent: Annotated[float, "q in tau = tau_ref (sigma_w / sigma_w,ref)^-q; 0 holds tau fixed."] = 0.0,
    surface_relaxation_time_s: Annotated[float, "t_s: Sigma_s relaxes toward equilibrium with this time constant "
                                                "at each position (s); 0 is instantaneous."] = 0.0,
) -> SipColumnPrediction:
    """sigma'' a four-electrode pair measures while the column state varies along its segment.

    Current runs along the column, so the segment's layers act in series: the measured complex
    conductivity is the harmonic mean of the local complex conductivities (trapezoid weights). While a
    front lies inside the segment, this weights sigma'' toward the low-conductivity side, and the
    weights sum to more than one, so the measured sigma'' can exceed the arithmetic mean of the layers.
    With all positions in the same state it equals predict_sip_from_column_state.
    """
    x = np.asarray(positions_m, float)
    n_x, n_t = len(x), len(times_s)
    if n_x < 2:
        raise ValueError("positions_m needs at least two positions.")
    if np.any(np.diff(x) <= 0):
        raise ValueError("positions_m must be strictly increasing.")
    for name, arr in (("fluid_conductivity_s_m", fluid_conductivity_s_m), ("ionic_strength_mol_l", ionic_strength_mol_l),
                      *((f"site_fraction_change[{k!r}]", v) for k, v in site_fraction_change.items())):
        if np.shape(arr) != (n_x, n_t):
            raise ValueError(f"{name} has shape {np.shape(arr)}; expected ({n_x}, {n_t}) = (positions, times).")
    cal = calibration
    fluid = np.asarray(fluid_conductivity_s_m, float)
    ionic = np.asarray(ionic_strength_mol_l, float)
    if np.any(fluid <= 0) or np.any(ionic <= 0):
        raise ValueError("fluid_conductivity_s_m and ionic_strength_mol_l must be positive everywhere.")
    factor = np.ones((n_x, n_t))
    for sp, k in sorbed_sensitivity.items():
        if sp not in site_fraction_change:
            raise ValueError(f"Sensitivity given for {sp!r}, which has no site_fraction_change series.")
        factor = factor + k * np.asarray(site_fraction_change[sp], float)
    if np.any(factor <= 0):
        raise ValueError("sorbed_sensitivity drives the surface conductance to zero or below; "
                         "kappa * site fraction change must stay above -1.")
    ss = cal.surface_conductance_ref_s * (ionic / cal.reference_ionic_strength_mol_l) ** salinity_exponent * factor
    ss = _relax(ss, np.asarray(times_s, float), surface_relaxation_time_s)
    m = _chargeability(ss.ravel(), fluid.ravel(), cal.mean_pore_radius_m, cal.pore_radius_std_fraction).reshape(n_x, n_t)
    sigma0 = fluid * 1e4 / cal.formation_factor
    tau = cal.reference_tau_s * (fluid / cal.reference_fluid_conductivity_s_m) ** (-tau_salinity_exponent)
    sig = _complex_conductivity(sigma0, m, tau, cal.reference_c, frequency_hz)
    w = np.zeros(n_x)
    dx = np.diff(x)
    w[:-1] += dx / 2
    w[1:] += dx / 2
    w = w / w.sum()
    eff = 1.0 / np.sum(w[:, None] / sig, axis=0)
    ref = complex(_complex_conductivity(cal.reference_fluid_conductivity_s_m * 1e4 / cal.formation_factor,
                                        cal.reference_chargeability, cal.reference_tau_s, cal.reference_c, frequency_hz))
    return SipColumnPrediction(
        frequency_hz=frequency_hz, times_s=[float(t) for t in times_s],
        surface_conductance_s=[float(v) for v in (w[:, None] * ss).sum(axis=0)],
        chargeability=[float(v) for v in (w[:, None] * m).sum(axis=0)],
        sigma0_us_cm=[float(v) for v in (w[:, None] * sigma0).sum(axis=0)],
        sigma_imag_us_cm=[float(v) for v in eff.imag],
        delta_sigma_imag_us_cm=[float(v - ref.imag) for v in eff.imag],
        sorbed_sensitivity={k: float(v) for k, v in sorbed_sensitivity.items()},
        salinity_exponent=salinity_exponent, tau_salinity_exponent=tau_salinity_exponent,
        surface_relaxation_time_s=surface_relaxation_time_s, segment_positions_m=[float(v) for v in x])


def fit_tau_salinity_exponent(
    tau_s: Annotated[List[float], "Measured Cole-Cole tau per sweep (s); only sweeps with the peak in band."],
    fluid_conductivity_s_m: Annotated[List[float], "Pore-water conductivity at the electrode, same sweeps (S/m)."],
    reference_tau_s: Annotated[float, "tau at the reference fluid (s)."],
    reference_fluid_conductivity_s_m: Annotated[float, "Reference pore-water conductivity (S/m)."],
) -> TauSalinityFit:
    """Fit q in tau = tau_ref (sigma_w / sigma_w,ref)^-q by least squares in log space (through the reference).

    Uses the measured tau series, so it is independent of the sigma'' values a coupled model is later
    tested on. Raises ValueError with fewer than three sweeps or no spread in fluid conductivity.
    """
    t = np.asarray(tau_s, float)
    f = np.asarray(fluid_conductivity_s_m, float)
    if t.shape != f.shape:
        raise ValueError("tau_s and fluid_conductivity_s_m differ in length.")
    ok = np.isfinite(t) & np.isfinite(f) & (t > 0) & (f > 0)
    if ok.sum() < 3:
        raise ValueError("Need at least three finite, positive sweeps.")
    if reference_tau_s <= 0 or reference_fluid_conductivity_s_m <= 0:
        raise ValueError("Reference values must be positive.")
    xl = np.log(f[ok] / reference_fluid_conductivity_s_m)
    yl = np.log(t[ok] / reference_tau_s)
    if np.ptp(xl) < 0.05:
        raise ValueError("Fluid conductivity barely varies; q is not identifiable.")
    q = float(-np.sum(xl * yl) / np.sum(xl * xl))
    r = yl + q * xl
    n = int(ok.sum())
    s2 = float(np.sum(r ** 2) / max(n - 1, 1))
    q_std = float(math.sqrt(s2 / np.sum(xl * xl)))
    rho1 = float(np.corrcoef(r[:-1], r[1:])[0, 1]) if n > 3 else 0.0
    infl = math.sqrt((1 + max(rho1, 0.0)) / (1 - max(rho1, 0.0))) if rho1 < 0.99 else float("inf")
    return TauSalinityFit(exponent_q=q, exponent_q_std=q_std * infl, n_sweeps=n,
                          rms_log_residual=float(math.sqrt(np.mean(r ** 2))), lag1_autocorrelation=rho1,
                          limitations=["Assumes tau responds to the pore fluid only; a change of the surface "
                                       "(e.g. a new counterion) that moves tau is absorbed into q.",
                                       "The error is widened for lag-1 autocorrelation only."])


# ---------------------------------------------------------------------------------------------
# Spectral form: a sum of Debye relaxations over a lognormal radius (relaxation-time) distribution.
# The single-Cole-Cole form above reproduces sigma'' at one frequency; this one the whole spectrum.
# ---------------------------------------------------------------------------------------------
_N_RADII = 200
_DISTRIBUTIONS = ("lognormal", "cole_cole")


def _log_radius_grid(median_r: float, ln_width: float, shape: str = "lognormal"):
    """lognormal: ln_width is the standard deviation of ln r. cole_cole: ln_width is the Cole-Cole exponent c in
    (0, 1); with s = ln(tau/tau0) = 2 ln(r/r0) the weights follow sin(c pi) / (cosh(c s) + cos(c pi)), whose
    exp(-c|s|) tails are heavier than a lognormal's. The grid spans the tails to below 1e-6 of the peak."""
    if shape == "lognormal":
        lr = np.linspace(math.log(median_r) - 3 * ln_width, math.log(median_r) + 3 * ln_width, _N_RADII)
        w = np.exp(-0.5 * ((lr - math.log(median_r)) / ln_width) ** 2)
    elif shape == "cole_cole":
        if not 0.0 < ln_width < 1.0:
            raise ValueError(f"The Cole-Cole exponent must be in (0, 1), got {ln_width}.")
        half = min(30.0, 7.5 / ln_width)                 # exp(-c * 2 * half) <= 3e-7
        lr = np.linspace(math.log(median_r) - half, math.log(median_r) + half, 2 * _N_RADII)
        sv = 2.0 * (lr - math.log(median_r))
        w = math.sin(ln_width * math.pi) / (np.cosh(ln_width * sv) + math.cos(ln_width * math.pi))
    else:
        raise ValueError(f"distribution must be one of {_DISTRIBUTIONS}, got {shape!r}.")
    return np.exp(lr), w / w.sum()


def _radius_mixture(median_r, ln_width, second=None, shape="lognormal"):
    """Radii and weights of one population, or of two lognormal ones mixed as (1 - f2) and f2."""
    r, w = _log_radius_grid(median_r, ln_width, shape)
    if second is None:
        return r, w
    f2, r2, w2 = second
    rb, wb = _log_radius_grid(r2, w2)
    return np.concatenate([r, rb]), np.concatenate([(1.0 - f2) * w, f2 * wb])


def _debye_spectrum(sigma0, sigma_w, sigma_s, tau_factor, median_r, ln_width, d_eff, freqs, second=None,
                    shift_population=None, shape="lognormal"):
    """sigma''(t, f) = Im[ sigma0 + sigma0 sum_i w_i m_i/(1-m_i) x/(1+x) ], x = i w tau_factor r_i^2/(2 D).
    second = (fraction, median radius, ln-width) of an optional second pore population."""
    r, w = _radius_mixture(median_r, ln_width, second, shape)
    s0 = np.asarray(sigma0, float)[:, None]
    # m/(1-m) with m = Ss/(sw r/3 + Ss) is exactly 3 Ss/(sw r); this form stays finite where m -> 1 (tiny r)
    amp = w[None, :] * 3.0 * np.asarray(sigma_s, float)[:, None] / (np.asarray(sigma_w, float)[:, None] * r[None, :])
    tf = np.asarray(tau_factor, float)[:, None] * np.ones(len(r))[None, :]
    if shift_population is not None:                     # only this population's relaxation times move
        member = np.arange(len(r)) < _N_RADII if shift_population == 1 else np.arange(len(r)) >= _N_RADII
        tf = np.where(member[None, :], tf, 1.0)
    tau = tf * (r ** 2 / (2.0 * d_eff))[None, :]                                                # (t, n)
    x = 1j * 2.0 * math.pi * np.asarray(freqs, float)[None, :, None] * tau[:, None, :]          # (t, f, n)
    return np.imag(s0 * (1.0 + np.sum(amp[:, None, :] * x / (1.0 + x), axis=2)))                # (t, f)


def calibrate_sip_reference_spectrum(
    frequency_hz: Annotated[List[float], "Measured frequencies of the reference spectrum (Hz)."],
    sigma_imag_us_cm: Annotated[List[float], "Measured sigma'' at the reference state (uS/cm), e.g. the pre-injection mean."],
    reference_sigma0_us_cm: Annotated[float, "Measured bulk sigma_0 at the reference (uS/cm)."],
    reference_fluid_conductivity_s_m: Annotated[float, "Pore-water conductivity at the reference (S/m)."],
    reference_ionic_strength_mol_l: Annotated[float, "Ionic strength at the reference (mol/L)."],
    max_frequency_hz: Annotated[float, "Frequencies above this are excluded (instrument / cable coupling) and "
                                       "listed in frequencies_excluded_hz."] = 50.0,
    surface_diffusivity_m2_s: Annotated[float, "D_eff in tau = r^2/(2 D_eff)."] = _D_EFF_M2_S,
    fixed_median_radius_m: Annotated[Optional[float], "Hold the median radius (e.g. from other electrode pairs)."] = None,
    fixed_ln_width: Annotated[Optional[float], "Hold the ln-radius width."] = None,
    n_populations: Annotated[int, "1: one lognormal radius population. 2: two, mixed (6 parameters; for spectra "
                                  "flat over decades that one population cannot follow). Not with fixed shape."] = 1,
    distribution: Annotated[str, "'lognormal' or 'cole_cole' (heavier, exp-like tails in ln tau; ln_width then "
                                 "holds the Cole-Cole exponent c). cole_cole needs n_populations=1."] = "lognormal",
    sigma_imag_std_us_cm: Annotated[Optional[List[float]], "Measurement standard deviation per frequency (uS/cm); "
                                    "if given, residuals are weighted by it instead of relative."] = None,
) -> SipSpectralCalibration:
    """Fit median radius, ln-width and Sigma_s so the Debye-sum spectrum reproduces a measured reference spectrum.

    Least squares on relative residuals. Raises ValueError for bad input or fewer than four usable frequencies
    (seven for two populations).
    """
    f = np.asarray(frequency_hz, float)
    y = np.asarray(sigma_imag_us_cm, float)
    if f.shape != y.shape:
        raise ValueError("frequency_hz and sigma_imag_us_cm differ in length.")
    for name, v in (("reference_sigma0_us_cm", reference_sigma0_us_cm),
                    ("reference_fluid_conductivity_s_m", reference_fluid_conductivity_s_m),
                    ("reference_ionic_strength_mol_l", reference_ionic_strength_mol_l),
                    ("max_frequency_hz", max_frequency_hz), ("surface_diffusivity_m2_s", surface_diffusivity_m2_s)):
        if not v > 0:
            raise ValueError(f"{name} must be positive, got {v}.")
    use = (f > 0) & (f <= max_frequency_hz) & np.isfinite(y) & (y > 0)
    if sigma_imag_std_us_cm is not None:
        sd = np.asarray(sigma_imag_std_us_cm, float)
        if sd.shape != f.shape:
            raise ValueError("sigma_imag_std_us_cm differs in length from frequency_hz.")
        if np.any(~(sd[use] > 0)):
            raise ValueError("sigma_imag_std_us_cm must be positive at every usable frequency.")
    if use.sum() < 4:
        raise ValueError(f"Only {int(use.sum())} usable frequencies at or below {max_frequency_hz} Hz; need four.")
    fu, yu = f[use], y[use]
    den = yu if sigma_imag_std_us_cm is None else sd[use]      # relative residuals, or weighted by the measurement sd
    s0, sw = reference_sigma0_us_cm, reference_fluid_conductivity_s_m
    if distribution not in _DISTRIBUTIONS:
        raise ValueError(f"distribution must be one of {_DISTRIBUTIONS}, got {distribution!r}.")
    if distribution == "cole_cole" and n_populations != 1:
        raise ValueError("The cole_cole distribution supports one population only.")
    if n_populations == 2:
        return _calibrate_two_populations(fu, yu, f[~use], s0, sw, reference_ionic_strength_mol_l,
                                          surface_diffusivity_m2_s, fixed_median_radius_m, fixed_ln_width, den)
    if n_populations != 1:
        raise ValueError(f"n_populations must be 1 or 2, got {n_populations}.")
    free = [n for n, fx in (("ss", None), ("r", fixed_median_radius_m), ("w", fixed_ln_width)) if fx is None]
    cc = distribution == "cole_cole"
    lo = {"ss": math.log(1e-16), "r": math.log(1e-7), "w": 0.02 if cc else 0.05}
    hi = {"ss": math.log(1e-3), "r": math.log(1e-1), "w": 0.999 if cc else 4.0}

    def unpack(x):
        d = dict(zip(free, x))
        return (math.exp(d["ss"]), fixed_median_radius_m if "r" not in d else math.exp(d["r"]),
                fixed_ln_width if "w" not in d else d["w"])

    def resid(x):
        ss, r, w = unpack(x)
        return (_debye_spectrum([s0], [sw], [ss], [1.0], r, w, surface_diffusivity_m2_s, fu, shape=distribution)[0]
                - yu) / den

    best = None
    for r0, w0 in ((1e-5, 1.0), (1e-4, 1.0), (1e-3, 1.0)) if not cc else \
            [(r0, w0) for r0 in (1e-5, 1e-4, 1e-3) for w0 in (0.25, 0.5, 0.8)]:   # hard maximum: 3 or 9 starts
        x0 = [{"ss": math.log(1e-9), "r": math.log(r0), "w": w0}[n] for n in free]
        sol = least_squares(resid, x0, bounds=([lo[n] for n in free], [hi[n] for n in free]), method="trf", max_nfev=400)
        if best is None or sol.cost < best.cost:
            best = sol
    ss, r, w = unpack(best.x)
    warn = [f"{n} at its bound" for n, v in zip(free, best.x) if min(v - lo[n], hi[n] - v) < 1e-3]
    rmse = float(np.sqrt(np.mean((resid(best.x) * den) ** 2)))
    return SipSpectralCalibration(
        median_pore_radius_m=r, ln_width=w, surface_diffusivity_m2_s=surface_diffusivity_m2_s,
        surface_conductance_ref_s=ss, reference_fluid_conductivity_s_m=sw,
        reference_ionic_strength_mol_l=reference_ionic_strength_mol_l, formation_factor=sw * 1e4 / s0,
        reference_sigma0_us_cm=s0, frequencies_used_hz=[float(v) for v in fu],
        frequencies_excluded_hz=[float(v) for v in f[~use]], rmse_us_cm=rmse,
        width_fixed=fixed_ln_width is not None, warnings=warn, distribution=distribution)


def _calibrate_two_populations(fu, yu, f_excluded, s0, sw, ionic, d_eff, fixed_r, fixed_w, den) -> SipSpectralCalibration:
    if fixed_r is not None or fixed_w is not None:
        raise ValueError("A fixed radius or width is not supported with n_populations=2.")
    if len(fu) < 7:
        raise ValueError(f"Only {len(fu)} usable frequencies; two populations need seven.")
    lo = np.array([math.log(1e-16), math.log(1e-7), 0.05, math.log(1e-7), 0.05, -8.0])
    hi = np.array([math.log(1e-3), math.log(1e-1), 4.0, math.log(1e-1), 4.0, 8.0])

    def parts(x):
        return math.exp(x[0]), math.exp(x[1]), x[2], (1.0 / (1.0 + math.exp(-x[5])), math.exp(x[3]), x[4])

    def resid(x):
        ss, r1, w1, second = parts(x)
        return (_debye_spectrum([s0], [sw], [ss], [1.0], r1, w1, d_eff, fu, second=second)[0] - yu) / den

    rng = np.random.default_rng(0)                       # reproducible starts; hard maximum of 30
    best = None
    for _ in range(30):
        x0 = np.array([math.log(1e-9), math.log(10 ** rng.uniform(-6, -3)), rng.uniform(0.3, 2.5),
                       math.log(10 ** rng.uniform(-4, -1.5)), rng.uniform(0.3, 2.5), rng.uniform(-2, 2)])
        sol = least_squares(resid, np.clip(x0, lo + 1e-9, hi - 1e-9), bounds=(lo, hi), method="trf", max_nfev=400)
        if best is None or sol.cost < best.cost:
            best = sol
    ss, r1, w1, (f2, r2, w2) = parts(best.x)
    if r2 < r1:                                          # population 1 is the one with the smaller median radius
        r1, w1, r2, w2, f2 = r2, w2, r1, w1, 1.0 - f2
    names = ["Sigma_s", "radius 1", "width 1", "radius 2", "width 2", "fraction"]
    warn = [f"{n} at its bound" for n, v, l, h in zip(names, best.x, lo, hi) if min(v - l, h - v) < 1e-3]
    rmse = float(np.sqrt(np.mean((resid(best.x) * den) ** 2)))
    return SipSpectralCalibration(
        median_pore_radius_m=r1, ln_width=w1, surface_diffusivity_m2_s=d_eff, surface_conductance_ref_s=ss,
        reference_fluid_conductivity_s_m=sw, reference_ionic_strength_mol_l=ionic, formation_factor=sw * 1e4 / s0,
        reference_sigma0_us_cm=s0, frequencies_used_hz=[float(v) for v in fu],
        frequencies_excluded_hz=[float(v) for v in f_excluded], rmse_us_cm=rmse, width_fixed=False, warnings=warn,
        n_populations=2, second_median_pore_radius_m=r2, second_ln_width=w2, second_fraction=f2)


def predict_sip_spectrum_from_column_state(
    calibration: Annotated[SipSpectralCalibration, "From calibrate_sip_reference_spectrum."],
    times_s: Annotated[List[float], "Times of the prediction (s); increasing if surface_relaxation_time_s > 0."],
    frequency_hz: Annotated[List[float], "Frequencies to predict (Hz)."],
    fluid_conductivity_s_m: Annotated[List[float], "Pore-water conductivity at the electrode (S/m)."],
    ionic_strength_mol_l: Annotated[List[float], "Ionic strength at the electrode (mol/L)."],
    site_fraction_change: Annotated[Dict[str, List[float]], "Per cation, change in exchange-site share since the reference."],
    sorbed_sensitivity: Annotated[Dict[str, float], "kappa_j; empty or zeros for fluid only."],
    salinity_exponent: Annotated[float, "b in Sigma_s ~ I^b."],
    tau_salinity_exponent: Annotated[float, "q: every relaxation time scales as (sigma_w / sigma_w,ref)^-q."] = 0.0,
    surface_relaxation_time_s: Annotated[float, "t_s for Sigma_s to follow its equilibrium value (s); 0 is instant."] = 0.0,
    tau_salinity_exponent_below: Annotated[Optional[float], "q below sigma_w,ref (fresher than the reference); "
                                                            "None uses tau_salinity_exponent on both sides."] = None,
    tau_site_sensitivity: Annotated[Optional[Dict[str, float]], "lambda_j: relaxation times scale by exp(sum lambda_j "
                                                                "d_theta_j) (counterion effect on tau)."] = None,
    tau_relaxation_time_s: Annotated[float, "t_tau: the tau scaling follows its equilibrium value with this time "
                                            "constant (s); 0 is instant. Needs increasing times."] = 0.0,
    tau_shift_population: Annotated[Optional[int], "Two-population calibration only: the tau scaling acts on "
                                    "population 1 (smaller median radius) or 2 alone. None: on all."] = None,
    measured_sigma0_us_cm: Annotated[Optional[List[float]], "If given, sigma_0 per time from the measured sigma' "
                                                            "(and sigma_w = F sigma_0) instead of from "
                                                            "fluid_conductivity_s_m; removes the fluid confounder."] = None,
) -> SipSpectrumPrediction:
    """sigma''(f, t) from the fluid and exchange-site state at an electrode, with the calibrated relaxation-time
    distribution. Sigma_s = Sigma_s,ref (I/I_ref)^b (1 + sum kappa_j d_theta_j); sigma_0 = sigma_w / F (or measured);
    every relaxation time scales by (sigma_w / sigma_w,ref)^-q exp(sum lambda_j d_theta_j), lagged by t_tau."""
    _check_series(times_s, fluid_conductivity_s_m, ionic_strength_mol_l, site_fraction_change)
    fr = np.asarray(frequency_hz, float)
    if fr.size == 0 or np.any(fr <= 0):
        raise ValueError("frequency_hz must be non-empty and positive.")
    cal = calibration
    n = len(times_s)
    fluid = np.asarray(fluid_conductivity_s_m, float)
    ionic = np.asarray(ionic_strength_mol_l, float)
    factor = _surface_factor(site_fraction_change, sorbed_sensitivity, n)
    if np.any(factor <= 0):
        raise ValueError("sorbed_sensitivity drives the surface conductance to zero or below; "
                         "kappa * site fraction change must stay above -1.")
    ss = cal.surface_conductance_ref_s * (ionic / cal.reference_ionic_strength_mol_l) ** salinity_exponent * factor
    ss = _relax(ss, np.asarray(times_s, float), surface_relaxation_time_s)
    if measured_sigma0_us_cm is not None:
        sigma0 = np.asarray(measured_sigma0_us_cm, float)
        if sigma0.shape != (n,) or np.any(~(sigma0 > 0)):
            raise ValueError("measured_sigma0_us_cm must have one positive value per time.")
        fluid = sigma0 * cal.formation_factor * 1e-4
    else:
        sigma0 = fluid * 1e4 / cal.formation_factor
    log_ratio = np.log(fluid / cal.reference_fluid_conductivity_s_m)
    q_below = tau_salinity_exponent if tau_salinity_exponent_below is None else tau_salinity_exponent_below
    log_tf = -np.where(log_ratio >= 0, tau_salinity_exponent, q_below) * log_ratio
    for sp, lam in (tau_site_sensitivity or {}).items():
        if sp not in site_fraction_change:
            raise ValueError(f"tau sensitivity given for {sp!r}, which has no site_fraction_change series.")
        log_tf = log_tf + lam * np.asarray(site_fraction_change[sp], float)
    tf = np.exp(_relax(log_tf, np.asarray(times_s, float), tau_relaxation_time_s))
    second = ((cal.second_fraction, cal.second_median_pore_radius_m, cal.second_ln_width)
              if cal.n_populations == 2 else None)
    if tau_shift_population is not None and (second is None or tau_shift_population not in (1, 2)):
        raise ValueError("tau_shift_population needs a two-population calibration and must be 1 or 2.")
    s2 = _debye_spectrum(sigma0, fluid, ss, tf, cal.median_pore_radius_m, cal.ln_width, cal.surface_diffusivity_m2_s, fr,
                         second=second, shift_population=tau_shift_population, shape=cal.distribution)
    ref = _debye_spectrum([cal.reference_sigma0_us_cm], [cal.reference_fluid_conductivity_s_m],
                          [cal.surface_conductance_ref_s], [1.0], cal.median_pore_radius_m, cal.ln_width,
                          cal.surface_diffusivity_m2_s, fr, second=second, shape=cal.distribution)[0]
    return SipSpectrumPrediction(
        frequency_hz=[float(v) for v in fr], times_s=[float(t) for t in times_s],
        sigma_imag_us_cm=s2.tolist(), delta_sigma_imag_us_cm=(s2 - ref[None, :]).tolist(),
        surface_conductance_s=[float(v) for v in ss], sigma0_us_cm=[float(v) for v in sigma0],
        sorbed_sensitivity={k: float(v) for k, v in sorbed_sensitivity.items()},
        salinity_exponent=salinity_exponent, tau_salinity_exponent=tau_salinity_exponent,
        surface_relaxation_time_s=surface_relaxation_time_s,
        tau_salinity_exponent_below=tau_salinity_exponent_below,
        tau_site_sensitivity={k: float(v) for k, v in (tau_site_sensitivity or {}).items()},
        tau_relaxation_time_s=tau_relaxation_time_s,
        sigma0_source="measured" if measured_sigma0_us_cm is not None else "fluid")
