"""SIP mechanistic interpretation: couples pore-network geometry with PHREEQC geochemistry.

Produces a full mechanistic narrative explaining an observed SIP spectrum in terms
of physical mechanisms:
  1. fluid_sigma_dominated   — bulk ionic conductivity drives σ_real; IP signal is background
  2. surface_polarization    — EDL polarisation at pore/grain surfaces; τ matches pore size
  3. pore_length_scale_change — τ shifts without m change; pore geometry evolving over time
  4. redox_mineral_surface   — conductive mineral surfaces (FeS, pyrite) add electronic IP
  5. artifact_dominated      — electrode effects, EM coupling

No LLM calls. All thresholds are based on published literature.
References: same as openpnm_tools.py plus Slater & Lesmes (2002).
"""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np

from src.schema import MechanismScore, SipGeochemCouplingResult, SipMechanismInterpretation, SipParameterEstimate

logger = logging.getLogger(__name__)

_OUTPUT_DIR = os.environ.get("MODELING_OUTPUT_DIR") or None

# Thresholds
_DU_HIGH = 0.1              # Dukhin number > this → surface polarization dominates
_TAU_SHIFT_DECADES = 0.3    # significant pore geometry change
_M_STABLE_REL = 0.3         # relative m change considered "stable" (not changing)
_M_MIN_IP = 0.02            # minimum chargeability for meaningful IP signal
_SIGMA_IMAG_RATIO = 0.02    # σ_imag/σ_real > this → IP signal above noise
_FLUID_CHANGE_REL = 0.2     # relative fluid conductivity change considered "large"

# Declared provenance of a pore-fluid conductivity / ionic strength. "measured" is an
# instrument reading on this column's water; "phreeqc_derived" is PHREEQC's specific
# conductance for a supplied composition (a model of the influent, not of the column);
# "nominal" is the batch recipe. They do not carry equal interpretive weight, so the
# result records which one was used instead of leaving a bare number.
# Agreement window for hypothesis_supported, in decades of log10(tau).
# The schema has always documented this as "within a factor of 3"; the code
# tested abs(difference) < 1.0, which is a factor of 10. A factor-of-10 window
# calls almost any pair of shifts consistent, so the documented contract is the
# one kept here. log10(3) = 0.477.
_TAU_AGREEMENT_DECADES = float(np.log10(3.0))

_FLUID_CHEMISTRY_SOURCES = frozenset(
    {"measured", "phreeqc_derived", "nominal", "unspecified"}
)

# Mineral pe stability windows at pH ~ 7  (pe_min, pe_max); None = unbounded
_MINERAL_PE_STABILITY: Dict[str, tuple] = {
    "Mackinawite":   (None, 0.0),
    "Pyrite":        (None, 0.0),
    "Greigite":      (None, 0.5),
    "Siderite":      (-4.0, 0.0),
    "Goethite":      (2.0, None),
    "Ferrihydrite":  (2.0, None),
    "Lepidocrocite": (2.0, None),
}

_CONDUCTIVE_MINERALS = {"Mackinawite", "Pyrite", "Greigite"}

# τ ranges for precipitating minerals (s); derived from literature grain-size ranges
_MINERAL_TAU_RANGES: Dict[str, tuple] = {
    "Mackinawite":   (4e-4, 3.8e-2),
    "Pyrite":        (3.8e-2, 15.0),
    "Greigite":      (1e-3, 1e-1),
    "Goethite":      (4e-6, 1e-2),
    "Ferrihydrite":  (4e-8, 1e-4),
    "Siderite":      (1e-2, 1.0),
}


