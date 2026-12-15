"""Close the inverse loop: evolving fluid state -> prediction -> misfit -> estimate.

The modelling tools could predict a SIP response and (since sip_misfit) compare
one to a measurement. What was missing was a time axis and anything that turns a
misfit into an updated parameter estimate. This module adds both.

Two things about it are deliberate.

The fluid chemistry comes from measurement, not from a transport model. These
columns have an effluent conductivity record, which is the quantity a transport
model would have been built to predict and the confounder that otherwise
competes with precipitation for every temporal change in chargeability. Using it
directly avoids a reactive-transport stack whose numerical verification would
cost more than the question is worth here.

The estimator reports what the data cannot separate. tau constrains r^2/D_eff
and chargeability constrains Sigma_s/r, so three unknowns are seen through two
combinations and no amount of optimisation recovers them individually. The
singular values of the Jacobian say so, and this reports it rather than
returning one arbitrary member of the family.

Deterministic; no LLM calls.
"""
from __future__ import annotations

import math
import os
import time
from typing import Dict, List, Optional, Sequence

import numpy as np
from scipy.optimize import least_squares

from src.schema import (
    ConstraintUse,
    ConfounderBudget,
    ConfounderBudgetPoint,
    EstimatedParameter,
    FluidStateFromConductivity,
    ObservationTimeline,
    ParameterEstimationResult,
    TimeAxisReconciliation,
    TimelinePoint,
)
from tools.openpnm_tools import (
    estimate_sip_parameters,
    require_positive_calibration,
)
from tools.phreeqc_tools import serialise_engine as _serialised

# Any singular value below this fraction of the largest marks a direction the
# data does not constrain -- a degenerate parameter combination.
# Wall-clock budget for the conductance bisection. The loop is already bounded
# by iteration count; this bounds it in time as well, because a PHREEQC call
# that never returns would otherwise hold the engine lock and stall every other
# tool in the service behind it.
_CONDUCTIVITY_SOLVE_BUDGET_S = float(os.environ.get("PHREEQC_CONDUCTIVITY_BUDGET_S", "30"))

_DEGENERACY_RATIO = 1e-3
# A data-blind direction counts as covered by the constraints when they alone pin
# it to within 50% (1 / sigma_ln at a 50% relative error).
_COVERED = 1.0 / math.sqrt(math.log(1.0 + 0.5 ** 2))

# Largest relative standard error at which a fitted parameter still counts as
# recovered. Exact rank deficiency is rare; what actually happens is a parameter
# whose interval is wider than the parameter, which is non-identifiability with
# a number attached. Same 50% rule the spectrum fitting applies to tau.
_MAX_RELATIVE_PARAMETER_ERROR = 0.5

# Physical bounds. Without them the optimiser walks along a near-degenerate
# direction into pore radii of tens of nanometres and surface diffusivities
# below any measured value -- a better chi2 reached by leaving the physics.
_BOUNDS = {
    "pore_radius_m": (1e-8, 1e-2),
    "surface_diffusivity_m2_s": (1e-13, 1e-7),
    "surface_conductance_s": (1e-13, 1e-6),
    # Width of the pore-size distribution as a fraction of the mean radius.
    "pore_radius_std_fraction": (0.05, 8.0),
}


# ---------------------------------------------------------------------------
# Measured conductivity -> pore-fluid state
# ---------------------------------------------------------------------------

@_serialised
def fluid_state_from_conductivity(
    specific_conductance_us_cm: float,
    temperature_c: float = 20.0,
    composition_mmol_l: Optional[Dict[str, float]] = None,
) -> FluidStateFromConductivity:
    """Solve for the NaCl solution whose conductance PHREEQC puts at this value.

    An effluent conductivity meter gives conductance, while the SIP forward model
    needs conductivity *and* ionic strength. Rather than apply a remembered
    linear correlation between them, this asks the engine already in the stack:
    it brackets and bisects on NaCl concentration until the computed specific
    conductance matches.

    The result is an equivalent, and the schema says so. A water of the same
    conductance with calcium and phosphate in it has a higher ionic strength
    than its NaCl equivalent, so this biases ionic strength low for the real
    effluent -- which biases the Dukhin number high and the predicted
    chargeability with it.

    composition_mmol_l: a known ion recipe (PHREEQC element names, mmol/L, any
    overall scale, e.g. {"Ca": 5, "Zn": 10, "Br": 30}). It must be charge
    balanced within 5 %. The recipe is scaled until PHREEQC's conductance
    matches, which removes the NaCl bias when the major ions are known.
    """
    from tools.phreeqc_tools import _engine, _DATABASE, serialise_engine

    target = float(specific_conductance_us_cm)
    if not math.isfinite(target) or target <= 0:
        raise ValueError(f"specific_conductance_us_cm must be positive, got {target!r}.")

    engine = _engine(_DATABASE)
    if composition_mmol_l is not None:
        recipe = {k: float(v) for k, v in composition_mmol_l.items() if float(v) > 0}
        if not recipe or any(not math.isfinite(v) for v in recipe.values()):
            raise ValueError("composition_mmol_l needs at least one positive, finite concentration.")
        charge = {"Na": 1, "K": 1, "Li": 1, "Ca": 2, "Mg": 2, "Zn": 2, "Sr": 2, "Ba": 2, "Fe": 2, "Mn": 2,
                  "Cl": -1, "Br": -1, "F": -1, "N(5)": -1, "S(6)": -2, "Alkalinity": -1}
        unknown = [k for k in recipe if k not in charge]
        if unknown:
            raise ValueError(f"No charge known for {unknown}; use one of {sorted(charge)}.")
        pos = sum(v * charge[k] for k, v in recipe.items() if charge[k] > 0)
        neg = -sum(v * charge[k] for k, v in recipe.items() if charge[k] < 0)
        if abs(pos - neg) > 0.05 * max(pos, neg):
            raise ValueError(f"composition_mmol_l is not charge balanced: +{pos:.4g} vs -{neg:.4g} meq/L.")
        unit = 1.0 / max(recipe.values())
        recipe = {k: v * unit for k, v in recipe.items()}
    else:
        recipe = {"Na": 1.0, "Cl": 1.0}

    def solution(mmol: float) -> dict:
        return {"units": "mmol/l", "temp": float(temperature_c), "pH": 7.0,
                **{k: v * mmol for k, v in recipe.items()}}

    def conductance(mmol: float) -> float:
        sol = engine.add_solution(solution(mmol))
        value = float(sol.sc)
        sol.forget()
        return value

    deadline = time.monotonic() + _CONDUCTIVITY_SOLVE_BUDGET_S

    def check_budget() -> None:
        if time.monotonic() > deadline:
            raise RuntimeError(
                f"Solving for the NaCl equivalent of {target} uS/cm exceeded "
                f"{_CONDUCTIVITY_SOLVE_BUDGET_S:.0f}s. The iteration count is bounded, so "
                f"this means the engine itself is not returning; raise "
                f"PHREEQC_CONDUCTIVITY_BUDGET_S if the host is simply slow."
            )

    lo, hi = 1e-4, 1.0
    while conductance(hi) < target:
        check_budget()
        hi *= 2.0
        if hi > 1e4:
            raise ValueError(
                f"{target} uS/cm is beyond what a NaCl solution reaches in this "
                f"database; it cannot be expressed as a NaCl equivalent."
            )

    for _ in range(60):                       # hard cap: no unbounded loop
        check_budget()
        mid = math.sqrt(lo * hi)              # geometric bisection, the scale is log
        if conductance(mid) < target:
            lo = mid
        else:
            hi = mid
        if hi / lo < 1.0000001:
            break

    mmol = math.sqrt(lo * hi)
    sol = engine.add_solution(solution(mmol))
    ionic_strength = float(sol.I)
    sol.forget()

    return FluidStateFromConductivity(
        specific_conductance_us_cm=round(target, 4),
        fluid_conductivity_s_m=round(target * 1e-4, 10),
        ionic_strength_mol_l=round(ionic_strength, 8),
        equivalent_nacl_mmol_L=round(mmol, 6) if composition_mmol_l is None else None,
        composition_mmol_l=None if composition_mmol_l is None else {k: round(v * mmol, 6) for k, v in recipe.items()},
        source="phreeqc_nacl_equivalent" if composition_mmol_l is None else "phreeqc_composition_scaled",
    )


