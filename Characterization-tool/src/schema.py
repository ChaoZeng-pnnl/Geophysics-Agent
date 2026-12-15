"""Pydantic schemas for SIP characterization MCP tool responses."""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class SipSpectrumExport(BaseModel):
    """Exported SIP spectrum arrays, for plotting or further analysis.

    The arrays travel in the result itself, not only in the file at
    ``metadata_path``: that file lives in this service's container and a
    plotting sandbox cannot open it. The caller's artifact store keeps the full
    result out-of-band, so carrying the arrays here costs no model context.
    """
    series: str
    run_id: str
    loop_id_used: int
    metadata_path: Optional[str] = Field(
        None,
        description="Local file the arrays were also written to, when an output "
        "directory is configured. None in the deployed service, and not readable "
        "from a sandbox in any case.",
    )
    n_frequencies: int
    freq_min_hz: float
    freq_max_hz: float
    has_conductivity: bool
    geometric_factor_cm: Optional[float] = Field(
        None, description="Cell constant k used for the conductivity arrays (cm)."
    )
    geometric_factor_source: str = Field(
        "not available", description="Where k came from."
    )
    geometric_factor_warnings: List[str] = Field(
        default_factory=list,
        description="Problems found while resolving k — above all a supplied k that "
        "disagrees with the one recorded for the run at upload, which is the "
        "signature of the k-versus-1/k mix-up and wrong by k^2. State these; they "
        "used to be dropped before reaching any caller.",
    )
    freq_hz: List[float] = Field(default_factory=list)
    impedance_real_ohm: List[float] = Field(default_factory=list)
    impedance_imag_ohm: List[float] = Field(default_factory=list)
    phase_mrad: List[float] = Field(default_factory=list)
    conductivity_real_us_cm: Optional[List[float]] = Field(
        None, description="None when no cell constant was available."
    )
    conductivity_imag_us_cm: Optional[List[float]] = None


class KkCheckResult(BaseModel):
    """Result of a Kramers-Kronig consistency check on a SIP spectrum."""
    loop_id_used: int
    n_total_points: int
    n_valid_points: int
    n_outliers: int
    outlier_frequencies_hz: List[float]
    f_min_hz: float
    f_max_hz: float
    rms_residual_real_pct: float
    rms_residual_imag_pct: float
    passed: bool = Field(
        description="True when no outliers were found and valid-range coverage > 90% of the spectrum."
    )
    geometric_factor_cm: Optional[float] = Field(
        None,
        description="Cell constant k in cm that was resolved for this run (rho = k*R). "
        "None when no cell constant was known.",
    )
    geometric_factor_source: str = Field(
        "not available", description="Where k came from."
    )
    geometric_factor_warnings: List[str] = Field(
        default_factory=list,
        description="Problems found while resolving k — above all a supplied k that "
        "disagrees with the one recorded for the run at upload, which is the "
        "signature of the k-versus-1/k mix-up and wrong by k^2. State these; they "
        "used to be dropped before reaching any caller.",
    )
    metadata_path: Optional[str] = None


class FrequencyExclusion(BaseModel):
    """Frequencies dropped from a spectrum before fitting.

    Trimming to the Kramers-Kronig-valid window is a data exclusion, and an
    invisible one: nothing in the fitted parameters tells a reader that the fit
    saw 22 of 31 points rather than all of them. CLAUDE.md requires that any
    exclusion be logged and that frequency exclusion in particular be recorded
    as a QC flag or human review item, so it is reported here rather than
    applied silently.
    """
    reason: str = Field(description="Why the points were dropped, e.g. 'kramers_kronig_window'")
    n_total: int = Field(description="Points in the spectrum before exclusion")
    n_excluded: int = Field(description="Points dropped")
    excluded_hz: List[float] = Field(description="The dropped frequencies, ascending")
    kept_min_hz: float = Field(description="Lowest frequency retained")
    kept_max_hz: float = Field(description="Highest frequency retained")