def _save_output(label: str, data: dict) -> Optional[str]:
    if not _OUTPUT_DIR:
        return None
    out_dir = Path(_OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{label}.json"
    path.write_text(json.dumps(data, indent=2))
    return str(path)


def interpret_sip_mechanism(
    # Observed SIP parameters from Cole-Cole fitting
    observed_tau_s: Optional[float] = None,
    observed_chargeability: Optional[float] = None,
    observed_sigma_imag_peak_us_cm: Optional[float] = None,
    observed_sigma_real_sm: Optional[float] = None,
    # Time-series: previous measurement (optional)
    prev_tau_s: Optional[float] = None,
    prev_chargeability: Optional[float] = None,
    # Geochemical context from PHREEQC
    supersaturated_minerals: Optional[List[str]] = None,
    saturation_indices: Optional[Dict[str, float]] = None,
    pe: Optional[float] = None,
    ionic_strength_mol_l: Optional[float] = None,
    fluid_conductivity_sm: Optional[float] = None,
    surface_diffusivity_m2_s: Optional[float] = None,
    prev_fluid_conductivity_sm: Optional[float] = None,
    # Pore network geometry
    mean_pore_radius_m: Optional[float] = None,
    porosity: Optional[float] = None,
    specific_surface_area_m2m3: Optional[float] = None,
    # Pydantic SipParameterEstimate from estimate_sip_parameters (optional shortcut)
    sip_parameter_estimate: Optional[dict] = None,
    output_label: Optional[str] = None,
) -> SipMechanismInterpretation:
    """Synthesise geochemical and pore-network evidence to explain the SIP response.

    Parameters
    ----------
    observed_tau_s : measured Cole-Cole relaxation time (s).
    observed_chargeability : measured chargeability m (dimensionless).
    observed_sigma_imag_peak_us_cm : measured peak imaginary conductivity (µS/cm).
    observed_sigma_real_sm : measured real conductivity at low frequency (S/m).
    prev_tau_s, prev_chargeability : previous time-point values for trend analysis.
    supersaturated_minerals : list of minerals with SI > 0 from PHREEQC.
    saturation_indices : {mineral: SI} dict from PHREEQC.
    pe : equilibrium pe from PHREEQC.
    ionic_strength_mol_l : ionic strength (mol/L).
    fluid_conductivity_sm : current fluid electrical conductivity (S/m).
    prev_fluid_conductivity_sm : previous fluid conductivity for trend analysis.
    mean_pore_radius_m : mean pore radius (m) from pore-network model.
    porosity : bulk porosity.
    specific_surface_area_m2m3 : Sp from pore-network model.
    sip_parameter_estimate : pre-computed SipParameterEstimate.model_dump() (optional).
    output_label : if set, write result JSON to MODELING_OUTPUT_DIR.
    """
    supersaturated = [m.strip() for m in (supersaturated_minerals or [])]
    si_dict = saturation_indices or {}
    scores: List[MechanismScore] = []

    # ------------------------------------------------------------------ #
    # 1. Fluid-sigma dominated                                             #
    # ------------------------------------------------------------------ #
    fluid_ev: List[str] = []
    fluid_diag: Dict[str, float] = {}
    fluid_active = False
    fluid_conf = "low"

    sigma_imag_over_real = None
    if observed_sigma_imag_peak_us_cm and observed_sigma_real_sm and observed_sigma_real_sm > 0:
        sigma_imag_S_m = observed_sigma_imag_peak_us_cm * 1e-6 * 100.0  # µS/cm → S/m
        sigma_imag_over_real = sigma_imag_S_m / observed_sigma_real_sm
        fluid_diag["sigma_imag_over_sigma_real"] = round(sigma_imag_over_real, 4)
        if sigma_imag_over_real < _SIGMA_IMAG_RATIO:
            fluid_active = True
            fluid_conf = "high"
            fluid_ev.append(
                f"σ_imag/σ_real = {sigma_imag_over_real:.3f} < {_SIGMA_IMAG_RATIO}: "
                "IP signal is below 2% of bulk conductance; fluid response likely dominates."
            )

    if fluid_conductivity_sm and prev_fluid_conductivity_sm:
        delta_sigma_rel = abs(fluid_conductivity_sm - prev_fluid_conductivity_sm) / max(
            prev_fluid_conductivity_sm, 1e-9
        )
        fluid_diag["fluid_conductivity_change_rel"] = round(delta_sigma_rel, 4)
        if delta_sigma_rel > _FLUID_CHANGE_REL:
            fluid_active = True
            fluid_conf = "high" if fluid_conf == "high" else "medium"
            fluid_ev.append(
                f"Fluid conductivity changed by {delta_sigma_rel * 100:.1f}% between measurements; "
                "this alone can explain bulk σ_real shifts."
            )
    elif fluid_conductivity_sm:
        fluid_ev.append(
            f"Fluid conductivity = {fluid_conductivity_sm*1000:.2f} mS/cm; "
            "prior time point unavailable for trend analysis."
        )

    scores.append(MechanismScore(
        mechanism="fluid_sigma_dominated",
        is_active=fluid_active,
        confidence=fluid_conf,
        evidence=fluid_ev or ["Insufficient data to evaluate fluid-dominated response."],
        diagnostic_values=fluid_diag,
    ))

    # ------------------------------------------------------------------ #
    # 2. Surface polarisation                                              #
    # ------------------------------------------------------------------ #
    surf_ev: List[str] = []
    surf_diag: Dict[str, float] = {}
    surf_active = False
    surf_conf = "low"

    if observed_chargeability and observed_chargeability > _M_MIN_IP:
        surf_active = True
        surf_ev.append(f"Observed chargeability m = {observed_chargeability:.3f} > {_M_MIN_IP}: IP signal present.")

    # Dukhin number check
    if mean_pore_radius_m and fluid_conductivity_sm and sip_parameter_estimate:
        Sigma_s = sip_parameter_estimate.get("surface_conductance_S")
        if Sigma_s and fluid_conductivity_sm > 0:
            Du = Sigma_s / (fluid_conductivity_sm * mean_pore_radius_m)
            surf_diag["dukhin_number"] = round(Du, 4)
            if Du > _DU_HIGH:
                surf_active = True
                surf_conf = "high"
                surf_ev.append(
                    f"Dukhin number Du = {Du:.3f} > {_DU_HIGH}: "
                    "surface conductance > bulk conductance per pore radius; "
                    "EDL surface polarisation is expected to dominate."
                )
            else:
                surf_ev.append(f"Dukhin number Du = {Du:.3f} < {_DU_HIGH}: moderate surface-polarisation contribution.")

    # τ consistency with pore size
    if observed_tau_s and mean_pore_radius_m:
        # D_eff is a calibration value, so the comparison below is only as
        # meaningful as the one in force. Take the caller's when given.
        from tools.openpnm_tools import _D_EFF_M2_S, require_positive_calibration

        d_eff = _D_EFF_M2_S if surface_diffusivity_m2_s is None else surface_diffusivity_m2_s
        require_positive_calibration(surface_diffusivity_m2_s=d_eff)
        tau_pred = mean_pore_radius_m**2 / (2.0 * d_eff)
        ratio_decades = abs(np.log10(observed_tau_s / tau_pred))
        surf_diag["tau_pred_s"] = round(tau_pred, 6)
        surf_diag["tau_obs_s"] = round(observed_tau_s, 6)
        surf_diag["tau_match_decades"] = round(ratio_decades, 3)
        surf_diag["surface_diffusivity_m2_s_used"] = d_eff
        if ratio_decades < 0.5:
            surf_conf = "high" if surf_active else "medium"
            surf_ev.append(
                f"Observed τ = {observed_tau_s*1e3:.2f} ms matches pore-size prediction "
                f"τ_pred = {tau_pred*1e3:.2f} ms (within {ratio_decades:.2f} decades): "
                "EDL relaxation at pore scale is consistent."
            )
        else:
            surf_ev.append(
                f"Observed τ = {observed_tau_s*1e3:.2f} ms deviates from pore-size prediction "
                f"τ_pred = {tau_pred*1e3:.2f} ms by {ratio_decades:.2f} decades."
            )

    if not surf_ev:
        surf_ev.append("Insufficient pore geometry or SIP data to evaluate surface polarisation.")

    scores.append(MechanismScore(
        mechanism="surface_polarization",
        is_active=surf_active,
        confidence=surf_conf,
        evidence=surf_ev,
        diagnostic_values=surf_diag,
    ))

    # ------------------------------------------------------------------ #
    # 3. Pore length-scale change                                          #
    # ------------------------------------------------------------------ #
    pore_ev: List[str] = []
    pore_diag: Dict[str, float] = {}
    pore_active = False
    pore_conf = "low"

    if observed_tau_s and prev_tau_s and prev_tau_s > 0:
        tau_shift = abs(np.log10(observed_tau_s / prev_tau_s))
        pore_diag["tau_shift_decades"] = round(tau_shift, 3)
        if tau_shift > _TAU_SHIFT_DECADES:
            pore_active = True
            pore_conf = "medium"
            pore_ev.append(
                f"τ shifted by {tau_shift:.2f} decades between measurements; "
                "implies pore geometry is evolving (precipitation, dissolution, biofilm)."
            )
            # Check if m is stable while τ shifts → pure geometry change
            if observed_chargeability and prev_chargeability and prev_chargeability > 1e-6:
                m_rel_change = abs(observed_chargeability - prev_chargeability) / prev_chargeability
                pore_diag["m_relative_change"] = round(m_rel_change, 4)
                if m_rel_change < _M_STABLE_REL:
                    pore_conf = "high"
                    pore_ev.append(
                        f"Chargeability m changed by only {m_rel_change * 100:.1f}% "
                        "while τ shifted significantly: consistent with pore-size change "
                        "without new mineral surface area."
                    )

    if not pore_ev:
        pore_ev.append("No prior time point or τ shift too small to assess pore-length-scale change.")

    scores.append(MechanismScore(
        mechanism="pore_length_scale_change",
        is_active=pore_active,
        confidence=pore_conf,
        evidence=pore_ev,
        diagnostic_values=pore_diag,
    ))

    # ------------------------------------------------------------------ #
    # 4. Redox mineral surface (conductive mineral IP)                     #
    # ------------------------------------------------------------------ #
    redox_ev: List[str] = []
    redox_diag: Dict[str, float] = {}
    redox_active = False
    redox_conf = "low"

    conductive_supersaturated = [m for m in supersaturated if m in _CONDUCTIVE_MINERALS]
    if conductive_supersaturated:
        redox_ev.append(
            f"PHREEQC predicts supersaturation of conductive minerals: "
            f"{', '.join(conductive_supersaturated)}. "
            "These can produce electronic-path IP in addition to EDL polarisation."
        )
        redox_active = True
        redox_conf = "medium"

        # Check pe consistency with mineral stability
        if pe is not None:
            for mineral in conductive_supersaturated:
                pe_range = _MINERAL_PE_STABILITY.get(mineral)
                if pe_range:
                    pe_min, pe_max = pe_range
                    in_stability = (
                        (pe_min is None or pe >= pe_min) and
                        (pe_max is None or pe <= pe_max)
                    )
                    redox_diag[f"{mineral}_pe_in_stability"] = float(in_stability)
                    if in_stability:
                        redox_conf = "high"
                        redox_ev.append(
                            f"pe = {pe:.2f} is within stability field of {mineral}: "
                            "thermodynamically consistent with precipitation."
                        )
                    else:
                        redox_ev.append(
                            f"pe = {pe:.2f} is OUTSIDE the expected stability field of {mineral}: "
                            "saturation index should be interpreted cautiously."
                        )

    # τ range check for conductive minerals
    if observed_tau_s and conductive_supersaturated:
        for mineral in conductive_supersaturated:
            tau_range = _MINERAL_TAU_RANGES.get(mineral)
            if tau_range:
                tau_min, tau_max = tau_range
                if tau_min <= observed_tau_s <= tau_max:
                    redox_ev.append(
                        f"Observed τ = {observed_tau_s*1e3:.2f} ms falls within the expected "
                        f"range for {mineral} grain-size IP ({tau_min*1e3:.1f}–{tau_max*1e3:.1f} ms)."
                    )
                    redox_conf = "high"
                else:
                    redox_ev.append(
                        f"Observed τ = {observed_tau_s*1e3:.2f} ms is outside the expected "
                        f"τ range for {mineral} ({tau_min*1e3:.1f}–{tau_max*1e3:.1f} ms)."
                    )

    if not redox_ev:
        redox_ev.append(
            "No conductive minerals supersaturated in PHREEQC results; "
            "electronic-path IP mechanism is not supported."
        )

    scores.append(MechanismScore(
        mechanism="redox_mineral_surface",
        is_active=redox_active,
        confidence=redox_conf,
        evidence=redox_ev,
        diagnostic_values=redox_diag,
    ))

    # ------------------------------------------------------------------ #
    # 5. Artifact dominated                                                #
    # ------------------------------------------------------------------ #
    artifact_ev: List[str] = ["Artifact assessment: no artifact QC flags were passed."]
    scores.append(MechanismScore(
        mechanism="artifact_dominated",
        is_active=False,
        confidence="low",
        evidence=artifact_ev,
        diagnostic_values={},
    ))

    # ------------------------------------------------------------------ #
    # Dominant mechanism selection                                         #
    # ------------------------------------------------------------------ #
    active_high = [s for s in scores if s.is_active and s.confidence == "high"]
    active_any = [s for s in scores if s.is_active]

    if active_high:
        dominant = active_high[0].mechanism
        secondary = [s.mechanism for s in active_high[1:]] + [
            s.mechanism for s in active_any if s.confidence != "high"
        ]
    elif active_any:
        dominant = active_any[0].mechanism
        secondary = [s.mechanism for s in active_any[1:]]
    else:
        dominant = "undetermined"
        secondary = []

    # ------------------------------------------------------------------ #
    # Overall narrative                                                    #
    # ------------------------------------------------------------------ #
    sip_est: Optional[SipParameterEstimate] = None
    if sip_parameter_estimate:
        try:
            sip_est = SipParameterEstimate(**sip_parameter_estimate)
        except Exception:
            pass

    pore_contribution = (
        f"Pore-network model (r_mean = {mean_pore_radius_m*1e6:.1f} µm): "
        + (sip_est.interpretation if sip_est else "no pore-network estimate provided.")
    ) if mean_pore_radius_m else "No pore-network geometry provided."

    geochem_contribution = (
        "PHREEQC geochemistry: "
        + (
            f"SI > 0 for {', '.join(supersaturated)}. "
            if supersaturated else "no minerals are supersaturated. "
        )
        + (f"Ionic strength = {ionic_strength_mol_l:.4f} mol/L. " if ionic_strength_mol_l else "")
        + (f"pe = {pe:.2f}." if pe is not None else "")
    )

    overall = (
        f"Dominant mechanism: {dominant.replace('_', ' ')}. "
        + (f"Secondary: {', '.join(s.replace('_',' ') for s in secondary)}. " if secondary else "")
        + f"{pore_contribution} {geochem_contribution}"
    )

    limitations = [
        "Saturation index > 0 is a necessary but not sufficient condition for precipitation; "
        "kinetics and induction periods are not modelled.",
        "Pore-network geometry is based on assumed lognormal distributions; "
        "calibrate against mercury intrusion or XCT data for site-specific results.",
        "Solid-phase confirmation (SEM-EDX, XRD) is required for definitive mineral identification.",
        "Fluid conductivity is always a potential confounder for bulk σ_real changes.",
    ]

    confidence_overall = (
        "high" if active_high else "medium" if active_any else "low"
    )

    result = SipMechanismInterpretation(
        dominant_mechanism=dominant,
        secondary_mechanisms=secondary,
        mechanism_scores=scores,
        pore_network_contribution=pore_contribution,
        geochemical_contribution=geochem_contribution,
        sip_parameter_estimates=sip_est,
        overall_interpretation=overall,
        limitations=limitations,
        confidence=confidence_overall,
    )

    if output_label:
        _save_output(f"mechanism_{output_label}", result.model_dump())

    return result


def couple_phreeqc_to_sip(
    mineral: str,
    moles_precipitated_mol_l: float,
    baseline_pore_radius_m: float,
    baseline_pore_radius_std_m: float,
    baseline_porosity: float,
    fluid_conductivity_sm: Optional[float] = None,
    ionic_strength_mol_l: Optional[float] = None,
    fluid_chemistry_source: Optional[str] = None,
    surface_conductance_precipitate_s: Optional[float] = None,
    surface_diffusivity_m2_s: Optional[float] = None,
    surface_conductance_ref_s: Optional[float] = None,
    surface_conductance_ref_ionic_strength_mol_l: Optional[float] = None,
    observed_prev_tau_s: Optional[float] = None,
    observed_curr_tau_s: Optional[float] = None,
    output_label: Optional[str] = None,
) -> SipGeochemCouplingResult:
    """Quantitative forward model: PHREEQC precipitation amount → predicted SIP shift.

    Converts moles precipitated (from element mass balance in simulate_equilibrium_precipitation)
    into a pore-wall volume fraction using the mineral's molar volume, then feeds that through
    simulate_mineral_precipitation_effect to predict changes in Cole-Cole τ and chargeability.
    Compares the prediction against observed Cole-Cole parameters if provided.

    Parameters
    ----------
    mineral : mineral name (e.g. "Mackinawite"). Must be in the known molar volume table.
    moles_precipitated_mol_l : mol/L precipitated from element mass balance.
    baseline_pore_radius_m : mean pore radius before precipitation (m).
    baseline_pore_radius_std_m : std of pore radius before precipitation (m).
    baseline_porosity : bulk porosity before precipitation (dimensionless, 0–1).
    fluid_conductivity_sm : pore-fluid electrical conductivity (S/m). Required — there is
        no sensible default, and the previous one (0.1 S/m) was a factor of 8 high for a
        1 mM NaCl column. Take it from a measured effluent conductivity where one exists,
        otherwise from `final_aqueous_state.fluid_conductivity_S_m` of
        simulate_equilibrium_precipitation, which PHREEQC computes for the same water.
    ionic_strength_mol_l : ionic strength (mol/L). Required, same reasoning; PHREEQC
        reports it as `final_aqueous_state.ionic_strength_mol_L`.
    fluid_chemistry_source : where the two values above came from — "measured",
        "phreeqc_derived", or "nominal". Recorded in the result so a reader can tell a
        measurement from a model; omitting it records "unspecified" and adds a limitation.
    surface_conductance_precipitate_s : Σs of the new mineral surface (S); None → ionic scaling.
    observed_prev_tau_s : Cole-Cole τ at the earlier time point (s), for comparison.
    observed_curr_tau_s : Cole-Cole τ at the current time point (s), for comparison.
    output_label : if set, write result JSON to MODELING_OUTPUT_DIR.
    """
    from tools.phreeqc_tools import MINERAL_MOLAR_VOLUMES_M3_MOL
    from tools.openpnm_tools import (
        estimate_sip_parameters,
        require_fluid_chemistry,
        simulate_mineral_precipitation_effect,
    )

    require_fluid_chemistry(fluid_conductivity_sm, ionic_strength_mol_l)

    source = fluid_chemistry_source or "unspecified"
    if source not in _FLUID_CHEMISTRY_SOURCES:
        raise ValueError(
            f"fluid_chemistry_source must be one of {sorted(_FLUID_CHEMISTRY_SOURCES)}, "
            f"got {fluid_chemistry_source!r}."
        )

    # Molar volume
    Vm = MINERAL_MOLAR_VOLUMES_M3_MOL.get(mineral)
    if Vm is None:
        raise ValueError(
            f"Mineral '{mineral}' not in molar volume table. "
            f"Known minerals: {sorted(MINERAL_MOLAR_VOLUMES_M3_MOL)}"
        )

    # Volume fraction = mol/L × m³/mol × 1000 L/m³ × 1/porosity
    # mol/L × m³/mol = m³/L = 1e-3 m³/m³ (since 1 L = 1e-3 m³)
    volume_fraction_uncapped = moles_precipitated_mol_l * Vm * 1000.0 / baseline_porosity

    # A precipitate cannot occupy more than the pore space that holds it. Past
    # that point the three inputs (moles, porosity, molar volume) disagree with
    # each other, and no cap makes them agree: capping to 0.99 used to turn an
    # impossible input into "pore space almost entirely filled" and then report
    # a confident tau shift computed from it, with nothing in the result saying
    # the number came from a cap rather than from the mass balance.
    if volume_fraction_uncapped > 1.0:
        raise ValueError(
            f"{mineral}: {moles_precipitated_mol_l:g} mol/L at Vm = {Vm:g} m3/mol fills "
            f"{volume_fraction_uncapped:.3g} of a pore space of porosity {baseline_porosity:g} — "
            "more than the pore volume. Check that moles_precipitated_mol_l is in mol/L (not "
            "mmol/L) and that baseline_porosity is the porosity of this sample."
        )

    volume_fraction = min(volume_fraction_uncapped, 0.99)
    volume_fraction_capped = volume_fraction < volume_fraction_uncapped
    if volume_fraction_capped:
        logger.warning(
            "%s: volume fraction %.4g capped at 0.99; predicted tau and m rest on the cap.",
            mineral, volume_fraction_uncapped,
        )

    # Baseline SIP estimate
    # Only pass calibration the caller actually set, so the defaults stay in
    # one place (openpnm_tools) instead of being copied here.
    calibration = {
        name: value
        for name, value in (
            ("surface_diffusivity_m2_s", surface_diffusivity_m2_s),
            ("surface_conductance_ref_s", surface_conductance_ref_s),
            (
                "surface_conductance_ref_ionic_strength_mol_l",
                surface_conductance_ref_ionic_strength_mol_l,
            ),
        )
        if value is not None
    }

    baseline_sip = estimate_sip_parameters(
        mean_pore_radius_m=baseline_pore_radius_m,
        std_pore_radius_m=baseline_pore_radius_std_m,
        fluid_conductivity_sm=fluid_conductivity_sm,
        ionic_strength_mol_l=ionic_strength_mol_l,
        porosity=baseline_porosity,
        **calibration,
    )

    # Predicted SIP after precipitation (only meaningful if volume_fraction > 1e-6)
    if volume_fraction > 1e-8:
        precip_effect = simulate_mineral_precipitation_effect(
            mineral=mineral,
            volume_fraction_precipitated=volume_fraction,
            mean_pore_radius_m=baseline_pore_radius_m,
            std_pore_radius_m=baseline_pore_radius_std_m,
            porosity_initial=baseline_porosity,
            fluid_conductivity_sm=fluid_conductivity_sm,
            ionic_strength_mol_l=ionic_strength_mol_l,
            surface_conductance_precipitate_s=surface_conductance_precipitate_s,
            **calibration,
        )
        pred_tau_s = baseline_sip.tau_peak_s * (10.0 ** precip_effect.tau_shift_decades)
        tau_shift_dec = precip_effect.tau_shift_decades
        pred_m = baseline_sip.chargeability_mean + precip_effect.chargeability_change
        m_change = precip_effect.chargeability_change
    else:
        pred_tau_s = baseline_sip.tau_peak_s
        tau_shift_dec = 0.0
        pred_m = baseline_sip.chargeability_mean
        m_change = 0.0

    # Observed shift comparison
    obs_tau_shift: Optional[float] = None
    hypothesis_supported: Optional[bool] = None
    if observed_prev_tau_s and observed_curr_tau_s and observed_prev_tau_s > 0:
        obs_tau_shift = round(float(np.log10(observed_curr_tau_s / observed_prev_tau_s)), 3)
        # Same direction, and within the documented factor of 3.
        same_direction = (tau_shift_dec * obs_tau_shift >= 0)
        within_window = abs(tau_shift_dec - obs_tau_shift) < _TAU_AGREEMENT_DECADES
        hypothesis_supported = bool(same_direction and within_window)

    # Plain-language hypothesis statement
    if moles_precipitated_mol_l < 1e-9:
        stmt = (
            f"No meaningful {mineral} precipitation predicted (< 1 nmol/L). "
            "The SIP response cannot be attributed to this mineral under these conditions."
        )
    elif volume_fraction < 1e-5:
        stmt = (
            f"{mineral} precipitation ({moles_precipitated_mol_l*1e6:.2f} µmol/L, "
            f"Vf = {volume_fraction:.2e}) is too small to detectably shift the SIP response "
            f"(predicted Δlog10τ = {tau_shift_dec:+.3f} decades)."
        )
    elif hypothesis_supported is True:
        stmt = (
            f"SUPPORTED: {mineral} precipitation ({moles_precipitated_mol_l*1e6:.2f} µmol/L) "
            f"predicts Δlog10τ = {tau_shift_dec:+.3f} decades, consistent with the observed "
            f"shift of {obs_tau_shift:+.3f} decades. Geochemical precipitation is a plausible "
            f"explanation for the temporal SIP change."
        )
    elif hypothesis_supported is False:
        mismatch_reason = "opposite direction" if (tau_shift_dec * obs_tau_shift < 0) else "magnitude mismatch"
        stmt = (
            f"NOT SUPPORTED: {mineral} precipitation ({moles_precipitated_mol_l*1e6:.2f} µmol/L) "
            f"predicts Δlog10τ = {tau_shift_dec:+.3f} decades, but the observed shift is "
            f"{obs_tau_shift:+.3f} decades — {mismatch_reason}. "
            f"Another mechanism likely dominates."
        )
    else:
        stmt = (
            f"{mineral} precipitation ({moles_precipitated_mol_l*1e6:.2f} µmol/L, "
            f"Vf = {volume_fraction:.2e}) predicts Δlog10τ = {tau_shift_dec:+.3f} decades, "
            f"Δm = {m_change:+.4f}. No observed time-series data provided for comparison."
        )

    limitations = [
        "Volume fraction assumes uniform pore-wall coating; actual precipitation geometry "
        "(grain coating vs pore-throat plugging) affects the SIP response differently.",
        "The element mass balance gives total precipitation but cannot distinguish co-precipitating "
        "minerals sharing the same element (e.g. both Goethite and Mackinawite consume Fe).",
        "Pore-network geometry (baseline_pore_radius_m) must be constrained by independent data "
        "(Hg intrusion, XCT) for quantitative predictions.",
        "Solid-phase confirmation (SEM-EDX, XRD) is required for definitive mineral identification.",
        "Kinetics are not modelled; equilibrium precipitation may overestimate actual amounts at "
        "short experiment timescales.",
    ]
    if volume_fraction_capped:
        limitations.insert(0, (
            f"The computed volume fraction was {volume_fraction_uncapped:.4g}, capped at 0.99 "
            "to keep the pore-network model solvable. The predicted tau and chargeability "
            "below are the response at the cap, not at the computed amount."
        ))

    # Say which water this prediction describes. Everything above is conditional on
    # it, and a reader cannot weigh the result without knowing where it came from.
    if source == "measured":
        limitations.append(
            f"Pore-fluid conductivity {fluid_conductivity_sm:.4g} S/m and ionic strength "
            f"{ionic_strength_mol_l:.4g} mol/L are measured values for this column."
        )
    elif source == "phreeqc_derived":
        limitations.append(
            f"Pore-fluid conductivity {fluid_conductivity_sm:.4g} S/m and ionic strength "
            f"{ionic_strength_mol_l:.4g} mol/L were computed by PHREEQC from a supplied "
            "water composition. That is a model of the influent, not a measurement of the "
            "water in the column, and it cannot capture conductivity drift along the run — "
            "which is the main alternative explanation for a change in the SIP response."
        )
    elif source == "nominal":
        limitations.append(
            f"Pore-fluid conductivity {fluid_conductivity_sm:.4g} S/m and ionic strength "
            f"{ionic_strength_mol_l:.4g} mol/L are nominal values from the batch recipe, "
            "not measurements. Any evolution of the pore water during the experiment is "
            "unaccounted for."
        )
    else:
        limitations.append(
            f"The pore-fluid conductivity ({fluid_conductivity_sm:.4g} S/m) and ionic "
            f"strength ({ionic_strength_mol_l:.4g} mol/L) used here were supplied without "
            "a declared source, so it is not recorded whether they were measured, modelled "
            "or assumed. Pass fluid_chemistry_source to remove this ambiguity."
        )

    result = SipGeochemCouplingResult(
        mineral=mineral,
        moles_precipitated_mol_l=round(moles_precipitated_mol_l, 12),
        molar_volume_m3_mol=Vm,
        volume_fraction_computed=round(volume_fraction, 8),
        volume_fraction_uncapped=round(volume_fraction_uncapped, 8),
        volume_fraction_capped=volume_fraction_capped,
        fluid_conductivity_sm_used=fluid_conductivity_sm,
        ionic_strength_mol_l_used=ionic_strength_mol_l,
        fluid_chemistry_source=source,
        initial_tau_s=round(baseline_sip.tau_peak_s, 8),
        predicted_tau_s=round(pred_tau_s, 8),
        tau_shift_decades=round(tau_shift_dec, 4),
        initial_chargeability=round(baseline_sip.chargeability_mean, 4),
        predicted_chargeability=round(max(0.0, pred_m), 4),
        chargeability_change=round(m_change, 4),
        observed_prev_tau_s=observed_prev_tau_s,
        observed_curr_tau_s=observed_curr_tau_s,
        observed_tau_shift_decades=obs_tau_shift,
        hypothesis_supported=hypothesis_supported,
        hypothesis_statement=stmt,
        limitations=limitations,
    )

    if output_label:
        _save_output(f"coupling_{output_label}", result.model_dump())

    return result