# ---------------------------------------------------------------------------
# The observation timeline
# ---------------------------------------------------------------------------

def build_observation_timeline(
    column: str,
    stage_labels: Sequence[str],
    stage_time_days: Sequence[float],
    observed_tau_s: Sequence[Optional[float]],
    observed_tau_s_std: Sequence[Optional[float]],
    tau_identifiable: Sequence[bool],
    sigma_real_us_cm: Sequence[Optional[float]],
    observed_chargeability: Optional[Sequence[Optional[float]]] = None,
    observed_chargeability_std: Optional[Sequence[Optional[float]]] = None,
    tau_s_reproducibility: Optional[float] = None,
    chargeability_reproducibility: Optional[float] = None,
    effluent_pore_volumes: Optional[Sequence[float]] = None,
    effluent_conductivity_us_cm: Optional[Sequence[float]] = None,
    pore_volumes_per_day: Optional[float] = None,
    pore_volumes_at_day_zero: float = 0.0,
    temperature_c: float = 20.0,
    observed_c: Optional[Sequence[Optional[float]]] = None,
    observed_c_std: Optional[Sequence[Optional[float]]] = None,
    effluent_matching: str = "nearest",
    stage_fluid_conductivity_us_cm: Optional[Sequence[Optional[float]]] = None,
    stage_fluid_source: str = "supplied_per_stage",
) -> ObservationTimeline:
    """Put SIP observations and effluent chemistry on one axis.

    The two records arrive on different axes -- SIP stages are in days, effluent
    samples in pore volumes -- and nothing in either file relates them. Rather
    than guess a flow rate, this requires `pore_volumes_per_day` before it will
    join them, and without it returns a timeline whose points carry SIP only and
    say so. That is the honest outcome: the fluid-conductivity confounder cannot
    be subtracted from a SIP series that has not been aligned to it.
    """
    n = len(stage_labels)
    for name, seq in (
        ("stage_time_days", stage_time_days),
        ("observed_tau_s", observed_tau_s),
        ("observed_tau_s_std", observed_tau_s_std),
        ("tau_identifiable", tau_identifiable),
        ("sigma_real_us_cm", sigma_real_us_cm),
    ):
        if len(seq) != n:
            raise ValueError(f"{name} has {len(seq)} entries but there are {n} stages.")

    have_effluent = (
        effluent_pore_volumes is not None and effluent_conductivity_us_cm is not None
    )
    if have_effluent and len(effluent_pore_volumes) != len(effluent_conductivity_us_cm):
        raise ValueError("effluent pore volumes and conductivities differ in length.")

    limitations: List[str] = []
    if not have_effluent:
        axis_note = "No effluent record supplied; points carry SIP observations only."
    elif pore_volumes_per_day is None:
        axis_note = (
            "An effluent record was supplied but no pore_volumes_per_day, so the SIP "
            "stages (days) and the effluent samples (pore volumes) could not be put on "
            "one axis. No fluid chemistry was attached to any point."
        )
        limitations.append(
            "The fluid-conductivity confounder is unresolved: without the flow rate "
            "that converts days to pore volumes, a measured effluent conductivity "
            "cannot be matched to the SIP stage it belongs with. This is the single "
            "input that would let precipitation be separated from a saltier pore "
            "fluid, and neither digitized file carries it."
        )
    else:
        if pore_volumes_per_day <= 0:
            raise ValueError(
                f"pore_volumes_per_day must be positive, got {pore_volumes_per_day!r}."
            )
        axis_note = (
            f"SIP stages mapped to pore volumes as PV = {pore_volumes_at_day_zero:g} + "
            f"{pore_volumes_per_day:g} x day, then matched to the nearest effluent "
            f"sample. This mapping is a supplied assumption, not a measurement."
        )
        limitations.append(
            "Stages outside the span of the effluent record carry no fluid chemistry. "
            "A pre-amendment baseline usually falls here, so the baseline is normally "
            "the point the confounder cannot be removed from."
        )
        limitations.append(
            "Effluent conductivity is the conductivity of water that has left the "
            "column, taken as the pore fluid at that time. It cannot represent a "
            "gradient along the column, which is what an injected amendment creates."
        )

    if stage_fluid_conductivity_us_cm is not None:
        axis_note = (
            f"Fluid state supplied per stage ({stage_fluid_source}); no day-to-pore-volume "
            f"mapping was used. Use this when the protocol, not a constant flow rate, says "
            f"which water each stage saw (static periods, injections, flushes)."
        )
        limitations = [
            "Per-stage fluid values are only as good as the rule that assigned them; "
            "state that rule when reporting.",
        ]
    pv_array = np.asarray(effluent_pore_volumes, dtype=float) if have_effluent else None
    charge = observed_chargeability or [None] * n
    charge_std = observed_chargeability_std or [None] * n
    if stage_fluid_conductivity_us_cm is not None:
        if len(stage_fluid_conductivity_us_cm) != n:
            raise ValueError(f"stage_fluid_conductivity_us_cm needs {n} entries, one per stage.")
        if pore_volumes_per_day is not None:
            raise ValueError(
                "Give either stage_fluid_conductivity_us_cm or an effluent mapping "
                "(pore_volumes_per_day), not both: each claims to say which water "
                "belongs to which stage."
            )
    widths = observed_c or [None] * n
    widths_std = observed_c_std or [None] * n
    if len(widths) != n or len(widths_std) != n:
        raise ValueError(f"observed_c and observed_c_std need {n} entries, one per stage.")
    if effluent_matching not in ("nearest", "interpolate"):
        raise ValueError("effluent_matching must be 'nearest' or 'interpolate'.")
    if have_effluent:
        order = np.argsort(np.asarray(effluent_pore_volumes, dtype=float))
        ec_sorted = np.asarray(effluent_conductivity_us_cm, dtype=float)[order]
        pv_sorted = np.asarray(effluent_pore_volumes, dtype=float)[order]

    points: List[TimelinePoint] = []
    for i in range(n):
        notes: List[str] = []
        pv = None
        sigma_w = ionic = None
        source = "unspecified"

        if stage_fluid_conductivity_us_cm is not None:
            # The protocol, not a flow mapping, says which water this stage saw:
            # a static period, a known injectate, a recipe, a bulk-derived value.
            value = stage_fluid_conductivity_us_cm[i]
            if value is None:
                notes.append("No fluid state supplied for this stage.")
            else:
                if value <= 0:
                    raise ValueError(f"Stage {stage_labels[i]}: fluid conductivity must be positive.")
                state = fluid_state_from_conductivity(float(value), temperature_c=temperature_c)
                sigma_w = state.fluid_conductivity_s_m
                ionic = state.ionic_strength_mol_l
                source = stage_fluid_source
                notes.append(f"Fluid state supplied per stage ({value:.0f} uS/cm, {stage_fluid_source}).")
        elif have_effluent and pore_volumes_per_day is not None:
            pv = pore_volumes_at_day_zero + pore_volumes_per_day * float(stage_time_days[i])
            j = int(np.argmin(np.abs(pv_array - pv)))
            nearest_pv = float(pv_array[j])
            record_lo, record_hi = float(pv_array.min()), float(pv_array.max())
            if pv < record_lo or pv > record_hi:
                # Outside the effluent record is extrapolation, not interpolation,
                # and proximity does not rescue it. The pre-amendment stage is the
                # case that matters: it precedes the record entirely, so the
                # nearest sample is the injection peak -- the saltiest water of
                # the whole experiment -- when the pre-amendment pore fluid was
                # the freshest. Attaching it would invert the confounder exactly
                # where the baseline is taken from.
                notes.append(
                    f"This stage is at {pv:.2f} PV, outside the effluent record "
                    f"({record_lo:.2f}-{record_hi:.2f} PV). No measured fluid state "
                    f"applies to it, so none was attached."
                )
            elif abs(nearest_pv - pv) > 0.5:
                notes.append(
                    f"Nearest effluent sample is at {nearest_pv:.2f} PV against this "
                    f"stage's {pv:.2f} PV; too far apart to attach, left unset."
                )
            else:
                if effluent_matching == "interpolate":
                    # Log-linear between the two samples that bracket the stage.
                    # A noisy record makes the nearest sample a lottery between
                    # neighbours that can differ by 3x; interpolation is less so.
                    ec = float(np.exp(np.interp(pv, pv_sorted, np.log(ec_sorted))))
                    where = f"interpolated at {pv:.2f} PV"
                else:
                    ec = float(effluent_conductivity_us_cm[j])
                    where = f"the effluent sample at {nearest_pv:.2f} PV"
                state = fluid_state_from_conductivity(ec, temperature_c=temperature_c)
                sigma_w = state.fluid_conductivity_s_m
                ionic = state.ionic_strength_mol_l
                source = "measured_effluent_phreeqc_equivalent"
                notes.append(
                    f"Fluid state from {where} "
                    f"({state.specific_conductance_us_cm:.0f} uS/cm)."
                )

        if not tau_identifiable[i]:
            notes.append(
                "tau is not resolved by this spectrum and is excluded from fitting."
            )

        points.append(TimelinePoint(
            label=str(stage_labels[i]),
            time_days=float(stage_time_days[i]),
            pore_volumes=pv,
            fluid_conductivity_s_m=sigma_w,
            ionic_strength_mol_l=ionic,
            fluid_chemistry_source=source,
            observed_tau_s=observed_tau_s[i],
            observed_tau_s_std=observed_tau_s_std[i],
            tau_is_identifiable=bool(tau_identifiable[i]),
            observed_chargeability=charge[i],
            observed_chargeability_std=charge_std[i],
            tau_s_reproducibility=tau_s_reproducibility,
            chargeability_reproducibility=chargeability_reproducibility,
            observed_c=widths[i],
            observed_c_std=widths_std[i],
            sigma_real_us_cm=sigma_real_us_cm[i],
            notes=notes,
        ))

    n_fluid = sum(1 for p in points if p.fluid_conductivity_s_m is not None)
    n_tau = sum(1 for p in points if p.tau_is_identifiable)
    if n_tau == 0:
        limitations.append(
            "No timepoint has an identifiable tau, so nothing here constrains pore "
            "geometry or the surface diffusivity."
        )

    return ObservationTimeline(
        column=column,
        points=points,
        n_points=n,
        n_with_fluid_chemistry=n_fluid,
        n_with_identifiable_tau=n_tau,
        time_axis_note=axis_note,
        limitations=limitations,
    )