class BoundFlag(BaseModel):
    """A fitted parameter that came to rest on one of its optimizer bounds.

    Distinct from a physical-admissibility issue. An admissibility issue means a
    value is outside the allowed range; a bound flag means the value is exactly
    *on* the edge of it, which is what an unconstrained fit looks like. A
    Cole-Cole exponent of 1.000 or a chargeability of 1.000 is admissible and
    still meaningless — the fit wanted to go further and the bound stopped it.
    """
    parameter: str = Field(description="Parameter slot, e.g. 'RQ1.c' or 'CC1.chargeability'")
    kind: str = Field(
        description="'shape' (c, alpha, beta, chargeability) or 'scale' (R, R_inf, Z_dc, tau). "
        "A shape parameter on its bound means the fit is unconstrained and its parameters "
        "are not measurements. A scale parameter on its lower bound means the element "
        "contributes nothing — an over-specified model order, a different problem.",
    )
    value: Optional[float] = Field(description="Fitted value in reported units; None if non-finite")
    edge: str = Field(description="Which edge was reached: 'lower', 'upper', or 'non-finite'")
    bound: Optional[float] = Field(description="The bound value that was reached, in the same units")


class ColeColeElement(BaseModel):
    """One RQ (Cole-Cole / ZARC) element in a series circuit."""
    name: str
    r_ohm: float = Field(description="Polarization resistance (Ohm)")
    tau_s: float = Field(description="Relaxation time constant (seconds)")
    c: float = Field(description="Cole-Cole exponent (0 < c <= 1)")
    r_ohm_std: Optional[float] = Field(
        None, description="1-sigma standard error on r_ohm. None when the fit cannot support one."
    )
    tau_s_std: Optional[float] = Field(
        None, description="1-sigma standard error on tau_s (seconds). None when unavailable."
    )
    c_std: Optional[float] = Field(
        None, description="1-sigma standard error on c. None when unavailable."
    )


class FitMetrics(BaseModel):
    rss: float
    rss_per_point: float
    aic: float
    bic: float
    n_data: int
    k_params: int


class ColeColeResult(BaseModel):
    """Result of fitting a fixed-N series Cole-Cole model."""
    loop_id_used: int
    uncertainties_reported: bool = Field(
        False,
        description="True when per-parameter standard errors were estimable. When False, "
        "the *_std fields are None and no interval should be quoted for these parameters.",
    )
    kk_applied: bool
    n_elements: int
    r_inf_ohm: float
    elements: List[ColeColeElement]
    metrics: FitMetrics
    is_physical: bool
    physical_issues: List[str]
    series: Optional[str] = Field(None, description="Series this fit came from")
    run_id: Optional[str] = Field(
        None,
        description="Measurement actually used. Populated even when the caller omitted "
        "run_id and the tool resolved the most recent run, so a result is always "
        "traceable to a specific measurement.",
    )
    parameters_at_bound: bool = Field(
        False,
        description="True when any fitted parameter came to rest on an optimizer bound. "
        "Such a fit is not a measurement and its parameters must not be reported as one.",
    )
    fit_unconstrained: bool = Field(
        False,
        description="True when a SHAPE parameter (c, alpha, beta, chargeability) rests on its "
        "bound. This is the strong signal: the fit is unconstrained and its parameters must "
        "not be reported as measurements.",
    )
    bound_flags: List[BoundFlag] = Field(
        default_factory=list, description="Per-parameter detail for parameters_at_bound."
    )
    frequency_exclusion: Optional[FrequencyExclusion] = Field(
        None,
        description="Set when the KK window dropped frequencies before fitting. "
        "None means the full measured spectrum was used.",
    )
    geometric_factor_cm: Optional[float] = Field(
        None,
        description="Cell constant k in cm that was resolved for this run (rho = k*R). "
        "None when no cell constant was known.",
    )
    geometric_factor_source: str = Field(
        "not available", description="Where k came from."
    )
    geometric_factor_warnings: List[str] = Field(
        default_factory=list,
        description="Problems found while resolving k — above all a supplied k that "
        "disagrees with the one recorded for the run at upload, which is the "
        "signature of the k-versus-1/k mix-up and wrong by k^2. State these; they "
        "used to be dropped before reaching any caller.",
    )
    metadata_path: Optional[str] = None


