"""Pydantic schemas for Modeling MCP tool responses.

All schemas are safe to serialise over MCP — no raw numpy arrays; everything
is converted to plain Python lists/dicts before returning.
"""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# PHREEQC schemas
# ---------------------------------------------------------------------------

class AqueousState(BaseModel):
    """Equilibrium aqueous chemistry computed by PHREEQC."""
    pH: float
    pe: float
    ionic_strength_mol_L: float
    temperature_C: float
    density_kg_L: Optional[float] = None
    specific_conductance_uS_cm: Optional[float] = Field(
        None,
        description="Specific conductance of the solution as PHREEQC computes it (µS/cm). "
        "This is a model of the water whose composition was supplied, not a measurement of "
        "the water in a column; a measured effluent conductivity should be preferred when "
        "one exists. None means the engine returned no usable value.",
    )
    fluid_conductivity_S_m: Optional[float] = Field(
        None,
        description="specific_conductance_uS_cm expressed in S/m (µS/cm × 1e-4), which is the "
        "unit every SIP tool takes. Supplied already converted because this conversion is "
        "exactly where unit errors enter: 1 mM NaCl is 123 µS/cm = 0.0123 S/m.",
    )


class SaturationIndex(BaseModel):
    mineral: str
    SI: float = Field(description="log10(IAP/Ksp).  SI > 0 → supersaturated.")
    policy: str = Field(
        description="Kinetic/thermodynamic policy label for this mineral "
                    "(allow_fast_precipitation | allow_equilibrium_check | report_si_only)."
    )


class MineralSiUnavailable(BaseModel):
    """A mineral that was asked for but has no saturation index in the result.

    An absent SI is not a negative SI. Without this, a mineral the database
    does not define looked exactly like a mineral that is undersaturated: both
    were simply missing from saturation_indices, and nothing said which.
    """
    mineral: str
    reason: str = Field(
        description="no_value_returned (the engine returned nothing usable — the "
        "phase is not in the active database, or an element of its formula is "
        "absent from the solution; these two look identical here) | engine_error "
        "(the SI call itself raised). Neither means undersaturated. To tell "
        "database presence apart, use minerals_skipped from "
        "simulate_equilibrium_precipitation: equalize() does raise for a phase "
        "the database does not define."
    )
    detail: Optional[str] = Field(
        None, description="The underlying engine message or value, when there was one."
    )


class PhreeqcSpeciationResult(BaseModel):
    """Full result of a PHREEQC solution speciation."""
    database_used: str
    aqueous_state: AqueousState
    saturation_indices: List[SaturationIndex]
    supersaturated_minerals: List[str] = Field(
        description="Minerals with SI > 0."
    )
    saturation_indices_unavailable: List[MineralSiUnavailable] = Field(
        default_factory=list,
        description="Minerals asked for that produced no SI, and why. These are "
        "NOT undersaturated and NOT SI < 0 — nothing was computed for them. Say "
        "so rather than reading silence as a negative result.",
    )
    solution_input_summary: Dict[str, Any]
    metadata_path: Optional[str] = None


class PrecipitationEquilibrationResult(BaseModel):
    """Result of allowing specific minerals to precipitate to equilibrium."""
    database_used: str
    minerals_allowed: List[str]
    initial_aqueous_state: AqueousState
    final_aqueous_state: AqueousState
    amounts_precipitated_mol_L: Dict[str, Optional[float]] = Field(
        description="Moles of each mineral precipitated per litre of solution "
        "(>0 means precipitated). None means the amount could not be tracked for "
        "that mineral — see minerals_not_tracked. None is NOT zero: the mineral "
        "may well have precipitated, and the SI in final_saturation_indices says "
        "whether it did."
    )
    minerals_not_tracked: List[str] = Field(
        default_factory=list,
        description="Minerals that were allowed to precipitate but whose amount "
        "this tool cannot quantify, because the mass balance follows Fe and S only. "
        "Their entry in amounts_precipitated_mol_L is None. Do not report them as "
        "having precipitated nothing.",
    )
    minerals_skipped: List[str] = Field(
        default_factory=list,
        description="Minerals that were requested but are absent from the active "
        "database, so no equilibration was attempted. Set PHREEQC_DATABASE to "
        "minteq.dat or llnl.dat for phases such as Ferrihydrite and Lepidocrocite.",
    )
    final_saturation_indices: List[SaturationIndex]
    final_saturation_indices_unavailable: List[MineralSiUnavailable] = Field(
        default_factory=list,
        description="Target minerals with no final SI, and why. Not undersaturated.",
    )
    minerals_not_at_equilibrium: List[SaturationIndex] = Field(
        default_factory=list,
        description="Minerals that were allowed to precipitate but whose FINAL SI "
        "is still well above zero. Each mineral is equilibrated in turn, so a phase "
        "settled early can be pushed back into supersaturation by a later one (its "
        "effect on pH, or competition for a shared element). The amount recorded "
        "for such a mineral is neither an equilibrium nor a kinetic quantity — do "
        "not report it as the amount that would precipitate.",
    )
    ionic_strength_change_pct: Optional[float] = Field(
        None,
        description="% change in ionic strength from before to after "
        "precipitation. This is a PROXY for the fluid conductivity change, not a "
        "conductivity calculation: no ion mobilities are involved, so treat the "
        "sign and rough size as meaningful and the value as indicative only.",
    )
    metadata_path: Optional[str] = None


# ---------------------------------------------------------------------------
# OpenPNM / pore-network schemas
# ---------------------------------------------------------------------------