# ---------------------------------------------------------------------------
# Parameter estimation
# ---------------------------------------------------------------------------

def _collect_constraints(names, *pairs) -> Dict[int, tuple]:
    """index -> (value, sigma in ln units) for each measured parameter supplied."""
    out: Dict[int, tuple] = {}
    for i, (value, std) in enumerate(pairs):
        if value is None and std is None:
            continue
        if value is None or std is None:
            raise ValueError(
                f"measured {names[i]} needs both a value and its 1-sigma; a measurement "
                f"without an uncertainty cannot be weighted against the SIP data."
            )
        if value <= 0 or std <= 0:
            raise ValueError(f"measured {names[i]} and its std must be positive, got {value}, {std}.")
        # Lognormal width matching the stated relative error.
        out[i] = (float(value), math.sqrt(math.log(1.0 + (std / value) ** 2)))
    return out


def _describe_constraints(names, measured, values, stds, units) -> List[ConstraintUse]:
    uses = []
    for i, (value, sigma_ln) in measured.items():
        fitted, fitted_std = values[i], stds[i]
        pull = (math.log(fitted) - math.log(value)) / sigma_ln
        measured_std = value * math.sqrt(math.exp(sigma_ln ** 2) - 1.0)
        narrowed = (measured_std / fitted_std) if fitted_std else None
        if abs(pull) > 2.0:
            note = (
                f"{names[i]}: the SIP data pulls it {pull:+.1f} sigma from the measured "
                f"{value:.3g} {units[i]}. Either the measurement is not the length or "
                f"surface the relaxation responds to, or the forward model is wrong here."
            )
        elif narrowed is not None and narrowed < 1.2:
            note = (
                f"{names[i]} = {fitted:.3g} {units[i]} is essentially the measurement "
                f"echoed back (narrowed only {narrowed:.2f}x); the SIP data adds little."
            )
        else:
            note = (
                f"{names[i]}: measured {value:.3g}, fitted {fitted:.3g} {units[i]}"
                + (f", narrowed {narrowed:.1f}x by the SIP data." if narrowed else ".")
            )
        uses.append(ConstraintUse(
            parameter=names[i], measured=value, measured_std=measured_std,
            fitted=fitted, fitted_std=fitted_std, pull_sigma=round(pull, 3),
            narrowed_by=round(narrowed, 3) if narrowed else None, note=note,
        ))
    return uses