class CandidateSummary(BaseModel):
    n_elements: int
    bic: Optional[float]
    rss_per_point: Optional[float]
    is_physical: bool
    physical_issues: List[str]
    fit_failed: bool


class ModelSelectionResult(BaseModel):
    """Result of automatic model order selection via BIC."""
    loop_id_used: int
    kk_applied: bool
    selected_n_elements: int
    max_elements_requested: int = Field(
        0,
        description="max_elements as the caller asked for it.",
    )
    max_elements_considered: int = Field(
        0,
        description="Highest model order actually fitted. Lower than "
        "max_elements_requested when the KK-valid window left too few points to "
        "support the requested order; a selection made over a reduced candidate "
        "set is not evidence that higher orders were rejected.",
    )
    r_inf_ohm: float
    elements: List[ColeColeElement]
    metrics: FitMetrics
    is_physical: bool
    physical_issues: List[str]
    series: Optional[str] = Field(None, description="Series this fit came from")
    run_id: Optional[str] = Field(
        None,
        description="Measurement actually used. Populated even when the caller omitted "
        "run_id and the tool resolved the most recent run, so a result is always "
        "traceable to a specific measurement.",
    )
    parameters_at_bound: bool = Field(
        False,
        description="True when any fitted parameter came to rest on an optimizer bound. "
        "Such a fit is not a measurement and its parameters must not be reported as one.",
    )
    fit_unconstrained: bool = Field(
        False,
        description="True when a SHAPE parameter (c, alpha, beta, chargeability) rests on its "
        "bound. This is the strong signal: the fit is unconstrained and its parameters must "
        "not be reported as measurements.",
    )
    bound_flags: List[BoundFlag] = Field(
        default_factory=list, description="Per-parameter detail for parameters_at_bound."
    )
    frequency_exclusion: Optional[FrequencyExclusion] = Field(
        None,
        description="Set when the KK window dropped frequencies before fitting. "
        "None means the full measured spectrum was used.",
    )
    all_candidates: List[CandidateSummary]
    geometric_factor_cm: Optional[float] = Field(
        None,
        description="Cell constant k in cm that was resolved for this run (rho = k*R). "
        "None when no cell constant was known.",
    )
    geometric_factor_source: str = Field(
        "not available", description="Where k came from."
    )
    geometric_factor_warnings: List[str] = Field(
        default_factory=list,
        description="Problems found while resolving k — above all a supplied k that "
        "disagrees with the one recorded for the run at upload, which is the "
        "signature of the k-versus-1/k mix-up and wrong by k^2. State these; they "
        "used to be dropped before reaching any caller.",
    )
    metadata_path: Optional[str] = None


class SipFeatures(BaseModel):
    """Scalar spectral features extracted from one SIP spectrum."""
    loop_id_used: int
    n_frequencies: int
    freq_min_hz: float
    freq_max_hz: float
    phase_peak_mrad: Optional[float] = Field(
        None, description="Maximum phase shift in mrad (conductivity sign convention)"
    )
    phase_peak_freq_hz: Optional[float] = Field(
        None, description="Frequency at which the peak phase occurs"
    )
    phase_at_1hz_mrad: Optional[float] = None
    sigma_real_low_hz_uS_cm: Optional[float] = Field(
        None, description="Real conductivity at the lowest measured frequency (uS/cm); requires geometric factor"
    )
    sigma_real_high_hz_uS_cm: Optional[float] = Field(
        None, description="Real conductivity at the highest measured frequency (uS/cm); requires geometric factor"
    )
    sigma_imag_peak_uS_cm: Optional[float] = Field(
        None, description="Peak imaginary conductivity (uS/cm); requires geometric factor"
    )
    sigma_imag_peak_freq_hz: Optional[float] = None
    has_conductivity: bool = False
    geometric_factor_cm: Optional[float] = Field(
        None,
        description="Cell constant k used for the conductivity conversion (ρ = k·R, cm). "
        "None means none was available, and no conductivity feature was computed.",
    )
    geometric_factor_source: str = Field(
        "not available",
        description="Where k came from: supplied by the caller, the run's upload record, "
        "or not available.",
    )
    geometric_factor_warnings: List[str] = Field(
        default_factory=list,
        description="Problems found while resolving k — above all a supplied k that "
        "disagrees with the one recorded for the run at upload, which is the "
        "signature of the k-versus-1/k mix-up and wrong by k^2. State these; they "
        "used to be dropped before reaching any caller.",
    )
    metadata_path: Optional[str] = None


