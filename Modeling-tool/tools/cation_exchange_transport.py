"""1-D reactive transport with competitive cation exchange (column breakthrough).

Structure follows the cation-exchange model of Strobel et al. (2025): advection and
dispersion of each species in a column, competitive Langmuir sorption onto a
fixed site density with first-order kinetics (k_sorb = k_desorb / K), and an
optional first-order precipitation loss from the aqueous phase.

Per species j in cell i (c in mmol/L, s in mmol/g, rho_s in g/L):
  n dc_j/dt = -d(v c_j)/dx + d/dx(n D dc_j/dx) + (1 - n) rho_s (r_desorb_j - r_sorb_j) - n k_precip_j c_j
  ds_j/dt   = r_sorb_j - r_desorb_j
  r_sorb_j   = (k_desorb_j / K_j) c_j s_free,   s_free = s_max - sum_k z_k s_k
  r_desorb_j = k_desorb_j s_j
The pore velocity is v = Q / (A n); D = D_m + alpha v.

Inlet: advective inflow of the injection history plus a dispersive flux against the
boundary cell. Outlet: advective outflow only. Optionally, pore-water and sorbed
concentrations are also reported at given positions inside the column (for example
SIP electrode pairs).

Mass balance is checked for species without precipitation: the change in column
mass must equal the integrated inflow minus outflow. Inputs and outputs are
Pydantic models (src/schema.py). No LLM calls.
"""
from __future__ import annotations

import math
import time
from typing import Annotated, List, Sequence

import numpy as np
from scipy.integrate import solve_ivp
from scipy import sparse

from src.schema import CationExchangeInput, CationExchangeResult, InflowSegment

_ML_H_TO_M3_S = 1e-6 / 3600.0
_G_CM3_TO_G_L = 1000.0
_L_PER_M3 = 1000.0
_trapezoid = getattr(np, "trapezoid", None) or np.trapz
_N_OUTPUT_GRID = 4000  # fine output grid so the mass-balance quadrature resolves the inlet transient


def _inflow_at(t: float, segments: Sequence[InflowSegment], background: InflowSegment,
               species: Sequence[str]) -> np.ndarray:
    """Inflow concentrations (mmol/L) at time t (s), from the injection history."""
    start = 0.0
    for seg in segments:
        if t < start + seg.duration_s:
            return np.array([seg.concentrations_mmol_l.get(s, 0.0) for s in species])
        start += seg.duration_s
    return np.array([background.concentrations_mmol_l.get(s, 0.0) for s in species])


def _equilibrium_sorbed(c: np.ndarray, sorb_idx: Sequence[int], K: np.ndarray,
                        charges: np.ndarray, smax: float) -> np.ndarray:
    """Competitive Langmuir equilibrium for the sorbing species at aqueous concentrations c."""
    denom = 1.0 + np.sum(charges[list(sorb_idx)] * c[list(sorb_idx)] / K)
    return smax * (c[list(sorb_idx)] / K) / denom


def _validate(params: CationExchangeInput) -> None:
    for s in params.species:
        if s not in params.charges:
            raise ValueError(f"No charge given for species {s!r}.")
    for s in params.sorbing:
        if s not in params.species:
            raise ValueError(f"Sorbing species {s!r} is not in species.")
        if s not in params.half_saturation_mmol_l or s not in params.k_desorb_s:
            raise ValueError(f"Sorbing species {s!r} needs half_saturation_mmol_l and k_desorb_s.")
        if params.charges[s] <= 0:
            raise ValueError(f"Sorbing species {s!r} must have a positive charge.")
    if not params.injection:
        raise ValueError("At least one injection segment is required.")
    unknown = [s for s in params.initial_concentrations_mmol_l if s not in params.species]
    if unknown:
        raise ValueError(f"initial_concentrations_mmol_l has species not in species: {unknown}.")
    bad = [x for x in params.observation_positions_m if not 0.0 <= x <= params.column_length_m]
    if bad:
        raise ValueError(f"observation_positions_m outside the column (0 to {params.column_length_m} m): {bad}.")