def estimate_forward_parameters(
    timeline: ObservationTimeline,
    initial_pore_radius_m: float = 1e-5,
    initial_surface_diffusivity_m2_s: float = 1.3e-9,
    initial_surface_conductance_s: float = 5e-9,
    porosity: float = 0.35,
    pore_radius_std_fraction: float = 0.3,
    hold_pore_radius: bool = False,
    hold_surface_diffusivity: bool = False,
    hold_surface_conductance: bool = False,
    fit_distribution_width: bool = False,
    measured_pore_radius_m: Optional[float] = None,
    measured_pore_radius_std_m: Optional[float] = None,
    measured_surface_conductance_s: Optional[float] = None,
    measured_surface_conductance_std_s: Optional[float] = None,
    measured_surface_diffusivity_m2_s: Optional[float] = None,
    measured_surface_diffusivity_std_m2_s: Optional[float] = None,
) -> ParameterEstimationResult:
    """Fit pore radius, surface diffusivity and surface conductance to a timeline.

    `measured_*` (value and 1-sigma together) enter an independently measured
    parameter as a weighted constraint rather than a held value: a pore radius
    from XCT (see modeling_pore_size_constraint), a surface conductance from BET
    or CEC, a diffusivity from the literature. One measured parameter breaks the
    r^2/D_eff and Sigma_s/r degeneracy, so the other two become recoverable
    without holding anything. The result reports how far the SIP data pulled
    each constrained value and how much it narrowed it -- a fitted value that
    only echoes its measurement says so.

    Residuals are in units of each observation's own standard error, the same
    currency sip_misfit uses, so tau and chargeability are comparable in one
    objective despite their different magnitudes.

    The answer this returns on real data is usually a degeneracy rather than
    three numbers, and that is the useful part. tau depends on r and D_eff only
    through r^2/D_eff; chargeability depends on Sigma_s and r only through their
    ratio. Fitting all three to tau and chargeability therefore has a
    one-parameter family of exact solutions, which shows up as a near-zero
    singular value of the Jacobian and is reported as such.

    The `hold_*` flags pin a parameter at its initial value and fit the rest,
    which is how that degeneracy gets broken: with two observables only two
    quantities can be recovered, so the third has to come from somewhere other
    than this data. The usual choice is `hold_surface_diffusivity`, because
    D_eff is the least free of the three -- surface ion diffusion is bounded by
    the bulk ionic diffusivity, around 1.3e-09 m^2/s for Na+ and Cl- -- while
    pore radius and surface conductance are properties of the particular packing
    and mineral surface and have no comparable prior. Holding one is an
    assumption, and the result records which was held so a reader can see the
    recovered values depend on it.
    """
    require_positive_calibration(
        initial_pore_radius_m=initial_pore_radius_m,
        initial_surface_diffusivity_m2_s=initial_surface_diffusivity_m2_s,
        initial_surface_conductance_s=initial_surface_conductance_s,
    )

    usable = [
        p for p in timeline.points
        if p.fluid_conductivity_s_m is not None and p.ionic_strength_mol_l is not None
    ]
    if not usable:
        # Say what arrived. A live agent rebuilt the nested timeline by hand, lost
        # the fluid fields, read "supply pore_volumes_per_day" -- which it had --
        # and resent the same thing twenty times.
        n_pv = sum(p.pore_volumes is not None for p in timeline.points)
        raise ValueError(
            f"No timepoint carries fluid chemistry: received {len(timeline.points)} "
            f"point(s), {n_pv} with pore_volumes, 0 with both fluid_conductivity_s_m "
            f"and ionic_strength_mol_l. If the timeline you built showed "
            f"n_with_fluid_chemistry > 0, those fields were lost re-sending it -- call "
            f"modeling_fit_forward_to_stages with the same arguments you gave "
            f"modeling_build_observation_timeline instead. If it showed 0, every stage "
            f"lies outside the effluent record or pore_volumes_per_day was not given."
        )

    names_in_order = [
        "pore_radius_m", "surface_diffusivity_m2_s", "surface_conductance_s",
        "pore_radius_std_fraction",
    ]
    measured = _collect_constraints(
        names_in_order,
        (measured_pore_radius_m, measured_pore_radius_std_m),
        (measured_surface_diffusivity_m2_s, measured_surface_diffusivity_std_m2_s),
        (measured_surface_conductance_s, measured_surface_conductance_std_s),
        (None, None),
    )
    held = {
        "pore_radius_m": hold_pore_radius,
        "surface_diffusivity_m2_s": hold_surface_diffusivity,
        "surface_conductance_s": hold_surface_conductance,
        # The distribution width is fixed at pore_radius_std_fraction unless the
        # spectral width (Cole-Cole c) is supplied and asked to constrain it.
        "pore_radius_std_fraction": not fit_distribution_width,
    }
    n_width_obs = sum(1 for p in usable if p.observed_c is not None and p.observed_c_std)
    if fit_distribution_width and n_width_obs == 0:
        raise ValueError(
            "fit_distribution_width needs a measured Cole-Cole c with its standard error "
            "on at least one usable timepoint (observed_c / observed_c_std); without "
            "them nothing constrains the width."
        )
    if all(held[n] for n in names_in_order[:3]):
        raise ValueError(
            "All three parameters are held, so there is nothing to fit. Release at "
            "least one, or use compare_sip_prediction_to_observation to score a "
            "fixed calibration."
        )
    for i, (value, _sigma_ln) in measured.items():
        if held[names_in_order[i]]:
            raise ValueError(
                f"{names_in_order[i]} is both held and measured. Holding pins it at the "
                f"initial value; a measurement constrains it within its uncertainty. "
                f"Pass one or the other."
            )
    initial = [initial_pore_radius_m, initial_surface_diffusivity_m2_s,
               initial_surface_conductance_s, pore_radius_std_fraction]
    for i, (value, _sigma_ln) in measured.items():
        initial[i] = value  # start from the measurement, not a generic default
    # Start inside the physical bounds: a parameter the data never touches keeps
    # its starting value, and that value must at least be physical.
    initial = [min(max(v, _BOUNDS[n][0]), _BOUNDS[n][1]) for v, n in zip(initial, names_in_order)]
    x0_full = np.log(initial)
    free_index = [i for i, n in enumerate(names_in_order) if not held[n]]

    def expand(free_log: np.ndarray) -> np.ndarray:
        full = np.array(x0_full, dtype=float)
        for slot, i in enumerate(free_index):
            full[i] = free_log[slot]
        return full

    def residuals(free_log: np.ndarray) -> np.ndarray:
        radius, d_eff, sigma_s, spread = np.exp(expand(free_log))
        out: List[float] = []
        for p in usable:
            est = estimate_sip_parameters(
                mean_pore_radius_m=radius,
                std_pore_radius_m=radius * spread,
                fluid_conductivity_sm=p.fluid_conductivity_s_m,
                ionic_strength_mol_l=p.ionic_strength_mol_l,
                surface_conductance_s=sigma_s,
                porosity=porosity,
                surface_diffusivity_m2_s=d_eff,
            )
            # Between-run scatter first: one parameter set predicts one value for
            # every point, so the spread of the series is what it has to match.
            tau_sigma = p.tau_s_reproducibility or p.observed_tau_s_std
            m_sigma = p.chargeability_reproducibility or p.observed_chargeability_std
            if p.tau_is_identifiable and p.observed_tau_s and tau_sigma:
                # Compare in log tau: tau spans decades, so an absolute residual
                # would let one slow point dominate the whole fit.
                sigma_log = tau_sigma / (p.observed_tau_s * math.log(10.0))
                out.append(
                    (math.log10(est.tau_peak_s) - math.log10(p.observed_tau_s)) / sigma_log
                )
            if p.observed_chargeability is not None and m_sigma:
                out.append(
                    (est.chargeability_mean - p.observed_chargeability) / m_sigma
                )
            if fit_distribution_width and p.observed_c is not None and p.observed_c_std:
                out.append((est.c_exponent - p.observed_c) / p.observed_c_std)
        return np.asarray(out, dtype=float)

    def constraint_rows(free_log: np.ndarray) -> np.ndarray:
        full = expand(free_log)
        return np.asarray(
            [(full[i] - math.log(value)) / sigma_ln for i, (value, sigma_ln) in measured.items()],
            dtype=float,
        )

    def all_rows(free_log: np.ndarray) -> np.ndarray:
        return np.concatenate([residuals(free_log), constraint_rows(free_log)])

    n_data = residuals(x0_full[free_index]).size
    n_con = len(measured)
    n_res = n_data + n_con
    if n_data == 0:
        raise ValueError(
            "No residuals: every usable timepoint lacks both an identifiable tau "
            "with an uncertainty and a chargeability with one. Supply either the "
            "per-run standard errors or, better, the between-run scatter from "
            "characterization__series_reproducibility."
        )

    # A parameter that moves no residual at all -- D_eff when no tau is resolved,
    # since chargeability does not depend on it -- is left where it started. A
    # bounded trust-region solver otherwise drifts it along its flat column and
    # reports an arbitrary value as fitted.
    inert: List[str] = []
    probe = x0_full[free_index]
    base_rows = all_rows(probe)
    for slot, i in enumerate(list(free_index)):
        bumped = probe.copy()
        bumped[slot] += 1e-3
        if np.array_equal(all_rows(bumped), base_rows):
            inert.append(names_in_order[i])
    if inert:
        free_index = [i for i in free_index if names_in_order[i] not in inert]
        if not free_index:
            raise ValueError("No free parameter affects any residual; there is nothing to fit.")

    lower = np.log([_BOUNDS[names_in_order[i]][0] for i in free_index])
    upper = np.log([_BOUNDS[names_in_order[i]][1] for i in free_index])
    x0 = np.clip(x0_full[free_index], lower + 1e-9, upper - 1e-9)
    # An explicit finite-difference step. The forward model rounds its outputs to
    # 8 significant digits and reads tau and c off an inner fit; the default step
    # (~1.5e-8 relative) is the same size as that rounding, so derivatives along
    # a flat direction came out as noise -- which hid the exact r^2/D_eff and
    # Sigma_s/r degeneracies from the SVD and reported 0.05% errors on
    # parameters the data cannot determine at all.
    result = least_squares(all_rows, x0=x0, bounds=(lower, upper), max_nfev=2000,
                           diff_step=1e-5)
    radius, d_eff, sigma_s, spread = np.exp(expand(result.x))
    chi_square = float(result.fun @ result.fun)
    data_chi = float(result.fun[:n_data] @ result.fun[:n_data])
    con_chi = float(result.fun[n_data:] @ result.fun[n_data:])
    n_free = len(free_index)
    dof = n_res - n_free
    reduced = chi_square / dof if dof > 0 else None

    # Identifiability, in log parameters. Directions are found on the DATA rows
    # alone -- what the SIP observations cannot see -- and then checked against
    # the constraint rows: a measured parameter covers a direction the data
    # misses even when precise data rows dwarf it in the full Jacobian, which a
    # ratio test on the full Jacobian wrongly reported as degenerate.
    jac = np.asarray(result.jac, dtype=float)
    jac_data, jac_con = jac[:n_data], jac[n_data:]
    _, singular, vt = np.linalg.svd(jac_data, full_matrices=False)
    names = names_in_order
    degenerate: List[str] = []
    determined = [True] * 4
    for i, n in enumerate(names):
        if held[n] or n in inert:
            # A held parameter was not recovered from this data; it was supplied.
            # An inert one was never touched by it.
            determined[i] = False
    for n in inert:
        degenerate.append(
            f"{n} affects no residual in this data (e.g. D_eff when no tau is resolved) "
            f"and was left at its starting value, not fitted"
        )
    uncovered = 0
    if singular.size:
        blind = [vt[k] for k, sv in enumerate(singular) if sv <= singular[0] * _DEGENERACY_RATIO]
        # Rank-deficient data (fewer rows than free parameters) leaves directions
        # with no singular value at all; those are blind too.
        if singular.size < n_free:
            _, _, vt_full = np.linalg.svd(jac_data, full_matrices=True)
            blind += [vt_full[k] for k in range(singular.size, n_free)]
        for direction in blind:
            covered = jac_con.size and float(np.linalg.norm(jac_con @ direction)) >= _COVERED
            terms = " , ".join(
                f"{names[free_index[j]]}^{direction[j]:+.2f}"
                for j in range(len(free_index)) if abs(direction[j]) > 0.1
            )
            if covered:
                degenerate.append(
                    f"the SIP data alone does not move along [{terms}]; the independent "
                    f"measurement determines it"
                )
                continue
            uncovered += 1
            degenerate.append(
                f"the data does not move along [{terms}] and no measurement constrains it"
            )
            for j in range(len(free_index)):
                if abs(direction[j]) > 0.3:
                    determined[free_index[j]] = False

    units = ["m", "m^2/s", "S", "fraction of radius"]
    stds: List[Optional[float]] = [None, None, None, None]
    if dof > 0 and uncovered == 0:
        fisher = jac.T @ jac
        try:
            covariance = np.linalg.inv(fisher)
        except np.linalg.LinAlgError:
            covariance = None
        if covariance is not None:
            # Residuals are already in units of their stated errors, so the
            # covariance is in parameter units as it stands. Inflate it when the
            # fit is worse than those errors allow; never shrink it when the fit
            # is better -- that used to drive the error to zero on a near-exact
            # fit, which is when it is least believable.
            variance = np.diag(covariance) * max(1.0, chi_square / dof)
            if np.all(np.isfinite(variance)) and np.all(variance >= 0):
                # log-parameter sigma -> absolute: sigma_x = x * sigma_log(x)
                full_values = [radius, d_eff, sigma_s, spread]
                for j, i in enumerate(free_index):
                    stds[i] = float(full_values[i] * math.sqrt(variance[j]))

    values = [float(radius), float(d_eff), float(sigma_s), float(spread)]
    parameters = []
    # The width is reported only when it was fitted; otherwise it is an input.
    for i in range(4 if fit_distribution_width else 3):
        std = stds[i]
        # A parameter counts as recovered only if its own interval is narrower
        # than itself. An exactly degenerate direction is the rare case; the
        # usual one is an interval twice the value, which is the same statement
        # with a number in front of it.
        relative = (std / values[i]) if (std is not None and values[i] > 0) else None
        recovered = (
            determined[i]
            and relative is not None
            and relative <= _MAX_RELATIVE_PARAMETER_ERROR
        )
        lo, hi = _BOUNDS[names[i]]
        at_bound = (not held[names[i]]) and (values[i] <= lo * 1.01 or values[i] >= hi * 0.99)
        if at_bound:
            recovered = False
        parameters.append(EstimatedParameter(
            name=names[i], value=values[i], std=std, units=units[i],
            identifiable=bool(recovered) and not held[names[i]],
        ))
        if at_bound:
            degenerate.append(
                f"{names[i]} ran to its physical bound ({values[i]:.3g} {units[i]}); "
                f"the data pushes it past what the model should allow"
            )
        elif relative is not None and relative > _MAX_RELATIVE_PARAMETER_ERROR:
            degenerate.append(
                f"{names[i]} = {values[i]:.4g} +/- {std:.3g} {units[i]} "
                f"({relative * 100:.0f}% of the value): not recovered"
            )

    n_tau = sum(1 for p in usable if p.tau_is_identifiable
                and (p.tau_s_reproducibility or p.observed_tau_s_std))
    n_m = sum(1 for p in usable if p.chargeability_reproducibility or p.observed_chargeability_std)
    n_within_only = sum(
        1 for p in usable
        if (p.observed_chargeability_std and not p.chargeability_reproducibility)
        or (p.observed_tau_s_std and not p.tau_s_reproducibility)
    )
    for name, is_held in held.items():
        if is_held and name != "pore_radius_std_fraction":
            degenerate.append(
                f"{name} was held at its supplied value and not fitted; every other "
                f"recovered value is conditional on it"
            )

    constraint_uses = _describe_constraints(
        names_in_order, measured, values, stds, units
    )

    width_note = ""
    if fit_distribution_width:
        widest = _BOUNDS["pore_radius_std_fraction"][1]
        too_broad = []
        for p in usable:
            if p.observed_c is None or not p.observed_c_std:
                continue
            floor = estimate_sip_parameters(
                mean_pore_radius_m=radius, std_pore_radius_m=radius * widest,
                fluid_conductivity_sm=p.fluid_conductivity_s_m,
                ionic_strength_mol_l=p.ionic_strength_mol_l,
                surface_conductance_s=sigma_s, porosity=porosity,
                surface_diffusivity_m2_s=d_eff,
            ).c_exponent
            if p.observed_c + 2 * p.observed_c_std < floor:
                too_broad.append(f"{p.label} (c = {p.observed_c:.2f}; model floor {floor:.2f})")
        if too_broad:
            width_note = (
                f" Measured spectra at {', '.join(too_broad)} are broader than any single "
                f"lognormal pore population in this model can produce, however wide. The "
                f"width cannot be fitted there: either more than one polarization mechanism "
                f"contributes, or the relaxation is not set by pore size alone."
            )

    misfit_note = ""
    if n_res < n_free:
        misfit_note = (
            f" There are {n_res} residuals against {n_free} parameters, so the system is "
            f"underdetermined: a fit that reproduces the data exactly is guaranteed "
            f"and says nothing. chi2 near zero here is arithmetic, not agreement."
        )
    elif reduced is not None and reduced > 3.0:
        misfit_note = (
            f" Reduced chi2 is {reduced:.1f}, far above 1, so the model does not "
            f"reproduce these observations within their stated uncertainties at any "
            f"calibration -- the fitted values are the least-bad point of a model "
            f"that does not fit, and should not be read as recovered properties."
        )

    if degenerate:
        interpretation = (
            f"Fitted to {n_res} residuals from {len(usable)} timepoints "
            f"({n_tau} with a usable tau, {n_m} with a chargeability), chi2 = "
            f"{chi_square:.2f}. {len(degenerate)} parameter direction(s) are not "
            f"constrained by this data: the fit reproduces the observations but the "
            f"individual values are one member of a family, not a recovered answer."
            + misfit_note
        )
    else:
        interpretation = (
            f"Fitted to {n_res} residuals from {len(usable)} timepoints "
            f"({n_tau} with a usable tau, {n_m} with a chargeability), chi2 = "
            f"{chi_square:.2f}"
            + (f", reduced chi2 = {reduced:.2f}" if reduced is not None else "")
            + ". All three parameters moved the residuals independently."
            + misfit_note
        )

    limitations = []
    if n_within_only:
        limitations.append(
            f"{n_within_only} point(s) were weighted by a single fit's standard error "
            f"because no between-run scatter was supplied. That error describes one "
            f"spectrum, not how repeatable the series is, and on these columns it runs "
            f"3 to 24 times too small -- so chi2 here is inflated by roughly its square. "
            f"Supply reproducibility from characterization__series_reproducibility."
        )
    if n_res <= n_free:
        limitations.append(
            f"Only {n_res} residuals were available. With {n_free} free parameter(s) this "
            f"constrains nothing, whatever chi2 comes back."
        )
    limitations += [
        "These are forward-model calibration constants, not chemistry. A good fit "
        "says the petrophysical model can reproduce the observations under some "
        "calibration; it does not establish that any mineral precipitated.",
        "Residuals use each observation's own standard error only. Error in the "
        "digitized values, in the pore-volume mapping and in the NaCl-equivalent "
        "ionic strength is not propagated, so the intervals here are optimistic.",
    ]
    limitations.extend(timeline.limitations)

    return ParameterEstimationResult(
        parameters=parameters,
        chi_square=round(chi_square, 6),
        reduced_chi_square=round(reduced, 6) if reduced is not None else None,
        n_residuals=n_res,
        n_parameters=n_free,
        converged=bool(result.success),
        degenerate_combinations=degenerate,
        data_chi_square=round(data_chi, 6),
        constraint_chi_square=round(con_chi, 6) if n_con else None,
        constraints=constraint_uses,
        interpretation=interpretation + width_note + "".join(" " + c.note for c in constraint_uses),
        limitations=limitations,
    )