# ---------------------------------------------------------------------------
# Pelton Cole-Cole result
# ---------------------------------------------------------------------------

class PeltonElement(BaseModel):
    """One Cole-Cole term in the Pelton resistivity parameterization."""
    name: str
    chargeability: float = Field(description="Chargeability mᵢ (dimensionless, 0–1)")
    tau_s: float = Field(description="Relaxation time (seconds)")
    c: float = Field(description="Cole-Cole exponent (0 < c ≤ 1)")
    chargeability_std: Optional[float] = Field(
        None, description="1-sigma standard error on the chargeability. None when unavailable."
    )
    tau_s_std: Optional[float] = Field(
        None, description="1-sigma standard error on tau_s (seconds). None when unavailable."
    )
    c_std: Optional[float] = Field(
        None, description="1-sigma standard error on c. None when unavailable."
    )


class PeltonColeColeResult(BaseModel):
    """Result of fitting a Pelton Cole-Cole model to SIP impedance data."""
    loop_id_used: int
    uncertainties_reported: bool = Field(
        False,
        description="True when per-parameter standard errors were estimable. When False, "
        "the *_std fields are None and no interval should be quoted for these parameters.",
    )
    kk_applied: bool
    n_elements: int
    z_dc_ohm: float = Field(description="DC impedance (Ω)")
    rho_dc_ohm_m: Optional[float] = Field(
        None,
        description="DC resistivity ρ₀ = k·Z_dc (Ω·m, from k in cm). Only populated "
        "when a cell constant was supplied or recorded for the run.",
    )
    geometric_factor_cm: Optional[float] = Field(
        None, description="Cell constant k used for ρ₀ (cm). None when unavailable."
    )
    geometric_factor_source: str = Field(
        "not available",
        description="Where k came from: supplied by the caller, the run's upload record, "
        "or not available.",
    )
    geometric_factor_warnings: List[str] = Field(
        default_factory=list,
        description="Problems found while resolving k — above all a supplied k that "
        "disagrees with the one recorded for the run at upload, which is the "
        "signature of the k-versus-1/k mix-up and wrong by k^2. State these; they "
        "used to be dropped before reaching any caller.",
    )
    total_chargeability: float = Field(
        description="Σ mᵢ over all elements (must be ≤ 1 for a physical model)"
    )
    elements: List[PeltonElement]
    metrics: FitMetrics
    is_physical: bool
    physical_issues: List[str]
    series: Optional[str] = Field(None, description="Series this fit came from")
    run_id: Optional[str] = Field(
        None,
        description="Measurement actually used. Populated even when the caller omitted "
        "run_id and the tool resolved the most recent run, so a result is always "
        "traceable to a specific measurement.",
    )
    parameters_at_bound: bool = Field(
        False,
        description="True when any fitted parameter came to rest on an optimizer bound. "
        "Such a fit is not a measurement and its parameters must not be reported as one.",
    )
    fit_unconstrained: bool = Field(
        False,
        description="True when a SHAPE parameter (c, alpha, beta, chargeability) rests on its "
        "bound. This is the strong signal: the fit is unconstrained and its parameters must "
        "not be reported as measurements.",
    )
    bound_flags: List[BoundFlag] = Field(
        default_factory=list, description="Per-parameter detail for parameters_at_bound."
    )
    frequency_exclusion: Optional[FrequencyExclusion] = Field(
        None,
        description="Set when the KK window dropped frequencies before fitting. "
        "None means the full measured spectrum was used.",
    )
    metadata_path: Optional[str] = None


# ---------------------------------------------------------------------------
# Havriliak-Negami result
# ---------------------------------------------------------------------------