class PoreNetworkStats(BaseModel):
    """Statistical summary of a generated pore network."""
    n_pores: int
    n_throats: int
    mean_pore_radius_m: float
    std_pore_radius_m: float
    mean_throat_radius_m: float
    std_throat_radius_m: float
    porosity: float = Field(description="Computed bulk porosity (sphere packing).")
    specific_surface_area_m2_m3: float = Field(
        description="Total pore surface area per bulk volume (m²/m³)."
    )
    mean_coordination_number: float
    pore_radius_percentiles_m: Dict[str, float] = Field(
        description="Pore radius at p10/p25/p50/p75/p90 (keys '10','25','50','75','90')."
    )
    n_layers: Optional[int] = Field(None, description="Pores in z; 1 is a 2D network.")
    formation_factor: Optional[float] = Field(
        None, description="sigma_w / sigma_bulk from an Ohmic conduction solve across x (solve_conduction).")
    geometry: Optional[Dict[str, Any]] = Field(None, description="Coordinates, radii, connections, potential (return_geometry).")


class SipParameterEstimate(BaseModel):
    """Cole-Cole parameter estimates derived from pore-network geometry + EDL physics."""
    # Chargeability
    chargeability_mean: float = Field(
        description="Mean Cole-Cole chargeability m (dimensionless, 0–1). "
                    "Computed from surface conductance / (fluid conductance + surface conductance)."
    )
    chargeability_range: List[float] = Field(
        description="[m_low, m_high] spanning p10–p90 of pore size distribution."
    )
    # Relaxation time
    tau_mean_s: float = Field(
        description="Arithmetic mean of r²/(2·D_eff) over the pore population. NOT what "
                    "a Cole-Cole fit to a measured spectrum reports -- the large-pore "
                    "tail pulls it long (31% at spread 0.3, 3x at 0.7). Compare "
                    "tau_peak_s with a measured tau."
    )
    tau_peak_s: float = Field(
        description="Cole-Cole tau of the predicted spectrum: the same quantity a fit to "
                    "measured data returns. Use this when comparing with an observed tau."
    )
    tau_range_s: List[float] = Field(
        description="[τ_low, τ_high] spanning p10–p90 of pore size distribution."
    )
    peak_frequency_hz: float = Field(
        description="Peak of the predicted sigma'' spectrum, 1/(2π·tau_peak_s) (Hz)."
    )
    # Cole-Cole exponent
    c_exponent: float = Field(
        description="Cole-Cole c of the predicted spectrum, fitted with the same form the "
                    "characterization tools fit to data. Broader pore populations give "
                    "lower c, down to a floor of about 0.4-0.5."
    )
    # Surface conductance
    surface_conductance_S: float = Field(
        description="Surface conductance Σs used in the estimate (S)."
    )
    surface_diffusivity_m2_s_used: float = Field(
        description="D_eff used for τ = r²/(2·D_eff) (m²/s). Reported because it "
                    "is a calibration value a caller may set, not a constant of "
                    "nature: the same pore geometry gives a different τ under a "
                    "different D_eff, so a τ quoted without it cannot be compared "
                    "to another run."
    )
    debye_length_nm: Optional[float] = Field(
        None, description="Debye screening length 1/κ (nm) computed from ionic strength."
    )
    # Physical interpretation
    interpretation: str


class PrecipitationPoreEffect(BaseModel):
    """How mineral precipitation changes pore geometry and SIP response."""
    mineral: str
    volume_fraction_precipitated: float = Field(
        description="Volume fraction of pore space filled by precipitate (dimensionless)."
    )
    # Geometry changes
    initial_porosity: float
    final_porosity: float
    initial_specific_surface_area_m2_m3: float
    final_specific_surface_area_m2_m3: float
    surface_area_change_pct: float
    # SIP consequence
    tau_shift_decades: float = Field(
        description="Shift in mean log10(τ) from geometry change alone."
    )
    chargeability_change: float = Field(
        description="Absolute change in mean chargeability m (positive = increase)."
    )
    sip_interpretation: str


# ---------------------------------------------------------------------------
# Full mechanistic interpretation
# ---------------------------------------------------------------------------

class MechanismScore(BaseModel):
    mechanism: str
    is_active: bool
    confidence: str  # "high" | "medium" | "low"
    evidence: List[str]
    diagnostic_values: Dict[str, float]


