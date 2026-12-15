"""Measured forward-model calibrations, as a tool rather than a document.

These first lived in the modeling reference sheet, as an MCP resource. The
agent never saw them: langchain-mcp-adapters binds tools to the model and the
reference is a resource, so a live query reported "I could not open the
modeling reference's Measured Calibrations section" and fell back to defaults
for everything except the one number that happened to be quoted in its prompt.
Using the fitted radius with the default surface conductance reproduced tau and
missed chargeability by 11 sigma -- a half-applied calibration is its own
failure mode.

Anything the agent must act on has to be reachable by a tool call.

Each entry was fitted by modeling_estimate_forward_parameters with
hold_surface_diffusivity=True, residuals weighted by the between-run scatter
from characterization__series_reproducibility.

Refitted 2026-11-06 when the forward model began comparing the Cole-Cole tau of
its predicted spectrum (tau_peak_s) with measured tau, instead of the arithmetic
mean over the pore population (tau_mean_s), which runs 31% long at a spread of
0.3. Fit quality is unchanged -- reduced chi2 0.98 and 0.63 as before -- but both
radii rose about 15% and both surface conductances 14-16%: the earlier values
had absorbed that bias.
"""
from __future__ import annotations

from typing import Annotated, Dict, List, Optional, Tuple

from src.schema import ColumnCalibration, ColumnCalibrationResult

_HELD_NOTE = (
    "surface_diffusivity_m2_s was held at 1.3e-09 m^2/s, not recovered. Two "
    "observables cannot determine three parameters -- tau constrains r^2/D_eff "
    "and chargeability constrains Sigma_s/r -- so the radius and surface "
    "conductance here are conditional on that value. An independent pore radius "
    "would break the degeneracy properly."
)

_CALIBRATIONS: Dict[str, ColumnCalibration] = {
    "col32_1mMNaCl": ColumnCalibration(
        column="col32_1mMNaCl",
        n_runs=3,
        pore_radius_m=2.774e-06,
        pore_radius_std_m=5.38e-08,
        pore_radius_spread_fraction=0.3,
        porosity=0.35,
        surface_conductance_s=5.701e-09,
        surface_conductance_std_s=2.99e-10,
        surface_diffusivity_m2_s=1.3e-09,
        ionic_strength_mol_l=0.001,
        fluid_conductivity_s_m=0.010948,
        reduced_chi_square=0.98,
        held_parameter="surface_diffusivity_m2_s",
        notes=[
            _HELD_NOTE,
            "Sigma_s is 3.6x the scaled default here. Compare against "
            "Sigma_s_ref*sqrt(I/I_ref) = 1.58e-09 S at this ionic strength, not "
            "against the 5e-09 reference value itself.",
            "The default 10 um radius gives a tau about 12x too long on this column.",
            "It reproduces tau and m but not the spectral shape: the model predicts "
            "Cole-Cole c = 0.92 against a measured 0.56 +/- 0.02. Fitting the pore-size "
            "spread (fit_distribution_width) reaches c = 0.64 only by giving up tau and "
            "m (reduced chi2 13.6) while D_eff is held; an independent radius would be "
            "needed to free D_eff and test whether the shape can be matched.",
        ],
    ),
    "col11_10mMNaCl": ColumnCalibration(
        column="col11_10mMNaCl",
        n_runs=6,
        pore_radius_m=1.374e-05,
        pore_radius_std_m=1.07e-06,
        pore_radius_spread_fraction=0.3,
        porosity=0.35,
        surface_conductance_s=1.273e-07,
        surface_conductance_std_s=3.71e-08,
        surface_diffusivity_m2_s=1.3e-09,
        ionic_strength_mol_l=0.01,
        fluid_conductivity_s_m=0.104527,
        reduced_chi_square=0.63,
        held_parameter="surface_diffusivity_m2_s",
        notes=[
            _HELD_NOTE,
            "Sigma_s is 25x the default at this ionic strength.",
            "This column's chargeability varies 65% between runs, so it constrains "
            "the calibration loosely; the fit is good because the uncertainty is wide.",
            "It reproduces tau and m but not the spectral shape: measured Cole-Cole c is "
            "0.39 +/- 0.03, broader than any single lognormal pore population in this "
            "model produces (floor about 0.43). More than one polarization mechanism, "
            "or one not set by pore size, is indicated.",
        ],
    ),
}