class HavriliakNegamiElement(BaseModel):
    """One HN element in a series equivalent-circuit model."""
    name: str
    r_ohm: float = Field(description="Polarization resistance (Ω)")
    tau_s: float = Field(description="Relaxation time (seconds)")
    alpha: float = Field(
        description="Frequency exponent α ∈ (0, 1]. α=1 reduces HN to Cole-Davidson."
    )
    beta: float = Field(
        description="Shape exponent β ∈ (0, 1]. β=1 reduces HN to Cole-Cole."
    )
    r_ohm_std: Optional[float] = Field(
        None, description="1-sigma standard error on r_ohm. None when unavailable."
    )
    tau_s_std: Optional[float] = Field(
        None, description="1-sigma standard error on tau_s (seconds). None when unavailable."
    )
    alpha_std: Optional[float] = Field(
        None, description="1-sigma standard error on alpha. None when unavailable."
    )
    beta_std: Optional[float] = Field(
        None, description="1-sigma standard error on beta. None when unavailable."
    )


class HavriliakNegamiResult(BaseModel):
    """Result of fitting a series Havriliak-Negami model to SIP impedance data."""
    loop_id_used: int
    uncertainties_reported: bool = Field(
        False,
        description="True when per-parameter standard errors were estimable. When False, "
        "the *_std fields are None and no interval should be quoted for these parameters.",
    )
    kk_applied: bool
    n_elements: int
    r_inf_ohm: float
    elements: List[HavriliakNegamiElement]
    metrics: FitMetrics
    is_physical: bool
    physical_issues: List[str]
    series: Optional[str] = Field(None, description="Series this fit came from")
    run_id: Optional[str] = Field(
        None,
        description="Measurement actually used. Populated even when the caller omitted "
        "run_id and the tool resolved the most recent run, so a result is always "
        "traceable to a specific measurement.",
    )
    parameters_at_bound: bool = Field(
        False,
        description="True when any fitted parameter came to rest on an optimizer bound. "
        "Such a fit is not a measurement and its parameters must not be reported as one.",
    )
    fit_unconstrained: bool = Field(
        False,
        description="True when a SHAPE parameter (c, alpha, beta, chargeability) rests on its "
        "bound. This is the strong signal: the fit is unconstrained and its parameters must "
        "not be reported as measurements.",
    )
    bound_flags: List[BoundFlag] = Field(
        default_factory=list, description="Per-parameter detail for parameters_at_bound."
    )
    frequency_exclusion: Optional[FrequencyExclusion] = Field(
        None,
        description="Set when the KK window dropped frequencies before fitting. "
        "None means the full measured spectrum was used.",
    )
    geometric_factor_cm: Optional[float] = Field(
        None,
        description="Cell constant k in cm that was resolved for this run (rho = k*R). "
        "None when no cell constant was known.",
    )
    geometric_factor_source: str = Field(
        "not available", description="Where k came from."
    )
    geometric_factor_warnings: List[str] = Field(
        default_factory=list,
        description="Problems found while resolving k — above all a supplied k that "
        "disagrees with the one recorded for the run at upload, which is the "
        "signature of the k-versus-1/k mix-up and wrong by k^2. State these; they "
        "used to be dropped before reaching any caller.",
    )
    metadata_path: Optional[str] = None