class SipGeochemCouplingResult(BaseModel):
    """Quantitative forward model: PHREEQC precipitation amount → predicted SIP shift.

    Converts moles of a mineral precipitated (from element mass balance) into a pore-wall
    volume fraction, then feeds that through the pore-network geometry model to predict
    the resulting shift in Cole-Cole τ and chargeability m.  If observed Cole-Cole
    parameters from two time points are provided, the predicted shift is compared against
    the observed shift to evaluate whether the geochemical hypothesis is supported.
    """
    # ---- Precipitation input ----
    mineral: str = Field(description="Mineral evaluated for SIP coupling.")
    moles_precipitated_mol_l: float = Field(
        description="Moles of mineral precipitated per litre of solution (from mass balance)."
    )
    molar_volume_m3_mol: float = Field(
        description="Molar volume of the mineral (m³/mol); used to convert mol/L → volume fraction."
    )
    volume_fraction_computed: float = Field(
        description="Volume fraction of pore space filled by the precipitate, as used by the "
        "pore-network model (i.e. after any cap — see volume_fraction_capped)."
    )
    volume_fraction_uncapped: float = Field(
        description="Volume fraction as the mass balance computed it, before the 0.99 cap. "
        "Equal to volume_fraction_computed unless volume_fraction_capped is true."
    )
    volume_fraction_capped: bool = Field(
        False,
        description="True when the computed volume fraction exceeded 0.99 and was capped. The "
        "predicted tau and m then rest on the cap, not on the computed amount, and the inputs "
        "(moles precipitated, porosity, molar volume) are mutually inconsistent at that scale.",
    )
    # ---- Fluid chemistry actually used ----
    # Both of these used to carry silent defaults (0.1 S/m, 0.01 mol/L) in the
    # tool signature, so a caller that never supplied them got a prediction
    # computed from someone else's water with nothing in the result saying so.
    # For a 1 mM NaCl column the true values are 0.0123 S/m and 0.001 mol/L —
    # a factor of 8-10 out in both, and fluid conductivity is the denominator of
    # the Dukhin number that decides whether the response is surface-dominated.
    fluid_conductivity_sm_used: float = Field(
        description="Pore-fluid electrical conductivity (S/m) the prediction was computed with."
    )
    ionic_strength_mol_l_used: float = Field(
        description="Ionic strength (mol/L) the prediction was computed with."
    )
    fluid_chemistry_source: str = Field(
        description="Where the two values above came from, as declared by the caller: "
        "'measured' (an instrument reading on this column's water), 'phreeqc_derived' "
        "(computed by PHREEQC from a supplied composition — a model, not a measurement), "
        "'nominal' (the batch recipe, e.g. the electrolyte named in the filename), or "
        "'unspecified' when the caller did not say. Interpretation weight differs by source, "
        "so it is recorded rather than inferred."
    )
    # ---- Predicted SIP shift ----
    initial_tau_s: float = Field(description="Baseline Cole-Cole τ (s) before precipitation.")
    predicted_tau_s: float = Field(description="Predicted τ (s) after precipitation.")
    tau_shift_decades: float = Field(
        description="log10(τ_predicted / τ_initial): negative = faster, positive = slower."
    )
    initial_chargeability: float = Field(description="Baseline chargeability m.")
    predicted_chargeability: float = Field(description="Predicted chargeability m after precipitation.")
    chargeability_change: float = Field(description="Δm = predicted_m − initial_m.")
    # ---- Observed comparison (optional) ----
    observed_prev_tau_s: Optional[float] = Field(None, description="Observed τ at earlier time point (s).")
    observed_curr_tau_s: Optional[float] = Field(None, description="Observed τ at current time point (s).")
    observed_tau_shift_decades: Optional[float] = Field(
        None, description="Observed log10(τ_curr / τ_prev)."
    )
    hypothesis_supported: Optional[bool] = Field(
        None,
        description=(
            "True if the predicted τ shift is within a factor of 3 of the observed "
            "shift AND in the same direction; None if no observed data was provided. "
            "This is a fixed window, not a test against the measurement's own "
            "uncertainty, and it compares τ only — use compare_sip_prediction_to_"
            "observation for a residual in units of σ that also covers chargeability."
        ),
    )
    hypothesis_statement: str = Field(
        description="Plain-language assessment of whether the precipitation explains the SIP change."
    )
    limitations: List[str]


class SipMechanismInterpretation(BaseModel):
    """Mechanistic attribution for an observed SIP response.

    Synthesises pore-network geometry, PHREEQC geochemistry, and EDL theory to
    explain the dominant physical process driving the measured Cole-Cole spectrum.
    """
    dominant_mechanism: str
    secondary_mechanisms: List[str]
    mechanism_scores: List[MechanismScore]
    pore_network_contribution: str
    geochemical_contribution: str
    sip_parameter_estimates: Optional[SipParameterEstimate] = None
    overall_interpretation: str
    limitations: List[str]
    confidence: str  # "high" | "medium" | "low"


class SipParameterMisfit(BaseModel):
    """Predicted vs observed for one SIP parameter, with the residual."""
    parameter: str = Field(description="Parameter compared: 'tau_s' or 'chargeability'.")
    predicted: float = Field(description="Value the forward model produced.")
    observed: float = Field(description="Value fitted to the measured spectrum.")
    observed_std: Optional[float] = Field(
        None,
        description="The 1-sigma actually used as the denominator. See "
                    "uncertainty_source for where it came from.",
    )
    uncertainty_source: str = Field(
        "none",
        description="'between_run' (scatter across runs of the series -- the right "
                    "one when the prediction is a property of the series), "
                    "'within_fit' (a single spectrum's Jacobian standard error, "
                    "which on real columns here is 3-24x too small for that "
                    "comparison), or 'none'.",
    )
    residual: float = Field(description="predicted - observed, in the parameter's own units.")
    residual_in_sigma: Optional[float] = Field(
        None,
        description="residual / observed_std. This is the number that says whether a "
                    "disagreement is real: |residual_in_sigma| <= 2 means the prediction "
                    "sits inside the measurement's own scatter and the data cannot "
                    "separate it from the observation. None when no sigma was supplied.",
    )
    agrees_within_uncertainty: Optional[bool] = Field(
        None,
        description="True when |residual_in_sigma| <= the tolerance in sigma. None when "
                    "no uncertainty was available -- deliberately not False, because an "
                    "unknown uncertainty is not a disagreement.",
    )


class SipPredictionMisfit(BaseModel):
    """Whether a forward-model prediction is distinguishable from a measurement.

    The two halves of this system never met: the modelling tools emit a predicted
    tau and chargeability with no notion of whether the difference is observable,
    while the characterization tools compute 1-sigma errors on the fitted values
    and never show them to the model. This is that comparison, and it is the
    objective function any later parameter estimation needs.
    """
    parameters: List[SipParameterMisfit] = Field(
        description="One entry per parameter that could be compared."
    )
    tolerance_sigma: float = Field(
        description="How many standard errors count as agreement (default 2)."
    )
    n_compared: int = Field(description="Parameters with both a prediction and an observation.")
    n_with_uncertainty: int = Field(
        description="Of those, how many carried a standard error. Comparisons without "
                    "one yield a residual but no verdict."
    )
    n_from_within_fit_only: int = Field(
        0,
        description="How many comparisons fell back to a single fit's standard error. "
                    "Every one of those residuals is likely overstated.",
    )
    chi_square: Optional[float] = Field(
        None,
        description="Sum of residual_in_sigma squared over the parameters that had an "
                    "uncertainty. None when none did.",
    )
    verdict: str = Field(
        description="One of 'consistent', 'inconsistent', or 'undetermined'. "
                    "'undetermined' means no observation carried an uncertainty, so "
                    "nothing can be concluded -- it is not a pass.",
    )
    interpretation: str = Field(description="Plain-language reading of the comparison.")
    limitations: List[str] = Field(
        default_factory=list,
        description="What this comparison does not establish.",
    )