# ---------------------------------------------------------------------------
# Reconciling two axes, and removing the fluid confounder
# ---------------------------------------------------------------------------

def reconcile_time_axis(
    stage_time_days: Sequence[float],
    stage_bulk_conductivity_us_cm: Sequence[float],
    effluent_pore_volumes: Sequence[float],
    effluent_conductivity_us_cm: Sequence[float],
) -> "TimeAxisReconciliation":
    """Recover pore volumes per day by matching a bulk decay to an effluent decay.

    SIP stages are usually labelled in days and effluent samples in pore volumes,
    with nothing in either record relating them. When both carry a conductivity
    that decays through the same flush, the offset and rate that align them can
    be fitted, along with the formation factor between pore-fluid and bulk
    conductivity.

    The result is an inference about two curves, never a flow measurement, and it
    says so: `is_a_measurement` is always False and the scatter of the match is
    reported so everything derived through the mapping can inherit it. A flow
    rate from the experiment's own record should always be preferred.
    """
    days = np.asarray(stage_time_days, dtype=float)
    bulk = np.asarray(stage_bulk_conductivity_us_cm, dtype=float)
    pv = np.asarray(effluent_pore_volumes, dtype=float)
    ec = np.asarray(effluent_conductivity_us_cm, dtype=float)

    if days.shape != bulk.shape:
        raise ValueError(
            f"stage days and bulk conductivities differ in length: {days.shape} vs {bulk.shape}."
        )
    if pv.shape != ec.shape:
        raise ValueError(
            f"effluent pore volumes and conductivities differ in length: {pv.shape} vs {ec.shape}."
        )
    if days.size < 3:
        raise ValueError(
            f"need at least 3 stages to fit a 3-parameter alignment, got {days.size}."
        )
    if pv.size < 2:
        raise ValueError("need at least 2 effluent samples to interpolate between.")
    if np.any(bulk <= 0) or np.any(ec <= 0):
        raise ValueError("conductivities must be positive; the match is fitted in log space.")

    order = np.argsort(pv)
    pv, ec = pv[order], ec[order]

    def residuals(theta):
        pv_per_day, pv0, log_f = theta
        predicted = np.interp(pv0 + pv_per_day * days, pv, ec) / np.exp(log_f)
        return np.log(predicted) - np.log(bulk)

    # Multi-start. This objective has several local minima -- a faster flush
    # with a smaller offset fits nearly as well as a slower one with a larger
    # offset -- so a single start returns whichever basin the initial guess fell
    # into. Two runs from different guesses gave +/-34% and +/-47% alignments
    # with different formation factors, which is not a tolerance, it is a
    # different answer. Sweep the plausible range and keep the best.
    lower = [1e-4, 0.0, math.log(1.5)]
    upper = [10.0, float(pv.max()), math.log(100.0)]
    span = float(pv.max() - pv.min()) or 1.0
    starts = [
        [rate, offset, math.log(f)]
        for rate in (span / max(days.max(), 1.0) * k for k in (0.3, 0.6, 1.0, 1.6))
        for offset in (0.0, float(pv.min()) * 0.5, float(pv.min()), float(pv.min()) * 1.2)
        for f in (3.0, 9.0, 25.0)
    ]
    result = None
    for guess in starts:
        clipped = [min(max(g, lo), hi) for g, lo, hi in zip(guess, lower, upper)]
        try:
            candidate = least_squares(
                residuals, x0=clipped, bounds=(lower, upper), max_nfev=5000
            )
        except ValueError:
            continue
        if result is None or candidate.cost < result.cost:
            result = candidate
    if result is None:
        raise ValueError("No starting point produced a usable alignment.")
    pv_per_day, pv0, log_f = result.x
    formation_factor = float(math.exp(log_f))
    rms = float(np.sqrt(np.mean(result.fun ** 2)))
    scatter_pct = float((math.exp(rms) - 1.0) * 100.0)

    limitations = [
        "Inferred by matching the shape of two curves, not read from a flow record. "
        "Every pore volume assigned to a SIP stage through it carries the scatter "
        "above, and so does anything fitted to the fluid chemistry it attaches.",
        "It assumes the bulk and effluent conductivities track each other through a "
        "single formation factor, which fails if the column develops a gradient or "
        "if surface conduction contributes materially to the bulk value.",
    ]
    if not (2.0 <= formation_factor <= 15.0):
        limitations.append(
            f"The implied formation factor is {formation_factor:.2f}, outside the range "
            f"granular material usually shows (about 2-15). Treat the alignment as "
            f"unreliable rather than merely uncertain."
        )

    return TimeAxisReconciliation(
        pore_volumes_per_day=round(float(pv_per_day), 6),
        pore_volumes_at_day_zero=round(float(pv0), 6),
        formation_factor=round(formation_factor, 4),
        rms_log_residual=round(rms, 4),
        relative_scatter_pct=round(scatter_pct, 1),
        n_points_matched=int(days.size),
        n_starting_points=len(starts),
        converged=bool(result.success),
        is_a_measurement=False,
        interpretation=(
            f"PV = {pv0:.3f} + {pv_per_day:.4f} x day aligns the two records, implying a "
            f"formation factor of {formation_factor:.2f} and matching {days.size} stages "
            f"to about +/-{scatter_pct:.0f}%. This is an inference from curve shape; a "
            f"recorded flow rate should replace it wherever one exists."
        ),
        limitations=limitations,
    )