class SigmaImagSpectrumFit(BaseModel):
    """A Cole-Cole relaxation fitted to a supplied sigma''(f) spectrum."""
    d_sigma: float = Field(description="Cole-Cole amplitude, in the units of the supplied sigma''.")
    tau_s: float = Field(description="Relaxation time (s). Read tau_is_identifiable before using it.")
    c: float = Field(description="Cole-Cole exponent (0-1); small c means a broad, shallow relaxation.")
    d_sigma_std: Optional[float] = Field(None, description="1-sigma on d_sigma; None when unsupportable.")
    tau_s_std: Optional[float] = Field(None, description="1-sigma on tau_s; None when unsupportable.")
    c_std: Optional[float] = Field(None, description="1-sigma on c; None when unsupportable.")
    peak_frequency_hz: float = Field(description="f_peak = 1/(2*pi*tau).")
    peak_in_band: bool = Field(
        description="Whether f_peak falls inside the measured frequency range. False "
                    "means only one flank of the relaxation was observed."
    )
    band_low_hz: float
    band_high_hz: float
    relative_tau_error: Optional[float] = Field(
        None, description="tau_s_std / tau_s. The number that decides whether tau means anything."
    )
    tau_is_identifiable: bool = Field(
        description="True only when the peak is in band AND the relative error on tau "
                    "is at most 50%. When False, tau is a fitted number but not a "
                    "measurement, and must not be used to constrain chemistry."
    )
    rmse: float
    n_points: int
    n_terms: int = Field(
        1, description="Relaxation terms fitted: 2 when BIC prefers a second term by > 10. Then "
                       "d_sigma, tau and c describe the main relaxation: the term carrying more "
                       "of the in-band sigma'', or, when both terms peak inside the band, the "
                       "lower-frequency one (see main_term_ambiguous).")
    main_term_ambiguous: bool = Field(
        False, description="True when both fitted terms peak inside the band, so the split of "
                           "sigma'' between them is not unique. The lower-frequency term is reported, "
                           "and d_sigma and chargeability depend on the split: do not put this "
                           "stage's chargeability on a trend with the others.")
    delta_bic_two_terms: Optional[float] = Field(
        None, description="BIC(one term) - BIC(two terms); positive favours two.")
    second_tau_s: Optional[float] = Field(None, description="The second relaxation's tau, when kept.")
    d_sigma_one_term: Optional[float] = Field(
        None, description="A single Cole-Cole's d_sigma, for comparison, when two terms were kept.")
    warnings: List[str] = Field(default_factory=list)


class SigmaImagStageFit(BaseModel):
    """One stage of a digitized spectrum series, fitted."""
    series_key: str = Field(description="Column/pair the spectrum belongs to.")
    stage: str = Field(description="Stage label as digitized, e.g. 'day30'.")
    n_points: int
    tau_s: float
    tau_s_std: Optional[float] = None
    relative_tau_error: Optional[float] = None
    tau_is_identifiable: bool = Field(
        description="False when the relaxation peak lies outside the measured band "
                    "or its interval exceeds 50% of the value. Downstream fitting "
                    "must drop tau for these stages rather than weight it."
    )
    c: float
    c_std: Optional[float] = Field(
        None, description="1-sigma on c. Pass c and c_std to the forward fit as "
                          "observed_c / observed_c_std to constrain the pore-size spread."
    )
    d_sigma: float
    d_sigma_std: Optional[float] = None
    peak_frequency_hz: float
    sigma_real_level: Optional[float] = Field(
        None, description="Bulk sigma' the figure labelled this stage with, if given."
    )
    chargeability: Optional[float] = Field(
        None,
        description="Seigel chargeability m = d_sigma / (sigma' + d_sigma), i.e. "
                    "(sigma_inf - sigma_0) / sigma_inf with sigma' taken as sigma_0. "
                    "This is the quantity the forward model predicts. None when no "
                    "sigma' level was digitized.",
    )
    chargeability_std: Optional[float] = Field(
        None, description="Propagated from d_sigma's standard error; sigma' carries none."
    )
    peak_loss_ratio: Optional[float] = Field(
        None,
        description="sigma''_peak / sigma'. NOT the forward model's m: for a Cole-Cole "
                    "it is about m/(1-m) * tan(c*pi/4)/2, so it shrinks with spectral "
                    "width and is 10-40x smaller than m at c = 0.05-0.23. Comparing "
                    "it across stages whose c differs mixes width changes into "
                    "polarization changes.",
    )
    n_terms: int = Field(
        1, description="Relaxation terms fitted: 2 when BIC prefers a second term by > 10. Then "
                       "d_sigma, tau and c describe the main relaxation: the term carrying more "
                       "of the in-band sigma'', or, when both terms peak inside the band, the "
                       "lower-frequency one (see main_term_ambiguous).")
    main_term_ambiguous: bool = Field(
        False, description="True when both fitted terms peak inside the band, so the split of "
                           "sigma'' between them is not unique. The lower-frequency term is reported, "
                           "and d_sigma and chargeability depend on the split: do not put this "
                           "stage's chargeability on a trend with the others.")
    independent_points: Optional[int] = Field(
        None, description="Independent values the stage's points carry. Fewer than n_points when "
                          "the points were resampled from a smoothing fit; the errors were then "
                          "scaled to this number.")
    error_scale: float = Field(
        1.0, description="Factor the standard errors were multiplied by, sqrt(n_points / "
                         "independent_points). 1 for points read one by one.")
    delta_bic_two_terms: Optional[float] = Field(
        None, description="BIC(one term) - BIC(two terms); positive favours two.")
    second_tau_s: Optional[float] = Field(None, description="The second relaxation's tau, when kept.")
    d_sigma_one_term: Optional[float] = Field(
        None, description="A single Cole-Cole's d_sigma, for comparison, when two terms were kept.")
    frequency_hz: List[float] = Field(
        default_factory=list, description="The digitized points' frequencies (Hz), ascending.")
    sigma_imag: List[float] = Field(
        default_factory=list, description="The digitized sigma'' at frequency_hz: what to plot "
                                          "as measured points.")
    curve_frequency_hz: List[float] = Field(
        default_factory=list, description="A smooth log-spaced grid across the measured band "
                                          "for drawing the fitted curve.")
    curve_sigma_imag: List[float] = Field(
        default_factory=list, description="The fitted sigma'' on curve_frequency_hz, all "
                                          "terms kept: the curve to overlay on the points.")
    curve_sigma_imag_main: List[float] = Field(
        default_factory=list, description="The main term alone on curve_frequency_hz, the "
                                          "relaxation tau, c and m describe. Equal to "
                                          "curve_sigma_imag when n_terms is 1.")
    warnings: List[str] = Field(default_factory=list)