# ---------------------------------------------------------------------------
# Inverse modelling: an observation timeline and parameter estimation
# ---------------------------------------------------------------------------

class FluidStateFromConductivity(BaseModel):
    """A pore-fluid state inferred from a measured conductivity."""
    specific_conductance_us_cm: float = Field(description="The measurement this came from.")
    fluid_conductivity_s_m: float = Field(description="Same value in S/m (uS/cm x 1e-4).")
    ionic_strength_mol_l: float = Field(
        description="Ionic strength of the NaCl solution PHREEQC says has this "
                    "conductance. It is an equivalent, not an analysis: a water of "
                    "the same conductance but different composition has a different "
                    "ionic strength, and divalent ions move it most."
    )
    equivalent_nacl_mmol_L: Optional[float] = Field(None, description="The NaCl concentration solved for (NaCl mode).")
    composition_mmol_l: Optional[Dict[str, float]] = Field(
        None, description="With a given ion recipe: the scaled concentrations that reproduce the conductance.")
    # Lower-case throughout, like every other MCP input name: the adapter
    # lower-cases JSON schema property names, and this result is fed straight
    # back in as a timeline's fluid chemistry. A name that changes case between
    # the tool that produces it and the tool that consumes it is a trap.
    source: str = Field(
        description="'phreeqc_nacl_equivalent' or 'phreeqc_composition_scaled' -- recorded so a later "
                    "reader can tell this from a measured ionic strength."
    )


class TimelinePoint(BaseModel):
    """One timepoint: what the fluid was doing and what SIP was observed."""
    label: str = Field(description="Stage label as digitized, e.g. 'day30'.")
    time_days: float
    pore_volumes: Optional[float] = Field(
        None, description="None when no pore-volume/day mapping was supplied."
    )
    # ---- fluid chemistry (measured) ----
    fluid_conductivity_s_m: Optional[float] = None
    ionic_strength_mol_l: Optional[float] = None
    fluid_chemistry_source: str = "unspecified"
    # ---- SIP observation ----
    observed_tau_s: Optional[float] = None
    observed_tau_s_std: Optional[float] = None
    tau_is_identifiable: bool = Field(
        False,
        description="False when the relaxation peak sits outside the measured band "
                    "or its standard error exceeds 50% of the value. A point with "
                    "False contributes no tau residual to any fit.",
    )
    observed_chargeability: Optional[float] = None
    observed_chargeability_std: Optional[float] = None
    # Between-run scatter for the series these points come from. Preferred over
    # the per-point standard errors when fitting, because the forward model
    # predicts one value for the whole series.
    tau_s_reproducibility: Optional[float] = None
    chargeability_reproducibility: Optional[float] = None
    observed_c: Optional[float] = Field(
        None, description="Cole-Cole width exponent of the measured spectrum."
    )
    observed_c_std: Optional[float] = None
    sigma_real_us_cm: Optional[float] = None
    notes: List[str] = Field(default_factory=list)


class ObservationTimeline(BaseModel):
    """Measured fluid chemistry and SIP observations on one time axis."""
    column: str
    points: List[TimelinePoint]
    n_points: int
    n_with_fluid_chemistry: int
    n_with_identifiable_tau: int
    time_axis_note: str = Field(
        description="How the SIP time axis and the effluent axis were reconciled, "
                    "or that they were not."
    )
    limitations: List[str] = Field(default_factory=list)


class EstimatedParameter(BaseModel):
    name: str
    value: float
    std: Optional[float] = Field(
        None, description="1-sigma from the Jacobian; None when not supportable."
    )
    units: str
    identifiable: bool = Field(
        description="False when this parameter is only determined in combination "
                    "with another -- see degenerate_combinations."
    )


class ConstraintUse(BaseModel):
    """An independent measurement used as a weighted constraint, and what the
    SIP data then did to it."""
    parameter: str
    measured: float
    measured_std: float
    fitted: float
    fitted_std: Optional[float] = None
    pull_sigma: float = Field(
        description="(ln fitted - ln measured) / sigma_ln: how far the SIP data pulled "
                    "the value from the measurement, in the measurement's own units."
    )
    narrowed_by: Optional[float] = Field(
        None, description="measured_std / fitted_std. Near 1 means the data added "
                          "nothing and the fitted value is the measurement echoed back."
    )
    note: str


