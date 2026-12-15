"""OpenPNM pore-network modeling tools for SIP mechanistic explanation.

Builds synthetic cubic pore networks with lognormal pore/throat size distributions
and computes the geometric properties that govern induced polarization:
  - Specific surface area → surface polarization magnitude (chargeability)
  - Pore/throat radii → relaxation time distribution

All computations are deterministic and parameter-driven; no LLM calls.
Physics references:
  - Revil & Florsch (2010) doi:10.1111/j.1365-246X.2010.04639.x
  - Zisser et al. (2010) doi:10.1029/2010JB007395
  - Binley & Kemna (2005) in Rubin & Hubbard (eds.), Hydrogeophysics
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from src.schema import PoreNetworkStats, PrecipitationPoreEffect, SipParameterEstimate

_OUTPUT_DIR = os.environ.get("MODELING_OUTPUT_DIR") or None

# EDL physics constants
# Default effective surface ion diffusion coefficient (m²/s). This is the
# single most influential calibration constant in the forward model -- tau goes
# as r²/(2·D_eff), so it sets the predicted relaxation time outright -- and it
# is a fitted property of the mineral surface, not a measured constant of the
# water. It is exposed as the surface_diffusivity_m2_s argument on every tool
# that uses it, so a predicted tau can be reconciled with a measured one;
# nothing here should reach back for the module constant.
_D_EFF_M2_S = 1.3e-9
_EPSILON_0 = 8.854e-12      # vacuum permittivity (F/m)
_EPSILON_R_WATER = 80.0     # relative permittivity of water
_ETA_WATER_PA_S = 1.0e-3   # dynamic viscosity of water at 20 °C (Pa·s)
_ZETA_DEFAULT_V = -0.04     # default zeta potential (V) for iron-oxide coated silica


def require_fluid_chemistry(
    fluid_conductivity_sm: Optional[float], ionic_strength_mol_l: Optional[float]
) -> None:
    """Refuse to model a pore fluid nobody specified.

    These two used to default to 0.1 S/m and 0.01 mol/L across every tool here,
    so a caller who never mentioned the water still got numbers back. For the
    1 mM NaCl columns in this project the true values are 0.0123 S/m and 0.001
    mol/L — a factor of 8 to 10 — and the error does not surface where you would
    look for it: Cole-Cole tau is set by pore geometry and does not move with
    fluid conductivity at all, while chargeability does. At 1 mM the default
    returns m = 0.016 against a true 0.040, and _M_MIN_IP (0.02) -- this
    project's own boundary for a meaningful IP signal -- lies between them.

    Shared by every tool that takes a pore fluid, so that fixing one entry point
    does not leave the others open.
    """
    for name, value in (
        ("fluid_conductivity_sm", fluid_conductivity_sm),
        ("ionic_strength_mol_l", ionic_strength_mol_l),
    ):
        if value is None:
            raise ValueError(
                f"{name} is required; these tools no longer substitute a default for it. "
                "Use a measured value for this column's water where one exists, otherwise "
                "run simulate_equilibrium_precipitation and pass its final_aqueous_state "
                "(fluid_conductivity_S_m and ionic_strength_mol_L), which describe the same "
                "water. A default here is a factor-of-8 error on a 1 mM NaCl column and "
                "changes the verdict on whether an IP signal is present."
            )
        if value <= 0:
            raise ValueError(f"{name} must be positive, got {value!r}.")

def require_positive_calibration(**values: Optional[float]) -> None:
    """Reject a non-positive calibration constant instead of propagating a NaN.

    These used to be module constants, so there was nothing to validate. Now
    that a caller can set them, a zero diffusivity would divide tau by zero and
    a negative surface conductance would produce a negative chargeability, both
    of which travel a long way before they look wrong.
    """
    for name, value in values.items():
        if value is None:
            raise ValueError(f"{name} is required and has no default.")
        if value <= 0:
            raise ValueError(f"{name} must be positive, got {value!r}.")


# Empirical surface conductance model (Revil & Glover 1997; Weller et al. 2010)
# Σs scales with ionic strength via Debye–Hückel screening:
#   Σs ≈ Σs_ref × √(I / I_ref)
# where Σs_ref ≈ 5×10⁻⁹ S at I_ref = 0.01 mol/L (quartz-dominated sediment).
# For iron-(hydr)oxide or sulfide coatings use Σs ~ 1–5×10⁻⁸ S.
# The Bikerman–Dukhin formula yields electrophoretic mobility [m/s] not surface
# conductance [S]; it is not used here.
# Defaults for the Sigma_s scaling. Like D_eff these are calibration values,
# exposed as surface_conductance_ref_s / surface_conductance_ref_ionic_strength_mol_l;
# they set the magnitude of the predicted chargeability.
_SIGMA_S_REF_S = 5e-9      # reference surface conductance at _I_REF_MOL_L
_I_REF_MOL_L = 0.01        # mol/L


def _significant(value: float, digits: int = 8) -> float:
    """Round to significant digits, not decimal places.

    round(m, 4) looks harmless until m is 9.3e-04, which it flattens to one
    significant figure. Chargeability here spans 1e-04 to 1e-01 and tau spans
    microseconds to seconds, so a fixed number of decimals throws away most of
    the small values -- and, worse, makes the function piecewise constant: a
    least-squares fit against it sees a Jacobian of exact zeros and reports
    convergence without having moved. Significant digits keep the resolution
    wherever the value happens to sit.
    """
    if value == 0 or not math.isfinite(value):
        return float(value)
    return float(round(value, digits - 1 - int(math.floor(math.log10(abs(value))))))


def _percentiles(arr: np.ndarray, keys=(10, 25, 50, 75, 90)) -> Dict[str, float]:
    return {str(k): float(np.percentile(arr, k)) for k in keys}


def _save_output(label: str, data: dict) -> Optional[str]:
    if not _OUTPUT_DIR:
        return None
    out_dir = Path(_OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{label}.json"
    path.write_text(json.dumps(data, indent=2))
    return str(path)


def build_pore_network(
    n_side: int = 10,
    mean_pore_diam_um: float = 20.0,
    std_pore_diam_um: float = 6.0,
    throat_diam_fraction: float = 0.5,
    throat_diam_std_fraction: float = 0.15,
    spacing_um: float = 50.0,
    random_seed: int = 42,
    output_label: Optional[str] = None,
    n_layers: Optional[int] = None,
    solve_conduction: bool = False,
    return_geometry: bool = False,
) -> PoreNetworkStats:
    """Build a cubic pore network and compute SIP-relevant geometric properties.

    Creates an n_side×n_side×n_side cubic lattice using OpenPNM. Pore diameters
    follow a lognormal distribution; throat diameters are sampled as a fraction
    of the smaller connected pore.

    Parameters
    ----------
    n_side : number of pores per side (total pores = n_side³).
    mean_pore_diam_um : mean pore diameter in µm.
    std_pore_diam_um : standard deviation of pore diameter in µm.
    throat_diam_fraction : mean throat diameter as fraction of the smaller pore.
    throat_diam_std_fraction : std of throat-to-pore diameter ratio.
    spacing_um : lattice spacing in µm (centre-to-centre distance).
    random_seed : numpy random seed for reproducibility.
    output_label : if set, write result JSON to MODELING_OUTPUT_DIR.
    n_layers : pores in z; 1 gives a 2D network (porosity and surface area then per slab of thickness spacing).
        Default n_side (cubic).
    solve_conduction : solve Ohmic conduction across x (cylindrical throats of length spacing minus the two
        pore radii, pore bodies not resistive) and report the network formation factor sigma_w / sigma_bulk.
    return_geometry : include pore coordinates, radii, throat connections and radii, and (with the solve)
        the potential per pore, for plotting. Large for big networks.
    """
    import openpnm as op

    nz = n_side if n_layers is None else int(n_layers)
    if n_side < 2 or nz < 1:
        raise ValueError(f"n_side must be at least 2 and n_layers at least 1, got {n_side}, {nz}.")
    if spacing_um <= 0 or mean_pore_diam_um <= 0:
        raise ValueError("spacing_um and mean_pore_diam_um must be positive.")

    rng = np.random.default_rng(random_seed)

    net = op.network.Cubic(shape=[n_side, n_side, nz], spacing=spacing_um * 1e-6)
    Np = net.Np
    Nt = net.Nt

    # Pore diameter: lognormal parameterised by mean and std in µm
    mu_um, sigma_um = mean_pore_diam_um, std_pore_diam_um
    mu_ln = np.log(mu_um**2 / np.sqrt(sigma_um**2 + mu_um**2))
    sigma_ln = np.sqrt(np.log(1 + (sigma_um / mu_um) ** 2))
    pore_diam_m = rng.lognormal(mu_ln, sigma_ln, Np) * 1e-6
    net["pore.diameter"] = pore_diam_m

    # Throat diameters: fraction of the smaller connected pore
    conns = net["throat.conns"]
    smaller_pore = np.minimum(pore_diam_m[conns[:, 0]], pore_diam_m[conns[:, 1]])
    ratio = rng.normal(throat_diam_fraction, throat_diam_std_fraction, Nt)
    ratio = np.clip(ratio, 0.1, 0.95)
    throat_diam_m = smaller_pore * ratio
    net["throat.diameter"] = throat_diam_m

    # Geometric properties
    pore_r = pore_diam_m / 2.0
    throat_r = throat_diam_m / 2.0

    # Pore volume (spheres)
    Vp = np.sum((4.0 / 3.0) * np.pi * pore_r**3)
    # Bulk volume
    Vb = n_side * n_side * nz * (spacing_um * 1e-6) ** 3
    porosity = float(Vp / Vb)

    # Specific surface area: sum of sphere surfaces / Vb
    A_total = np.sum(4.0 * np.pi * pore_r**2)
    Sp = float(A_total / Vb)

    # Coordination number: Nt connections / Np pores × 2 (each throat shared by 2 pores)
    z_mean = 2.0 * Nt / Np

    stats = PoreNetworkStats(
        n_pores=Np,
        n_throats=Nt,
        mean_pore_radius_m=float(np.mean(pore_r)),
        std_pore_radius_m=float(np.std(pore_r)),
        mean_throat_radius_m=float(np.mean(throat_r)),
        std_throat_radius_m=float(np.std(throat_r)),
        porosity=round(porosity, 4),
        specific_surface_area_m2_m3=round(Sp, 2),
        mean_coordination_number=round(z_mean, 2),
        pore_radius_percentiles_m=_percentiles(pore_r),
    )
    extra = {"n_layers": nz}
    potential = None
    if solve_conduction:
        a = spacing_um * 1e-6
        length = a - pore_r[conns[:, 0]] - pore_r[conns[:, 1]]
        if np.any(length <= 0):
            raise ValueError("Pores overlap their neighbours (diameter >= spacing); increase spacing_um.")
        net["throat.electrical_conductance"] = np.pi * throat_r ** 2 / length     # per unit fluid conductivity
        phase = op.phase.Phase(network=net)
        phase["throat.electrical_conductance"] = net["throat.electrical_conductance"]
        alg = op.algorithms.OhmicConduction(network=net, phase=phase)
        alg.set_value_BC(pores=net.pores("xmin"), values=1.0)
        alg.set_value_BC(pores=net.pores("xmax"), values=0.0)
        alg.run()
        current = float(np.sum(alg.rate(pores=net.pores("xmin"))))
        lx = (n_side - 1) * a
        area = n_side * a * nz * a
        sigma_rel = current * lx / area                                         # sigma_bulk / sigma_w
        if not sigma_rel > 0:
            raise ValueError(f"Conduction solve gave a non-positive bulk conductance ({sigma_rel}).")
        extra["formation_factor"] = float(1.0 / sigma_rel)
        potential = np.asarray(alg["pore.voltage"] if "pore.voltage" in alg else alg.x, float)
    if return_geometry:
        extra["geometry"] = {"pore_coords_m": net["pore.coords"].tolist(), "pore_radius_m": pore_r.tolist(),
                             "throat_conns": conns.tolist(), "throat_radius_m": throat_r.tolist(),
                             "pore_potential": None if potential is None else potential.tolist()}
    stats = stats.model_copy(update=extra)

    if output_label:
        path = _save_output(f"pore_network_{output_label}", stats.model_dump())
        # stats is immutable Pydantic model; rebuild with path if needed (not in schema — just log)
        if path:
            _save_output(f"pore_network_{output_label}_meta", {"metadata_path": path})

    return stats


def _cole_cole_sigma_imag(omega: np.ndarray, d_sigma: float, tau: float, c: float) -> np.ndarray:
    x = (omega * tau) ** c
    return d_sigma * x * np.sin(c * np.pi / 2) / (1 + 2 * x * np.cos(c * np.pi / 2) + x ** 2)


# A lognormal pore population gives a Debye peak (c = 1) when narrow, and
# saturates at c of roughly 0.4-0.5 however wide it gets -- larger pores
# polarize less, which trims the slow tail. The floor depends on the fluid and
# surface, so the forward fit computes it per point rather than assuming one.


def predicted_cole_cole(tau: np.ndarray, strength: np.ndarray) -> tuple:
    """(tau, c) of a Cole-Cole fitted to the spectrum sum_i strength_i * Debye(tau_i).

    The same functional form the characterization tools fit to measured sigma'',
    so the predicted tau and c mean what the measured ones mean.
    """
    from scipy.optimize import least_squares

    lo, hi = np.log10(tau.min()) - 2.0, np.log10(tau.max()) + 2.0
    omega = 1.0 / np.logspace(hi, lo, 80)
    spectrum = (strength[None, :] * omega[:, None] * tau[None, :]
                / (1.0 + (omega[:, None] * tau[None, :]) ** 2)).sum(axis=1)
    scale = float(spectrum.max())
    if not np.isfinite(scale) or scale <= 0:
        return float(np.sqrt(tau.min() * tau.max())), 1.0
    target = spectrum / scale
    tau0 = float(np.sqrt(tau.min() * tau.max()))

    def resid(p):
        return _cole_cole_sigma_imag(omega, p[0], 10.0 ** p[1], p[2]) - target

    # Tight tolerances and no rounding: the forward fit differentiates this by
    # finite differences, and a c that is rounded, or converged only loosely,
    # is piecewise constant at that scale -- the same flat-Jacobian trap
    # _significant exists to avoid.
    fit = least_squares(resid, x0=[2.0, np.log10(tau0), 0.7],
                        bounds=([1e-6, lo, 0.01], [1e3, hi, 1.0]),
                        xtol=1e-14, ftol=1e-14, gtol=1e-14, max_nfev=2000)
    return float(10.0 ** fit.x[1]), float(fit.x[2])


def estimate_sip_parameters(
    mean_pore_radius_m: float = 10e-6,
    std_pore_radius_m: float = 3e-6,
    fluid_conductivity_sm: Optional[float] = None,
    ionic_strength_mol_l: Optional[float] = None,
    surface_conductance_s: Optional[float] = None,
    zeta_potential_v: float = _ZETA_DEFAULT_V,
    porosity: float = 0.3,
    specific_surface_area_m2m3: Optional[float] = None,
    surface_diffusivity_m2_s: float = _D_EFF_M2_S,
    surface_conductance_ref_s: float = _SIGMA_S_REF_S,
    surface_conductance_ref_ionic_strength_mol_l: float = _I_REF_MOL_L,
    output_label: Optional[str] = None,
) -> SipParameterEstimate:
    """Estimate Cole-Cole parameters from pore-network geometry and EDL physics.

    Uses the surface-polarisation model of Revil & Florsch (2010):
      τ_i = r_i² / (2 · D_eff)
      m_i = Σs / (σ_fluid·r_i/3 + Σs)   [sphere geometry]

    Debye length: 1/κ = 0.304 / √I  (nm, I in mol/L) for monovalent electrolyte.

    If surface_conductance_s is not provided it is estimated from ionic strength scaling.

    Parameters
    ----------
    mean_pore_radius_m : mean pore radius (m).
    std_pore_radius_m : std of pore radius (m).
    fluid_conductivity_sm : pore-fluid conductivity (S/m). Required — see
        require_fluid_chemistry for why there is no default.
    ionic_strength_mol_l : ionic strength (mol/L). Required, same reasoning.
    surface_conductance_s : surface conductance Σs (S); estimated if None.
    zeta_potential_v : zeta potential (V), used only when surface_conductance_s is None.
    porosity : bulk porosity (dimensionless).
    specific_surface_area_m2m3 : Sp (m²/m³); if None estimated as 3·φ/r_mean.
    surface_diffusivity_m2_s : D_eff in τ = r²/(2·D_eff) (m²/s). The knob to turn
        when a predicted τ has to be reconciled with a measured one; it is a
        property of the mineral surface, so the default suits the quartz /
        iron-oxide sediments this project models and nothing else.
    surface_conductance_ref_s : Σs at the reference ionic strength (S). Sets the
        magnitude of the predicted chargeability.
    surface_conductance_ref_ionic_strength_mol_l : the ionic strength that
        surface_conductance_ref_s refers to (mol/L).
    output_label : if set, write result JSON to MODELING_OUTPUT_DIR.
    """
    require_fluid_chemistry(fluid_conductivity_sm, ionic_strength_mol_l)
    require_positive_calibration(
        surface_diffusivity_m2_s=surface_diffusivity_m2_s,
        surface_conductance_ref_s=surface_conductance_ref_s,
        surface_conductance_ref_ionic_strength_mol_l=surface_conductance_ref_ionic_strength_mol_l,
    )

    # Sample pore radii distribution (lognormal from mean + std)
    mu_ln, sigma_ln = _lognormal_params(mean_pore_radius_m, std_pore_radius_m)
    pore_radii = np.exp(
        np.linspace(mu_ln - 3 * sigma_ln, mu_ln + 3 * sigma_ln, 200)
    )
    weights = np.exp(-0.5 * ((np.log(pore_radii) - mu_ln) / sigma_ln) ** 2)
    weights /= weights.sum()

    # Debye length
    kappa_inv_m: Optional[float] = None
    if ionic_strength_mol_l > 0:
        kappa_inv_nm = 0.304 / np.sqrt(ionic_strength_mol_l)
        kappa_inv_m = kappa_inv_nm * 1e-9

    # Surface conductance Σs — empirical ionic-strength scaling
    # (Revil & Glover 1997; Weller et al. 2010)
    # Σs ≈ Σs_ref × √(I / I_ref), valid for quartz/iron-(hydr)oxide sediments.
    if surface_conductance_s is None:
        if ionic_strength_mol_l > 0:
            Sigma_s = surface_conductance_ref_s * np.sqrt(
                ionic_strength_mol_l / surface_conductance_ref_ionic_strength_mol_l
            )
        else:
            Sigma_s = surface_conductance_ref_s
        Sigma_s = max(Sigma_s, 1e-12)
    else:
        Sigma_s = surface_conductance_s

    # Relaxation times: τ = r² / (2·D_eff)
    tau_arr = pore_radii**2 / (2.0 * surface_diffusivity_m2_s)

    # Chargeability: m_i = Σs / (σ_fluid·r_i/3 + Σs)  [sphere, Revil 2010 eq. 28]
    m_arr = Sigma_s / (fluid_conductivity_sm * pore_radii / 3.0 + Sigma_s)

    # Weighted means and ranges
    tau_mean = float(np.average(tau_arr, weights=weights))
    m_mean = float(np.average(m_arr, weights=weights))

    p10, p90 = float(np.percentile(pore_radii, 10)), float(np.percentile(pore_radii, 90))
    tau_p10 = p10**2 / (2.0 * surface_diffusivity_m2_s)
    tau_p90 = p90**2 / (2.0 * surface_diffusivity_m2_s)
    m_p10 = Sigma_s / (fluid_conductivity_sm * p90 / 3.0 + Sigma_s)  # larger r → lower m
    m_p90 = Sigma_s / (fluid_conductivity_sm * p10 / 3.0 + Sigma_s)

    # Cole-Cole c of the spectrum this pore population actually predicts, read
    # off by fitting the same form the characterization tools fit to data, so a
    # predicted c and a measured c mean the same thing. It replaced the rule of
    # thumb c = 1 - sigma_ln/pi, which is not what the model implies.
    tau_peak, c_exp = predicted_cole_cole(tau_arr, weights * m_arr)

    peak_freq_hz = 1.0 / (2.0 * np.pi * tau_peak)

    # Specific surface area estimate if not provided
    Sp_est = specific_surface_area_m2m3 or (3.0 * porosity / mean_pore_radius_m)

    # Build interpretation string
    debye_nm = kappa_inv_m * 1e9 if kappa_inv_m else None
    du_number = Sigma_s / (fluid_conductivity_sm * mean_pore_radius_m + 1e-30) if mean_pore_radius_m > 0 else 0
    if du_number > 0.1:
        surface_regime = "surface-conductance dominated (Du > 0.1): significant IP response expected"
    else:
        surface_regime = "fluid-conductance dominated (Du < 0.1): weak IP response"

    interpretation = (
        f"Mean pore radius {mean_pore_radius_m * 1e6:.1f} µm gives a spectrum peaking at "
        f"τ = {tau_peak*1e3:.3g} ms "
        f"(f_peak ≈ {peak_freq_hz:.2f} Hz). Chargeability m ≈ {m_mean:.3f}. "
        f"Dukhin number Du = {du_number:.3f}: {surface_regime}. "
        f"Specific surface area ≈ {Sp_est:.1f} m²/m³."
    )

    result = SipParameterEstimate(
        chargeability_mean=_significant(m_mean),
        chargeability_range=[_significant(m_p10), _significant(m_p90)],
        tau_mean_s=_significant(tau_mean),
        tau_peak_s=_significant(tau_peak),
        tau_range_s=[_significant(tau_p10), _significant(tau_p90)],
        peak_frequency_hz=_significant(peak_freq_hz),
        c_exponent=_significant(c_exp),
        surface_conductance_S=round(float(Sigma_s), 12),
        surface_diffusivity_m2_s_used=surface_diffusivity_m2_s,
        debye_length_nm=round(debye_nm, 3) if debye_nm else None,
        interpretation=interpretation,
    )

    if output_label:
        _save_output(f"sip_estimate_{output_label}", result.model_dump())

    return result


def simulate_mineral_precipitation_effect(
    mineral: str,
    volume_fraction_precipitated: float,
    mean_pore_radius_m: float = 10e-6,
    std_pore_radius_m: float = 3e-6,
    porosity_initial: float = 0.30,
    fluid_conductivity_sm: Optional[float] = None,
    ionic_strength_mol_l: Optional[float] = None,
    surface_conductance_precipitate_s: Optional[float] = None,
    surface_diffusivity_m2_s: float = _D_EFF_M2_S,
    surface_conductance_ref_s: float = _SIGMA_S_REF_S,
    surface_conductance_ref_ionic_strength_mol_l: float = _I_REF_MOL_L,
    output_label: Optional[str] = None,
) -> PrecipitationPoreEffect:
    """Estimate how mineral precipitation changes pore geometry and the SIP response.

    Models precipitation as uniform coating of pore walls: pore radii shrink and
    specific surface area changes. Then recomputes SIP parameters for both initial
    and final geometry.

    Parameters
    ----------
    mineral : name of the precipitating mineral (informational).
    volume_fraction_precipitated : fraction of pore space filled (0–1).
    mean_pore_radius_m, std_pore_radius_m : initial pore size statistics.
    porosity_initial : initial bulk porosity.
    fluid_conductivity_sm : pore-fluid conductivity (S/m). Required — see
        require_fluid_chemistry for why there is no default.
    ionic_strength_mol_l : ionic strength (mol/L). Required, same reasoning.
    surface_conductance_precipitate_s : Σs of the new mineral surface; if None,
        inherits the estimate from ionic strength scaling.
    surface_diffusivity_m2_s, surface_conductance_ref_s,
    surface_conductance_ref_ionic_strength_mol_l : forward-model calibration,
        passed to both estimate_sip_parameters calls so the before/after pair is
        computed under the same calibration. See estimate_sip_parameters.
    output_label : if set, write result JSON to MODELING_OUTPUT_DIR.
    """
    require_fluid_chemistry(fluid_conductivity_sm, ionic_strength_mol_l)

    if not 0.0 <= volume_fraction_precipitated < 1.0:
        raise ValueError("volume_fraction_precipitated must be in [0, 1).")

    # Initial geometry
    Sp_initial = 3.0 * porosity_initial / mean_pore_radius_m

    # After precipitation: pore volume shrinks by (1 - volume_fraction_precipitated)
    # Uniform coating model: new pore radius r' = r · sqrt(1 - Vf)
    scale = np.sqrt(1.0 - volume_fraction_precipitated)
    mean_r_new = mean_pore_radius_m * scale
    std_r_new = std_pore_radius_m * scale
    porosity_final = porosity_initial * (1.0 - volume_fraction_precipitated)
    Sp_final = 3.0 * porosity_final / mean_r_new  # may increase as surface area concentrates

    # SIP parameters before
    init_sip = estimate_sip_parameters(
        mean_pore_radius_m=mean_pore_radius_m,
        std_pore_radius_m=std_pore_radius_m,
        fluid_conductivity_sm=fluid_conductivity_sm,
        ionic_strength_mol_l=ionic_strength_mol_l,
        specific_surface_area_m2m3=Sp_initial,
        surface_diffusivity_m2_s=surface_diffusivity_m2_s,
        surface_conductance_ref_s=surface_conductance_ref_s,
        surface_conductance_ref_ionic_strength_mol_l=surface_conductance_ref_ionic_strength_mol_l,
    )

    # SIP parameters after (precipitate surface may have different Σs)
    final_sip = estimate_sip_parameters(
        mean_pore_radius_m=mean_r_new,
        std_pore_radius_m=std_r_new,
        fluid_conductivity_sm=fluid_conductivity_sm,
        ionic_strength_mol_l=ionic_strength_mol_l,
        surface_conductance_s=surface_conductance_precipitate_s,
        specific_surface_area_m2m3=Sp_final,
        surface_diffusivity_m2_s=surface_diffusivity_m2_s,
        surface_conductance_ref_s=surface_conductance_ref_s,
        surface_conductance_ref_ionic_strength_mol_l=surface_conductance_ref_ionic_strength_mol_l,
    )

    tau_shift = np.log10(final_sip.tau_mean_s) - np.log10(init_sip.tau_mean_s)
    m_change = final_sip.chargeability_mean - init_sip.chargeability_mean
    sa_change_pct = 100.0 * (Sp_final - Sp_initial) / Sp_initial

    # Physical interpretation
    if sa_change_pct > 10 and m_change > 0:
        sip_interp = (
            f"{mineral} precipitation increases specific surface area by {sa_change_pct:.1f}% "
            f"and raises chargeability by Δm = {m_change:.3f}. "
            f"Relaxation time shifts by {tau_shift:+.2f} decades (pore shrinkage → faster τ)."
        )
    elif tau_shift < -0.2:
        sip_interp = (
            f"{mineral} pore filling shrinks pore radii, shifting τ to shorter times "
            f"({tau_shift:+.2f} decades). IP peak moves to higher frequency."
        )
    else:
        sip_interp = (
            f"{mineral} precipitation has a modest geometric effect "
            f"(Δm = {m_change:.3f}, Δlog10τ = {tau_shift:+.2f} decades)."
        )

    result = PrecipitationPoreEffect(
        mineral=mineral,
        volume_fraction_precipitated=volume_fraction_precipitated,
        initial_porosity=round(porosity_initial, 4),
        final_porosity=round(porosity_final, 4),
        initial_specific_surface_area_m2_m3=round(Sp_initial, 2),
        final_specific_surface_area_m2_m3=round(Sp_final, 2),
        surface_area_change_pct=round(sa_change_pct, 2),
        tau_shift_decades=round(float(tau_shift), 3),
        chargeability_change=round(m_change, 4),
        sip_interpretation=sip_interp,
    )

    if output_label:
        _save_output(f"precip_effect_{output_label}", result.model_dump())

    return result


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _lognormal_params(mean: float, std: float):
    """Convert arithmetic mean/std to lognormal µ_ln, σ_ln."""
    mu_ln = np.log(mean**2 / np.sqrt(std**2 + mean**2))
    sigma_ln = np.sqrt(np.log(1.0 + (std / mean) ** 2))
    return float(mu_ln), float(sigma_ln)