M_DETECTION_SIGMA = 2.0


def _m_determined(m: float, std: Optional[float]) -> bool:
    """True unless the chargeability is within M_DETECTION_SIGMA of its error of zero."""
    return std is None or m >= M_DETECTION_SIGMA * float(std)


def confounder_budget(
    labels: Sequence[str],
    fluid_conductivity_sm: Sequence[float],
    observed_chargeability: Sequence[float],
    observed_chargeability_std: Optional[Sequence[Optional[float]]] = None,
) -> "ConfounderBudget":
    """Separate a chargeability change into the pore fluid and the surface.

    Chargeability falls when the pore water gets saltier, precipitation or not,
    so "m dropped" is not evidence of anything on its own. In the
    surface-conduction limit m ~ Sigma_s / (sigma_w * r / 3), so m * sigma_w
    depends only on the surface. If it is flat while m moved by a factor of
    several, the pore fluid accounts for the signal and nothing about the
    surface need have changed.

    This is arithmetic on measured values and therefore belongs in a tool. Asked
    of a language model it is a guess at multiplication.
    """
    labels = list(labels)
    sigma_w = np.asarray(fluid_conductivity_sm, dtype=float)
    m = np.asarray(observed_chargeability, dtype=float)
    if not (len(labels) == sigma_w.size == m.size):
        raise ValueError(
            f"labels, fluid conductivities and chargeabilities must be the same length; "
            f"got {len(labels)}, {sigma_w.size}, {m.size}."
        )
    if sigma_w.size < 2:
        raise ValueError("need at least 2 points to say whether anything varied.")
    if np.any(sigma_w <= 0) or np.any(m <= 0):
        raise ValueError("fluid conductivity and chargeability must both be positive.")

    stds = list(observed_chargeability_std) if observed_chargeability_std else [None] * len(labels)
    if len(stds) != len(labels):
        raise ValueError("chargeability standard errors must match the number of points.")

    surface = m * sigma_w
    points = [
        ConfounderBudgetPoint(
            label=str(labels[i]),
            fluid_conductivity_s_m=float(sigma_w[i]),
            chargeability=float(m[i]),
            surface_term=float(surface[i]),
            surface_term_std=(float(stds[i]) * float(sigma_w[i])) if stds[i] is not None else None,
            determined=_m_determined(m[i], stds[i]),
        )
        for i in range(len(labels))
    ]

    # A fold-change takes its extremes at face value, so a single m that cannot be
    # told from zero sets min(m) and outvotes every well-measured stage (a
    # 0.024 +/- 0.029 stage turned a 2.3x change into 6.7x). Such stages stay in the
    # output, flagged, and are left out of the fold-changes. A stage without a
    # standard error cannot be judged and is taken at face value.
    keep = np.array([p.determined for p in points])
    excluded = [p.label for p in points if not p.determined]
    if keep.sum() < 2:
        return ConfounderBudget(
            points=points, chargeability_fold_change=None, surface_term_fold_change=None,
            surface_term_spread_pct=None, explained_by_fluid=None, verdict="undetermined",
            excluded_from_fold_change=excluded,
            interpretation=(
                f"Only {int(keep.sum())} of {len(points)} stage(s) have a chargeability "
                f"distinguishable from zero at {M_DETECTION_SIGMA:g} sigma "
                f"(undetermined: {', '.join(excluded)}), so no fold-change can be formed "
                f"and nothing is said about fluid or surface."
            ),
            limitations=["A chargeability within its own error of zero gives no ratio."],
        )
    m_k, surface_k = m[keep], surface[keep]
    m_fold = float(m_k.max() / m_k.min())
    s_fold = float(surface_k.max() / surface_k.min())
    spread = float(100.0 * (surface_k.max() - surface_k.min()) / (surface_k.max() + surface_k.min()))

    # The surface term has to be markedly steadier than the chargeability before
    # the fluid can be said to account for the change. Half the fold-change is a
    # deliberately unambitious line: it catches the clear cases and refuses the
    # marginal ones rather than adjudicating them.
    explained = s_fold <= max(1.5, m_fold / 2.0)

    if explained:
        verdict = "mostly_fluid"
        reading = (
            f"Chargeability varies {m_fold:.1f}x across these points while the surface "
            f"term varies only {s_fold:.1f}x, so most of the apparent change is the pore "
            f"fluid getting fresher or saltier. Nothing about the surface need have "
            f"changed, and a precipitation explanation is not required by this data."
        )
    else:
        verdict = "surface_change_survives"
        reading = (
            f"Chargeability varies {m_fold:.1f}x and the surface term still varies "
            f"{s_fold:.1f}x after removing the fluid, so a change in the surface is not "
            f"ruled out. That is not the same as evidence for precipitation: pore "
            f"geometry, surface area and mineralogy all enter this term."
        )

    limitations = []
    if excluded:
        limitations.append(
            f"Left out of the fold-changes because their chargeability is not "
            f"distinguishable from zero at {M_DETECTION_SIGMA:g} sigma: {', '.join(excluded)}. "
            f"They are still listed in the points."
        )
    unjudged = [p.label for p, sd in zip(points, stds) if sd is None]
    if unjudged:
        limitations.append(
            f"No chargeability error given for {', '.join(unjudged)}; taken at face value."
        )
    n_used = int(keep.sum())
    if n_used < 4:
        limitations.append(
            f"Only {n_used} points. A fold-change over so few values is easily "
            f"produced by scatter in any one of them, so read this verdict as a hint "
            f"rather than a result."
        )
    limitations += [
        "The surface term uses the surface-conduction limit m ~ Sigma_s/(sigma_w r/3). "
        "Where the Dukhin number approaches 1 the relation saturates and m stops "
        "scaling as 1/sigma_w, so the correction under-removes the fluid.",
        "A surviving trend identifies no mineral. Surface area, pore radius and "
        "surface chemistry all move this term, and solid-phase work is required to "
        "attribute it.",
        "Only points carrying a measured fluid conductivity can appear here. A "
        "pre-amendment baseline usually has none, so the comparison typically starts "
        "after the amendment arrived.",
    ]

    return ConfounderBudget(
        points=points,
        chargeability_fold_change=round(m_fold, 3),
        surface_term_fold_change=round(s_fold, 3),
        surface_term_spread_pct=round(spread, 1),
        explained_by_fluid=bool(explained),
        verdict=verdict,
        excluded_from_fold_change=excluded,
        interpretation=reading,
        limitations=limitations,
    )