class ParameterEstimationResult(BaseModel):
    """Forward-model parameters fitted to an observation timeline.

    This is the step that closes the loop: evolving chemical state -> prediction
    -> comparison -> updated estimate. What it mostly reports on this data is
    which parameters the observations cannot separate.
    """
    parameters: List[EstimatedParameter]
    chi_square: float
    reduced_chi_square: Optional[float] = Field(
        None, description="chi2 / (n_residuals - n_parameters); None without degrees of freedom."
    )
    n_residuals: int
    n_parameters: int
    converged: bool
    degenerate_combinations: List[str] = Field(
        default_factory=list,
        description="Parameter combinations the data constrains only jointly, read "
                    "off the singular vectors of the Jacobian. tau constrains "
                    "r^2/D_eff and chargeability constrains Sigma_s/r, so r, D_eff "
                    "and Sigma_s are not separately recoverable from these two.",
    )
    data_chi_square: Optional[float] = Field(
        None, description="chi2 of the SIP residuals alone, without constraint rows."
    )
    constraint_chi_square: Optional[float] = Field(
        None, description="chi2 of the constraint rows: tension between the SIP data "
                          "and the independent measurements."
    )
    constraints: List[ConstraintUse] = Field(default_factory=list)
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class TimeAxisReconciliation(BaseModel):
    """A pore-volume-per-day mapping recovered by matching two decay curves."""
    pore_volumes_per_day: float
    pore_volumes_at_day_zero: float
    formation_factor: float = Field(
        description="Ratio of pore-fluid to bulk conductivity implied by the match. "
                    "A value outside roughly 2-15 for granular material is a sign "
                    "the two curves are not describing the same thing."
    )
    rms_log_residual: float = Field(
        description="Scatter of the match in natural-log units; 0.29 is about +/-34%."
    )
    relative_scatter_pct: float
    n_points_matched: int
    n_starting_points: int = Field(
        1,
        description="How many initial guesses were tried. This objective has "
                    "several local minima, so a single start returns whichever "
                    "basin it fell into rather than the best alignment.",
    )
    converged: bool
    is_a_measurement: bool = Field(
        False,
        description="Always False. This is inferred from the shape of two curves, "
                    "not read from a flow record, and every quantity derived "
                    "through it inherits the scatter above.",
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class ConfounderBudgetPoint(BaseModel):
    label: str
    fluid_conductivity_s_m: float
    chargeability: float
    surface_term: float = Field(
        description="m x sigma_w. In the surface-conduction limit m ~ Sigma_s/(sigma_w r), "
                    "so this depends on the surface alone and is flat if nothing "
                    "about the surface changed."
    )
    surface_term_std: Optional[float] = None
    determined: bool = Field(
        True, description="False when m is within 2 sigma of zero; such a point is listed "
                          "but left out of the fold-changes.")


class ConfounderBudget(BaseModel):
    """How much of an observed chargeability change is just the pore fluid.

    Chargeability falls when the pore water gets saltier whether or not anything
    precipitates, so a change in m is not evidence by itself. Multiplying by the
    measured fluid conductivity removes that dependence, leaving a quantity that
    moves only if the surface did.
    """
    points: List[ConfounderBudgetPoint]
    chargeability_fold_change: Optional[float] = Field(
        description="max(m) / min(m) across the determined points; None when fewer than two.")
    surface_term_fold_change: Optional[float] = Field(
        description="max(m*sigma_w) / min(m*sigma_w) across the determined points.")
    surface_term_spread_pct: Optional[float]
    excluded_from_fold_change: List[str] = Field(
        default_factory=list,
        description="Labels whose m is not distinguishable from zero at 2 sigma.")
    explained_by_fluid: Optional[bool] = Field(
        description="True when the surface term varies far less than the chargeability "
                    "did, i.e. the apparent signal is mostly the water."
    )
    verdict: str
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class ColumnCalibration(BaseModel):
    """Forward-model parameters fitted to one named column."""
    column: str
    n_runs: int = Field(description="Runs the fit used, after unconverged ones were dropped.")
    pore_radius_m: float
    pore_radius_std_m: float = Field(
        description="1-sigma uncertainty of the fitted MEAN radius. Not the width of the "
                    "pore-size distribution -- do not pass it as std_pore_radius_m."
    )
    pore_radius_spread_fraction: float = Field(
        description="Width of the pore-size distribution the fit assumed, as a fraction "
                    "of the mean radius (std_pore_radius_m = fraction * radius)."
    )
    porosity: float = Field(description="Porosity the fit assumed.")
    surface_conductance_s: float = Field(
        description="Sigma_s at this column's ionic strength, absolute -- pass it as "
                    "surface_conductance_s, which bypasses the ionic-strength scaling."
    )
    surface_conductance_std_s: float
    surface_diffusivity_m2_s: float = Field(
        description="HELD during the fit, not recovered. Every value here is conditional on it."
    )
    ionic_strength_mol_l: float = Field(description="The fit's pore fluid.")
    fluid_conductivity_s_m: float
    reduced_chi_square: float
    held_parameter: str = Field(description="Which parameter was supplied rather than fitted.")
    notes: List[str] = Field(default_factory=list)


class ColumnCalibrationResult(BaseModel):
    """A measured calibration, or an explicit statement that none exists."""
    requested_column: Optional[str] = None
    calibration: Optional[ColumnCalibration] = None
    available_columns: List[str] = Field(default_factory=list)
    found: bool
    estimate_sip_parameters_arguments: Dict[str, float] = Field(
        default_factory=dict,
        description="Pass these to modeling_estimate_sip_parameters unchanged, adding "
                    "the stage's fluid_conductivity_sm and ionic_strength_mol_l.",
    )
    couple_phreeqc_to_sip_arguments: Dict[str, float] = Field(
        default_factory=dict,
        description="Pass these to modeling_couple_phreeqc_to_sip unchanged, adding "
                    "the mineral, moles and fluid chemistry.",
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class PoreSizeConstraint(BaseModel):
    """A measured pore-size distribution, reduced to what the forward fit takes."""
    measured_pore_radius_m: float = Field(description="Number-weighted mean pore radius.")
    measured_pore_radius_std_m: float = Field(
        description="1-sigma on that mean for use as a constraint: sampling error and "
                    "the representativeness error combined in quadrature."
    )
    pore_radius_spread_fraction: float = Field(
        description="Width of the distribution (number-weighted std / mean). Pass as "
                    "pore_radius_std_fraction; this is the spread the forward model "
                    "otherwise assumes to be 0.3."
    )
    sampling_std_m: Optional[float] = None
    representativeness_relative_error: float
    n_used: Optional[int] = None
    fraction_excluded_below_resolution: float
    resolution_limit_radius_m: Optional[float] = None
    fit_arguments: Dict[str, float] = Field(
        description="Pass these to modeling_fit_forward_to_stages unchanged."
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class FluidOnlyPoint(BaseModel):
    label: str
    fluid_conductivity_s_m: float
    ionic_strength_mol_l: float
    observed_chargeability: float
    observed_chargeability_std: Optional[float] = None
    predicted_constant_surface: float = Field(
        description="m if the surface conductance stayed exactly as at the reference."
    )
    predicted_scaled_surface: float = Field(
        description="m if the surface conductance followed salinity, Sigma_s ~ sqrt(I)."
    )
    prediction_std: float = Field(
        description="Spread of the prediction from the reference stage's own uncertainty."
    )
    residual_sigma_constant: Optional[float] = None
    residual_sigma_scaled: Optional[float] = None
    predicted_fitted_exponent: Optional[float] = Field(
        None, description="m with Sigma_s ~ I^b, b fitted (modeling_fit_surface_salinity_exponent)."
    )
    predicted_fitted_exponent_std: Optional[float] = Field(
        None, description="1-sigma of that prediction: the reference stage's m error, b's error and "
                          "the fluid errors (this stage's and the reference's), in quadrature."
    )
    residual_sigma_fitted: Optional[float] = None
    used_for_exponent_fit: bool = Field(
        False, description="This stage calibrated b, so it tests nothing about the surface."
    )


class FluidOnlyPrediction(BaseModel):
    """What the pore fluid alone predicts for chargeability, stage by stage.

    The m x sigma_w budget is the surface-conduction limit of this: exact while
    m is small, increasingly wrong as m grows, and silent about whether the
    surface conductance itself follows salinity. This uses the forward model
    instead, under both answers to that question.
    """
    reference_label: str
    surface_conductance_at_reference_s: float
    points: List[FluidOnlyPoint]
    verdict_constant_surface: str
    verdict_scaled_surface: str
    surface_salinity_exponent: Optional[float] = None
    surface_salinity_exponent_std: Optional[float] = None
    verdict_fitted_exponent: Optional[str] = None
    verdict: str = Field(
        description="fluid_explains | surface_change_indicated | depends_on_surface_scaling "
                    "| undetermined"
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class VerdictStability(BaseModel):
    matching: str = Field(description="How effluent was matched to stages: nearest | interpolate.")
    n_samples_usable: int = Field(description="Samples in which two or more stages had a fluid state.")
    budget_verdicts: Dict[str, float] = Field(
        description="Fraction of usable samples giving each confounder_budget verdict."
    )
    fluid_only_verdicts: Dict[str, float] = Field(
        default_factory=dict,
        description="Fraction giving each fluid_only_chargeability verdict (when a radius was given).",
    )
    surface_term_fold_change_p5_p50_p95: List[float] = Field(default_factory=list)


class TimelineSensitivity(BaseModel):
    """How much the fluid-versus-surface verdicts depend on things nobody measured."""
    n_samples: int
    pore_volumes_per_day_p5_p50_p95: List[float]
    formation_factor_p5_p50_p95: List[float]
    effluent_relative_error: float
    by_matching: List[VerdictStability]
    robust: bool = Field(
        description="True when one verdict holds in at least 90% of usable samples under "
                    "both matching rules."
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class CandidateMeasurement(BaseModel):
    name: str
    description: str
    relative_std_after: Dict[str, Optional[float]] = Field(
        description="Predicted 1-sigma / value per parameter with this measurement added; "
                    "None where still not determined."
    )
    newly_identifiable: List[str] = Field(default_factory=list)
    information_gain: float = Field(
        description="Increase in log det of the Fisher information (D-optimality): how much "
                    "the joint uncertainty volume shrinks. Comparable across candidates."
    )


class MeasurementDesign(BaseModel):
    """Which next measurement would most reduce what the SIP data leaves unknown."""
    parameters_evaluated_at: Dict[str, float]
    relative_std_now: Dict[str, Optional[float]]
    candidates: List[CandidateMeasurement] = Field(description="Ranked, most informative first.")
    not_quantified_here: List[str] = Field(default_factory=list)
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class BulkDerivedFluidStage(BaseModel):
    label: str
    sigma_bulk_us_cm: float
    fluid_conductivity_us_cm: float
    fluid_conductivity_std_us_cm: float
    fluid_conductivity_s_m: float
    ionic_strength_mol_l: float = Field(description="NaCl-equivalent, from PHREEQC.")


class FluidCheck(BaseModel):
    label: str
    derived_us_cm: float
    derived_std_us_cm: float
    independent_us_cm: float
    independent_std_us_cm: float
    ratio: float = Field(description="derived / independent")
    residual_sigma: float
    consistent: bool


class BulkDerivedFluid(BaseModel):
    """Pore-fluid conductivity from bulk sigma', anchored on a stage whose water is known."""
    reference_label: str
    apparent_formation_factor: float
    apparent_formation_factor_std: float
    surface_conductivity_us_cm: float
    stages: List[BulkDerivedFluidStage]
    checks: List[FluidCheck] = Field(default_factory=list)
    lab_formation_factor: Optional[float] = None
    lab_formation_factor_conflict_sigma: Optional[float] = Field(
        None, description="(apparent - lab) / combined std. Large means the lab value does "
                          "not describe this column (packing, cell constant, geometry)."
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class SurfaceSalinityExponent(BaseModel):
    """How surface conductance scales with salinity, fitted where the surface is
    assumed not to have changed (typically a salinity step such as an injection)."""
    exponent: float = Field(description="b in Sigma_s ~ I^b.")
    physically_plausible: bool = Field(
        True, description="False when b lies outside 0-0.5 (the range double-layer theory allows) "
                          "by more than 2 sigma, or ran to its bound: a sign of biased chargeabilities.")
    exponent_std: Optional[float] = None
    surface_conductance_at_first_stage_s: float
    calibration_labels: List[str]
    chi_square: float
    n_residuals: int
    sigma_from_constant: Optional[float] = Field(
        None, description="(b - 0) / std: how strongly the data reject a salinity-independent Sigma_s."
    )
    sigma_from_sqrt: Optional[float] = Field(
        None, description="(b - 0.5) / std: how strongly they reject Sigma_s ~ sqrt(I)."
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class PooledSurfaceSalinityExponent(BaseModel):
    """One b from several fits that share a sediment (inverse-variance weighted)."""
    exponent: float = Field(description="Pooled b in Sigma_s ~ I^b.")
    exponent_std: float = Field(description="1-sigma; inflated by sqrt(chi2/dof) when the fits disagree.")
    used_labels: List[str]
    excluded_labels: List[str] = Field(
        default_factory=list, description="Fits left out: no error, or an error above max_exponent_std.")
    chi_square: float = Field(description="Scatter of the used fits about the pooled value.")
    degrees_of_freedom: int
    consistent: bool = Field(description="False when chi2/dof > 2: the fits disagree beyond their errors.")
    residual_sigma: Dict[str, float] = Field(
        default_factory=dict, description="Each used fit's distance from the pooled value, in its own sigma.")
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class VerdictCombination(BaseModel):
    budget_verdict: str
    fluid_only_verdict: str
    count: int


class StageFluidRobustness(BaseModel):
    """How often each verdict survives the stage fluids' own uncertainty, the
    surface-salinity exponent and the choice of reference stage."""
    n_runs: int
    fluid_shifts_sigma: List[float] = Field(
        description="Every stage's fluid moved together by this many of its own sigma.")
    exponents: List[float]
    reference_labels: List[str]
    combinations: List[VerdictCombination]
    budget_verdicts: Dict[str, float]
    fluid_only_verdicts: Dict[str, float]
    leading_budget_verdict: str
    leading_fluid_only_verdict: str
    budget_robust: bool = Field(description="The leading budget verdict holds in >= 90% of runs.")
    fluid_only_robust: bool = Field(description="The leading fluid-only verdict holds in >= 90% of runs.")
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class StageErrorTolerance(BaseModel):
    label: str
    chargeability: float
    chargeability_std: float
    residual_sigma_at_stated_error: Optional[float]
    flip_factor: Optional[float] = Field(
        None, description="Error multiple at which this stage falls within 2 sigma of the fluid-only "
                          "prediction. None if it is already within, or still outside at max_factor.")
    repeatability_threshold_fraction: Optional[float] = Field(
        None, description="flip_factor x std / m: the relative repeatability of m below which this "
                          "stage's departure from the fluid survives.")


class ChargeabilityErrorTolerance(BaseModel):
    """How much larger the chargeability errors can be before the fluid-only verdict changes."""
    reference_label: str
    verdict_at_stated_error: str
    stages: List[StageErrorTolerance]
    verdict_flip_factor: Optional[float] = Field(
        None, description="Error multiple at which the verdict turns to fluid_explains; None if it "
                          "starts there or holds to max_factor.")
    verdict_repeatability_threshold_fraction: Optional[float] = Field(
        None, description="Relative repeatability of m at the stage that holds out longest.")
    max_factor: float
    empirical_factor: Optional[float] = Field(
        None, description="From near-repeat stage pairs: sqrt(mean z^2), at least 1. An upper reading "
                          "when the pairs may hold real change.")
    near_repeat_sigma: Dict[str, float] = Field(default_factory=dict)
    verdict_at_empirical_factor: Optional[str] = None
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Cation-exchange reactive transport (ZnBr2 column; Strobel et al. 2025 model
# structure). Inputs and outputs are typed so no free-form dictionaries pass
# between stages.
# ---------------------------------------------------------------------------


class InflowSegment(BaseModel):
    """A constant inflow composition held for a duration (s)."""
    duration_s: float = Field(gt=0, description="Duration of this segment (s).")
    concentrations_mmol_l: Dict[str, float] = Field(
        description="Inflow concentration per species (mmol/L). Species absent here are zero."
    )


class CationExchangeInput(BaseModel):
    """Column, sorption and transport parameters for one injection experiment."""
    species: List[str] = Field(description="Transported species, e.g. ['Br', 'Na', 'Me', 'Zn'].")
    charges: Dict[str, int] = Field(description="Charge per species; 0 for the inert tracer.")
    sorbing: List[str] = Field(description="Species that sorb by cation exchange (charge > 0).")
    initial_concentrations_mmol_l: Dict[str, float]
    background: InflowSegment = Field(description="Composition after the injection segments.")
    injection: List[InflowSegment] = Field(description="Piecewise-constant injection history, in order.")
    flow_ml_h: float = Field(gt=0, description="Volumetric flow rate (mL/h).")
    column_length_m: float = Field(gt=0)
    column_radius_m: float = Field(gt=0)
    porosity: float = Field(gt=0, lt=1)
    dispersivity_m: float = Field(ge=0)
    molecular_diffusion_m2_s: float = Field(ge=0)
    solid_density_g_cm3: float = Field(gt=0)
    smax_mmol_g: float = Field(gt=0, description="Total exchange-site density (mmol_e/g).")
    half_saturation_mmol_l: Dict[str, float] = Field(
        description="K per sorbing species (mmol/L); k_sorb = k_desorb / K."
    )
    k_desorb_s: Dict[str, float] = Field(description="First-order desorption rate per sorbing species (1/s).")
    k_precip_s: Dict[str, float] = Field(
        default_factory=dict,
        description="First-order precipitation rate of aqueous species (1/s); empty for none.",
    )
    n_cells: int = Field(default=180, ge=10, description="Finite-volume cells along the column.")
    observation_times_s: List[float] = Field(description="Times (s from injection start) to report.")
    max_wall_time_s: float = Field(
        default=300.0, gt=0,
        description="Hard limit on solver wall time (s). Very fast sorption (k_desorb/K of order "
                    "100 /s) makes the system stiff enough to stall; past the limit the run stops "
                    "and solver_status is 'timeout'.",
    )
    observation_positions_m: List[float] = Field(
        default_factory=list,
        description="Distances from the inlet (m) at which to report pore-water and sorbed "
                    "concentrations over time, e.g. SIP electrode-pair centres. Empty for outflow only.",
    )


class CationExchangeResult(BaseModel):
    """Outflow breakthrough and final solid state from one simulation."""
    observation_times_s: List[float]
    outflow_mmol_l: Dict[str, List[float]] = Field(description="Outflow concentration per species at the observation times.")
    final_sorbed_mmol_g: Dict[str, float]
    positions_m: List[float] = Field(default_factory=list, description="Echo of observation_positions_m.")
    aqueous_at_positions_mmol_l: Dict[str, List[List[float]]] = Field(
        default_factory=dict,
        description="Pore-water concentration per species, indexed [position][time].",
    )
    sorbed_at_positions_mmol_g: Dict[str, List[List[float]]] = Field(
        default_factory=dict,
        description="Sorbed concentration per sorbing species, indexed [position][time].",
    )
    mass_balance_error: float = Field(description="Relative error in total species mass over the run.")
    pore_volumes_run: float
    solver_status: str
    warnings: List[str] = Field(default_factory=list)


class SipReferenceCalibration(BaseModel):
    """Pore-scale electrical model pinned to one measured reference state (e.g. pre-injection)."""
    mean_pore_radius_m: float = Field(description="Radius whose predicted tau_peak equals the measured tau.")
    pore_radius_std_fraction: float
    surface_diffusivity_m2_s: float
    surface_conductance_ref_s: float = Field(description="Sigma_s that reproduces the measured chargeability.")
    reference_fluid_conductivity_s_m: float
    reference_ionic_strength_mol_l: float
    reference_tau_s: float
    reference_c: float
    reference_chargeability: float
    formation_factor: float = Field(description="sigma_w / sigma_0 at the reference (surface term neglected).")
    porosity: float


class SipColumnPrediction(BaseModel):
    """sigma'' predicted from the column state (fluid and exchange sites) over time."""
    frequency_hz: float
    times_s: List[float]
    surface_conductance_s: List[float]
    chargeability: List[float]
    sigma0_us_cm: List[float]
    sigma_imag_us_cm: List[float]
    delta_sigma_imag_us_cm: List[float] = Field(description="Minus the value at the reference state.")
    sorbed_sensitivity: Dict[str, float] = Field(description="kappa_j used: relative Sigma_s change per unit site fraction.")
    salinity_exponent: float
    tau_salinity_exponent: float = 0.0
    surface_relaxation_time_s: float = Field(
        default=0.0, description="t_s in dSigma_s/dt = (Sigma_s,eq - Sigma_s) / t_s; 0 is instantaneous equilibrium.")
    segment_positions_m: List[float] = Field(
        default_factory=list,
        description="Positions averaged in series over the electrode segment; empty for a point prediction. "
                    "With a segment, surface_conductance_s, chargeability and sigma0_us_cm are segment means.")


class SorbedSurfaceSensitivityFit(BaseModel):
    """kappa_j fitted to an observed Delta-sigma'' series, with the fluid-only alternative for comparison."""
    sensitivity: Dict[str, float]
    sensitivity_std: Dict[str, Optional[float]]
    at_bound: List[str]
    rmse_us_cm: float
    rmse_fluid_only_us_cm: float = Field(description="Same prediction with every kappa = 0.")
    n_points: int
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class TauSalinityFit(BaseModel):
    """q in tau = tau_ref (sigma_w / sigma_w,ref)^-q, from a measured tau series."""
    exponent_q: float
    exponent_q_std: float = Field(description="Widened for lag-1 autocorrelation of the residuals.")
    n_sweeps: int
    rms_log_residual: float
    lag1_autocorrelation: float
    limitations: List[str] = Field(default_factory=list)


class SipSpectralCalibration(BaseModel):
    """Pore-scale model with a lognormal relaxation-time distribution, pinned to a measured reference spectrum."""
    median_pore_radius_m: float = Field(description="Effective median radius exp(mean ln r); with D_eff it sets the relaxation times.")
    ln_width: float = Field(description="Standard deviation of ln(radius); tau = r^2 / (2 D_eff) spans 2x as many log units.")
    surface_diffusivity_m2_s: float
    surface_conductance_ref_s: float
    reference_fluid_conductivity_s_m: float
    reference_ionic_strength_mol_l: float
    formation_factor: float = Field(description="sigma_w / sigma_0 at the reference (surface term neglected).")
    reference_sigma0_us_cm: float
    frequencies_used_hz: List[float]
    frequencies_excluded_hz: List[float] = Field(
        default_factory=list, description="Measured frequencies above max_frequency_hz, excluded from the calibration (QC).")
    rmse_us_cm: float = Field(description="Misfit of the reference spectrum over the frequencies used.")
    width_fixed: bool = False
    warnings: List[str] = Field(default_factory=list)
    n_populations: int = Field(1, description="1 or 2 lognormal radius populations.")
    second_median_pore_radius_m: Optional[float] = Field(None, description="Population 2 (the larger median radius).")
    second_ln_width: Optional[float] = None
    second_fraction: float = Field(0.0, description="Weight of population 2 in the polarization sum.")
    distribution: Literal["lognormal", "cole_cole"] = Field(
        "lognormal", description="Shape of the radius distribution; for cole_cole, ln_width is the Cole-Cole exponent c.")


class SipSpectrumPrediction(BaseModel):
    """sigma''(f, t) predicted from the column state with a relaxation-time distribution."""
    frequency_hz: List[float]
    times_s: List[float]
    sigma_imag_us_cm: List[List[float]] = Field(description="[time][frequency].")
    delta_sigma_imag_us_cm: List[List[float]] = Field(description="[time][frequency], minus the model at the reference state.")
    surface_conductance_s: List[float]
    sigma0_us_cm: List[float]
    sorbed_sensitivity: Dict[str, float]
    salinity_exponent: float
    tau_salinity_exponent: float
    surface_relaxation_time_s: float = 0.0
    tau_salinity_exponent_below: Optional[float] = None
    tau_site_sensitivity: Dict[str, float] = Field(default_factory=dict)
    tau_relaxation_time_s: float = 0.0
    sigma0_source: str = Field(default="fluid", description="'fluid' (sigma_w / F) or 'measured' (sigma' input).")