def simulate_cation_exchange(
    params: Annotated[CationExchangeInput, "Column, sorption and injection description."],
) -> Annotated[CationExchangeResult, "Outflow breakthrough, final solid state and mass balance."]:
    """Simulate one injection experiment and return the outflow breakthrough.

    Raises ValueError for inconsistent inputs. A solver failure is returned in
    solver_status with NaN outputs, never hidden.
    """
    _validate(params)
    sp = list(params.species)
    n_sp = len(sp)
    charges = np.array([params.charges[s] for s in sp], dtype=float)
    sorb_names = [s for s in sp if s in params.sorbing]
    sorb_idx = [sp.index(s) for s in sorb_names]
    n_so = len(sorb_idx)
    K = np.array([params.half_saturation_mmol_l[s] for s in sorb_names], dtype=float)
    kd = np.array([params.k_desorb_s[s] for s in sorb_names], dtype=float)
    ks = kd / K
    kp = np.array([params.k_precip_s.get(s, 0.0) for s in sp], dtype=float)
    has_precip = bool(np.any(kp > 0))

    n_por = params.porosity
    area = math.pi * params.column_radius_m ** 2
    q = params.flow_ml_h * _ML_H_TO_M3_S            # m^3/s
    q_darcy = q / area                               # Darcy flux, m/s
    v = q_darcy / n_por                              # pore velocity, m/s
    L = params.column_length_m
    N = params.n_cells
    dx = L / N
    D = params.molecular_diffusion_m2_s + params.dispersivity_m * v
    rho = params.solid_density_g_cm3 * _G_CM3_TO_G_L  # g/L
    solid_factor = (1.0 - n_por) * rho               # bulk solid density term for the reaction rates
    water_factor = n_por

    c0 = np.array([params.initial_concentrations_mmol_l.get(s, 0.0) for s in sp], dtype=float)
    s0 = _equilibrium_sorbed(c0, sorb_idx, K, charges, params.smax_mmol_g)
    y0 = np.concatenate([np.tile(c0, (N, 1)).ravel(), np.tile(s0, (N, 1)).ravel()])

    t_obs = np.array(sorted(params.observation_times_s), dtype=float)
    if t_obs.size == 0:
        raise ValueError("observation_times_s must not be empty.")
    t_end = float(t_obs[-1])
    t_grid = np.unique(np.concatenate([np.linspace(0.0, t_end, _N_OUTPUT_GRID), t_obs]))

    deadline = time.monotonic() + params.max_wall_time_s

    class _WallTimeExceeded(Exception):
        pass

    def rhs(t: float, y: np.ndarray) -> np.ndarray:
        if time.monotonic() > deadline:
            raise _WallTimeExceeded(t)
        c = y[: N * n_sp].reshape(N, n_sp)
        s = y[N * n_sp:].reshape(N, n_so)
        c_in = _inflow_at(t, params.injection, params.background, sp)
        s_free = params.smax_mmol_g - s @ charges[sorb_idx]
        r_sorb = ks[None, :] * c[:, sorb_idx] * s_free[:, None]
        r_des = kd[None, :] * s
        flux = np.empty((N + 1, n_sp))
        flux[0] = q_darcy * c_in - n_por * D * (c[0] - c_in) / (dx / 2.0)
        flux[1:N] = q_darcy * c[:-1] - n_por * D * (c[1:] - c[:-1]) / dx
        flux[N] = q_darcy * c[-1]
        dc = -(flux[1:] - flux[:-1]) / dx / water_factor
        react = np.zeros_like(c)
        react[:, sorb_idx] = solid_factor / water_factor * (r_des - r_sorb)
        react -= kp[None, :] * c
        dc = dc + react
        ds = r_sorb - r_des
        return np.concatenate([dc.ravel(), ds.ravel()])

    # Jacobian sparsity: cells couple to their neighbours (advection, dispersion); within a cell
    # all aqueous species couple through s_free and the sorbed states couple to their own aqueous
    # species. Without this the BDF Jacobian is dense and the run is far too slow.
    n_state = N * (n_sp + n_so)
    pattern = sparse.lil_matrix((n_state, n_state), dtype=int)
    for i in range(N):
        for j in (i - 1, i, i + 1):
            if 0 <= j < N:
                ci = slice(i * n_sp, (i + 1) * n_sp)
                cj = slice(j * n_sp, (j + 1) * n_sp)
                pattern[ci, cj] = 1
        si = slice(N * n_sp + i * n_so, N * n_sp + (i + 1) * n_so)
        pattern[si, si] = 1
        pattern[si, i * n_sp: (i + 1) * n_sp] = 1
        pattern[i * n_sp: (i + 1) * n_sp, si] = 1
        pattern[si, si] = 1
    warnings: List[str] = []
    nan_obs = [float("nan")] * len(t_obs)
    status = "failed"
    try:
        sol = solve_ivp(rhs, (0.0, t_end), y0, method="BDF", t_eval=t_grid,
                        rtol=1e-6, atol=1e-9, first_step=1.0, jac_sparsity=pattern.tocsr())
    except _WallTimeExceeded as exc:
        sol = None
        status = "timeout"
        warnings.append(f"Stopped after max_wall_time_s = {params.max_wall_time_s:g} s at simulated "
                        f"t = {float(exc.args[0]):.0f} s of {t_end:.0f} s; the system is too stiff "
                        f"(fast sorption kinetics) to finish in time.")
    if sol is None or not sol.success:
        if sol is not None:
            warnings.append(f"Integration did not complete: {sol.message}")
        return CationExchangeResult(
            observation_times_s=[float(t) for t in t_obs],
            outflow_mmol_l={s: list(nan_obs) for s in sp},
            final_sorbed_mmol_g={s: float("nan") for s in sorb_names},
            positions_m=[float(x) for x in params.observation_positions_m],
            mass_balance_error=float("nan"),
            pore_volumes_run=float(q * t_end / (area * L * n_por)),
            solver_status=status, warnings=warnings,
        )

    Y = sol.y
    out_all = Y[(N - 1) * n_sp: N * n_sp, :]            # n_sp x time, outlet cell
    out_at_obs = {s: [float(np.interp(t, sol.t, out_all[k])) for t in t_obs] for k, s in enumerate(sp)}

    # In-column values: linear interpolation between cell centres (held constant beyond the
    # first and last centre), then in time onto the observation times.
    x_c = (np.arange(N) + 0.5) * dx
    C_all = Y[: N * n_sp, :].reshape(N, n_sp, -1)       # cell x species x time
    S_all = Y[N * n_sp:, :].reshape(N, n_so, Y.shape[1])  # explicit time size: n_so may be 0
    aq_pos = {s: [] for s in sp}
    so_pos = {s: [] for s in sorb_names}
    for x in params.observation_positions_m:
        i1 = int(np.clip(np.searchsorted(x_c, x), 1, N - 1)); i0 = i1 - 1
        w = float(np.clip((x - x_c[i0]) / dx, 0.0, 1.0))
        for k, s in enumerate(sp):
            series = (1 - w) * C_all[i0, k] + w * C_all[i1, k]
            aq_pos[s].append([float(v) for v in np.interp(t_obs, sol.t, series)])
        for k, s in enumerate(sorb_names):
            series = (1 - w) * S_all[i0, k] + w * S_all[i1, k]
            so_pos[s].append([float(v) for v in np.interp(t_obs, sol.t, series)])

    # Mass balance over the whole run, in mmol.
    cell_L = dx * area * _L_PER_M3                       # bulk volume per cell, L
    c_fin = Y[: N * n_sp, -1].reshape(N, n_sp)
    s_fin = Y[N * n_sp:, -1].reshape(N, n_so)
    c_init = y0[: N * n_sp].reshape(N, n_sp)
    s_init = y0[N * n_sp:].reshape(N, n_so)

    def column_mass(c_arr, s_arr):
        water = water_factor * c_arr.sum(axis=0) * cell_L
        solid = np.zeros(n_sp)
        solid[sorb_idx] = (1.0 - n_por) * rho * s_arr.sum(axis=0) * cell_L
        return water + solid

    stored_change = column_mass(c_fin, s_fin) - column_mass(c_init, s_init)
    q_L = q * _L_PER_M3
    # Mass entering at the inlet is advective plus dispersive (the same flux the solver uses).
    inflow_c = np.array([_inflow_at(t, params.injection, params.background, sp) for t in sol.t])
    c_cell0 = Y[:n_sp, :].T                          # time x species, inlet cell
    inlet_flux = q_darcy * inflow_c - n_por * D * (c_cell0 - inflow_c) / (dx / 2.0)
    in_mass = _trapezoid(inlet_flux * area * _L_PER_M3, sol.t, axis=0)
    out_mass = _trapezoid(out_all.T * q_L, sol.t, axis=0)
    balance = in_mass - out_mass - stored_change
    ok = np.ones(n_sp, dtype=bool)
    if has_precip:
        ok = kp == 0.0
    scale = np.maximum(np.abs(in_mass), 1e-12)
    rel = np.abs(balance[ok]) / scale[ok]
    mb = float(np.max(rel)) if rel.size else float("nan")
    if has_precip:
        warnings.append("Mass balance is reported only for species without precipitation.")

    return CationExchangeResult(
        observation_times_s=[float(t) for t in t_obs],
        outflow_mmol_l=out_at_obs,
        final_sorbed_mmol_g={s: float(np.mean(s_fin[:, k])) for k, s in enumerate(sorb_names)},
        positions_m=[float(x) for x in params.observation_positions_m],
        aqueous_at_positions_mmol_l=aq_pos if params.observation_positions_m else {},
        sorbed_at_positions_mmol_g=so_pos if params.observation_positions_m else {},
        mass_balance_error=mb,
        pore_volumes_run=float(q * t_end / (area * L * n_por)),
        solver_status="ok",
        warnings=warnings,
    )