def fit_forward_to_stages(
    column: str,
    stage_labels: Sequence[str],
    stage_time_days: Sequence[float],
    observed_tau_s: Sequence[Optional[float]],
    observed_tau_s_std: Sequence[Optional[float]],
    tau_identifiable: Sequence[bool],
    sigma_real_us_cm: Sequence[Optional[float]],
    observed_chargeability: Optional[Sequence[Optional[float]]] = None,
    observed_chargeability_std: Optional[Sequence[Optional[float]]] = None,
    tau_s_reproducibility: Optional[float] = None,
    chargeability_reproducibility: Optional[float] = None,
    effluent_pore_volumes: Optional[Sequence[float]] = None,
    effluent_conductivity_us_cm: Optional[Sequence[float]] = None,
    pore_volumes_per_day: Optional[float] = None,
    pore_volumes_at_day_zero: float = 0.0,
    temperature_c: float = 20.0,
    observed_c: Optional[Sequence[Optional[float]]] = None,
    observed_c_std: Optional[Sequence[Optional[float]]] = None,
    effluent_matching: str = "nearest",
    stage_fluid_conductivity_us_cm: Optional[Sequence[Optional[float]]] = None,
    stage_fluid_source: str = "supplied_per_stage",
    initial_pore_radius_m: float = 1e-5,
    initial_surface_diffusivity_m2_s: float = 1.3e-9,
    initial_surface_conductance_s: float = 5e-9,
    porosity: float = 0.35,
    pore_radius_std_fraction: float = 0.3,
    hold_pore_radius: bool = False,
    hold_surface_diffusivity: bool = False,
    hold_surface_conductance: bool = False,
    fit_distribution_width: bool = False,
    measured_pore_radius_m: Optional[float] = None,
    measured_pore_radius_std_m: Optional[float] = None,
    measured_surface_conductance_s: Optional[float] = None,
    measured_surface_conductance_std_s: Optional[float] = None,
    measured_surface_diffusivity_m2_s: Optional[float] = None,
    measured_surface_diffusivity_std_m2_s: Optional[float] = None,
) -> ParameterEstimationResult:
    """Build the observation timeline and fit the forward model to it, in one call.

    Takes exactly the arguments of modeling_build_observation_timeline, plus the
    fit options of modeling_estimate_forward_parameters. Prefer this to passing a
    timeline into estimate_forward_parameters: that needs the whole nested
    timeline re-sent, and re-typing it is where fluid chemistry gets lost. Here
    the timeline is built and consumed on the server, so nothing is copied.
    Results are identical to building then estimating separately.
    """
    timeline = build_observation_timeline(
        column=column,
        stage_labels=stage_labels,
        stage_time_days=stage_time_days,
        observed_tau_s=observed_tau_s,
        observed_tau_s_std=observed_tau_s_std,
        tau_identifiable=tau_identifiable,
        sigma_real_us_cm=sigma_real_us_cm,
        observed_chargeability=observed_chargeability,
        observed_chargeability_std=observed_chargeability_std,
        tau_s_reproducibility=tau_s_reproducibility,
        chargeability_reproducibility=chargeability_reproducibility,
        effluent_pore_volumes=effluent_pore_volumes,
        effluent_conductivity_us_cm=effluent_conductivity_us_cm,
        pore_volumes_per_day=pore_volumes_per_day,
        pore_volumes_at_day_zero=pore_volumes_at_day_zero,
        temperature_c=temperature_c,
        observed_c=observed_c,
        observed_c_std=observed_c_std,
        effluent_matching=effluent_matching,
        stage_fluid_conductivity_us_cm=stage_fluid_conductivity_us_cm,
        stage_fluid_source=stage_fluid_source,
    )
    return estimate_forward_parameters(
        timeline,
        initial_pore_radius_m=initial_pore_radius_m,
        initial_surface_diffusivity_m2_s=initial_surface_diffusivity_m2_s,
        initial_surface_conductance_s=initial_surface_conductance_s,
        porosity=porosity,
        pore_radius_std_fraction=pore_radius_std_fraction,
        hold_pore_radius=hold_pore_radius,
        hold_surface_diffusivity=hold_surface_diffusivity,
        hold_surface_conductance=hold_surface_conductance,
        fit_distribution_width=fit_distribution_width,
        measured_pore_radius_m=measured_pore_radius_m,
        measured_pore_radius_std_m=measured_pore_radius_std_m,
        measured_surface_conductance_s=measured_surface_conductance_s,
        measured_surface_conductance_std_s=measured_surface_conductance_std_s,
        measured_surface_diffusivity_m2_s=measured_surface_diffusivity_m2_s,
        measured_surface_diffusivity_std_m2_s=measured_surface_diffusivity_std_m2_s,
    )