def _forward_arguments(cal: ColumnCalibration) -> Tuple[Dict[str, float], Dict[str, float]]:
    """The exact forward-model inputs the fit used, keyed by each tool's own names.

    Returning argument blocks rather than parameters is the point: the fit fixed a
    distribution width (spread_fraction * r) and a porosity that the forward tools
    default differently. Leaving the width at its 3 um default puts tau 3.7x too
    short on col32 with no error raised.
    """
    spread_m = cal.pore_radius_m * cal.pore_radius_spread_fraction
    estimate = {
        "mean_pore_radius_m": cal.pore_radius_m,
        "std_pore_radius_m": spread_m,
        "porosity": cal.porosity,
        "surface_conductance_s": cal.surface_conductance_s,
        "surface_diffusivity_m2_s": cal.surface_diffusivity_m2_s,
    }
    # couple_phreeqc_to_sip takes no absolute Sigma_s, only a reference value and
    # the ionic strength it applies at. Anchoring the reference at the fit's own
    # ionic strength reproduces the fitted Sigma_s exactly there.
    couple = {
        "baseline_pore_radius_m": cal.pore_radius_m,
        "baseline_pore_radius_std_m": spread_m,
        "baseline_porosity": cal.porosity,
        "surface_conductance_ref_s": cal.surface_conductance_s,
        "surface_conductance_ref_ionic_strength_mol_l": cal.ionic_strength_mol_l,
        "surface_diffusivity_m2_s": cal.surface_diffusivity_m2_s,
    }
    return estimate, couple


def column_calibration(
    column: Annotated[
        Optional[str],
        "Column series to look up, e.g. 'col32_1mMNaCl'. Omit to list what exists.",
    ] = None,
) -> ColumnCalibrationResult:
    """Fitted forward-model parameters for a named column, or None with the list.

    Call this before running the forward model on a named column, then pass
    `estimate_sip_parameters_arguments` to modeling_estimate_sip_parameters, or
    `couple_phreeqc_to_sip_arguments` to modeling_couple_phreeqc_to_sip, whole
    and unchanged. Each block holds every input the fit fixed, under that tool's
    own argument names. A partial calibration fails silently: the fitted radius
    with the default surface conductance reproduces tau and misses chargeability
    by about 11 sigma, and the fitted radius with the default distribution width
    puts tau 3.7x too short (-20 sigma). Both look like physical findings and are not.

    When a column has no calibration this says so and returns the ones that do,
    rather than implying the defaults are appropriate. Fit a new one with
    modeling_estimate_forward_parameters and hold_surface_diffusivity=True.
    """
    available = sorted(_CALIBRATIONS)

    if column is None:
        return ColumnCalibrationResult(
            requested_column=None,
            calibration=None,
            available_columns=available,
            found=False,
            interpretation=(
                f"{len(available)} column(s) have a measured calibration: "
                f"{', '.join(available)}. Ask for one by name."
            ),
            limitations=[
                "A calibration applies to the column it was fitted on. The two here "
                "differ by 5x in pore radius and 22x in surface conductance, so there "
                "is no shared value and the shipped defaults are not one either."
            ],
        )

    found = _CALIBRATIONS.get(column)
    if found is None:
        return ColumnCalibrationResult(
            requested_column=column,
            calibration=None,
            available_columns=available,
            found=False,
            interpretation=(
                f"No measured calibration exists for {column!r}. Calibrated columns are: "
                f"{', '.join(available) or 'none'}. The model defaults (10 um radius, "
                f"Sigma_s_ref 5e-09 S) are generic values for quartz/iron-oxide sediment "
                f"and are not a calibration for this column -- on col32_1mMNaCl the "
                f"default radius is 3.6 times too large. Fit one with "
                f"modeling_estimate_forward_parameters and hold_surface_diffusivity=True."
            ),
            limitations=[
                "Running the forward model on an uncalibrated column is still "
                "informative, but any disagreement is as likely to be the calibration "
                "as the physics. Say which was used."
            ],
        )

    estimate_args, couple_args = _forward_arguments(found)
    return ColumnCalibrationResult(
        requested_column=column,
        calibration=found,
        available_columns=available,
        found=True,
        estimate_sip_parameters_arguments=estimate_args,
        couple_phreeqc_to_sip_arguments=couple_args,
        interpretation=(
            f"{column}: pore radius {found.pore_radius_m * 1e6:.2f} +/- "
            f"{found.pore_radius_std_m * 1e6:.2f} um, surface conductance "
            f"{found.surface_conductance_s:.3g} +/- {found.surface_conductance_std_s:.3g} S, "
            f"fitted over {found.n_runs} runs to reduced chi2 {found.reduced_chi_square:.2f}. "
            f"Pass estimate_sip_parameters_arguments or couple_phreeqc_to_sip_arguments "
            f"whole -- they include the distribution width ({found.pore_radius_spread_fraction:g} "
            f"x radius), porosity {found.porosity:g} and the held "
            f"surface_diffusivity_m2_s = {found.surface_diffusivity_m2_s:g} m^2/s."
        ),
        limitations=found.notes + [
            "Surface conductance was fitted as one constant across this column's "
            "stages. estimate_sip_parameters_arguments keeps it constant, as the fit "
            "did; couple_phreeqc_to_sip_arguments scales it as sqrt(I) away from "
            f"I = {found.ionic_strength_mol_l:g} mol/L, which is an extrapolation the "
            "fit did not test.",
        ],
    )