class SigmaImagSeriesFit(BaseModel):
    """Every stage of a digitized spectrum series, fitted in one call.

    Exists so the caller never transcribes numbers between calls. Fitting
    fifteen spectra one at a time and then re-entering tau, its standard error
    and the identifiability flag by hand is precisely where values get
    corrupted, and it is work a tool should do.
    """
    series: str
    stages: List[SigmaImagStageFit]
    n_stages: int
    n_with_identifiable_tau: int
    digitization_methods: Dict[str, int] = Field(
        default_factory=dict,
        description="How the underlying points were recovered from the figure.",
    )
    interpretation: str
    limitations: List[str] = Field(default_factory=list)


class ParameterReproducibility(BaseModel):
    """How much one fitted parameter actually moves between runs of a series."""
    parameter: str
    n_runs_used: int
    median: float
    between_run_std: float = Field(
        description="Standard deviation of the fitted value ACROSS runs. This is the "
                    "uncertainty to use when comparing a model that predicts one value "
                    "for the whole series."
    )
    median_within_fit_std: Optional[float] = Field(
        None,
        description="Median of the per-run standard errors, for contrast. It says how "
                    "well a curve matched one spectrum, not how repeatable the "
                    "measurement is.",
    )
    inflation_factor: Optional[float] = Field(
        None,
        description="between_run_std / median_within_fit_std. Above 1 means a residual "
                    "computed from the within-fit error is overstated by this factor.",
    )
    values: List[float] = Field(default_factory=list, description="The fitted values used.")


class SeriesReproducibility(BaseModel):
    """Run-to-run reproducibility of a fitted series.

    A Jacobian standard error describes one spectrum. A model that predicts a
    single value for a whole series has to be judged against how much that value
    moves between runs, which on real columns here is 7 to 22 times larger. Using
    the smaller number inflates every residual by that factor and turns ordinary
    scatter into apparent disagreement.
    """
    series: str
    n_runs_total: int
    n_runs_used: int
    excluded_run_ids: List[str] = Field(default_factory=list)
    exclusion_reasons: Dict[str, str] = Field(default_factory=dict)
    parameters: List[ParameterReproducibility] = Field(default_factory=list)
    interpretation: str
    limitations: List[str] = Field(default_factory=list)
