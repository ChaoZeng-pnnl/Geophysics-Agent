"""MCP tool: fit a Cole-Cole relaxation to a supplied sigma''(f) spectrum.

The other fitting tools here read a series from the processed-data registry.
Digitized literature spectra are not in that registry and often give only the
imaginary conductivity curve, so this one takes the arrays directly.
"""
from __future__ import annotations

from typing import Annotated, List, Optional, Tuple

from src.schema import SigmaImagSeriesFit, SigmaImagSpectrumFit, SigmaImagStageFit
from src.drt.sigma_imag import fit_sigma_imag_spectrum


def fit_sigma_imag_spectrum_tool(
    frequency_hz: Annotated[List[float], "Measurement frequencies (Hz), all positive."],
    sigma_imag: Annotated[
        List[float],
        "Imaginary conductivity at each frequency, any consistent unit (uS/cm, S/m). "
        "d_sigma comes back in the same unit.",
    ],
) -> SigmaImagSpectrumFit:
    """Fit sigma''(f) and report whether the relaxation time is actually resolved.

    The fit itself almost always succeeds. What matters is `tau_is_identifiable`:
    a spectrum whose peak lies outside the measured band, or whose tau carries a
    standard error larger than half its value, does not constrain tau, and a tau
    taken from it is the starting guess with an interval painted on. Check that
    flag before passing tau to anything downstream.
    """
    fit = fit_sigma_imag_spectrum(frequency_hz, sigma_imag)
    return SigmaImagSpectrumFit(
        d_sigma=fit.d_sigma,
        tau_s=fit.tau_s,
        c=fit.c,
        d_sigma_std=fit.d_sigma_std,
        tau_s_std=fit.tau_s_std,
        c_std=fit.c_std,
        peak_frequency_hz=fit.peak_frequency_hz,
        peak_in_band=fit.peak_in_band,
        band_low_hz=fit.band_hz[0],
        band_high_hz=fit.band_hz[1],
        relative_tau_error=fit.relative_tau_error,
        tau_is_identifiable=fit.tau_is_identifiable,
        rmse=fit.rmse,
        n_points=fit.n_points,
        n_terms=fit.n_terms,
        delta_bic_two_terms=fit.delta_bic_two_terms,
        second_tau_s=fit.second_tau_s,
        d_sigma_one_term=fit.d_sigma_one_term,
        main_term_ambiguous=fit.main_term_ambiguous,
        warnings=fit.warnings,
    )


def seigel_chargeability(
    d_sigma: float, d_sigma_std: Optional[float], sigma_0: float
) -> Tuple[float, Optional[float]]:
    """m = (sigma_inf - sigma_0) / sigma_inf for a Cole-Cole with strength d_sigma.

    In the conductivity form sigma*(w) = sigma_0 + d_sigma (iwt)^c / (1 + (iwt)^c),
    d_sigma = sigma_inf - sigma_0, so m = d_sigma / (sigma_0 + d_sigma). This is
    the chargeability the pore-scale forward model predicts.

    It replaced sigma''_peak / sigma', which the schema had described as having
    "the same meaning as the forward model's m". It does not: on the apatite
    column it was 10-41x smaller, by a factor that tracks c, so stages with
    different spectral widths were compared on different scales.
    """
    m = d_sigma / (sigma_0 + d_sigma)
    if d_sigma_std is None:
        return m, None
    # dm/d(d_sigma) = sigma_0 / (sigma_0 + d_sigma)^2
    return m, abs(d_sigma_std) * sigma_0 / (sigma_0 + d_sigma) ** 2


_CURVE_POINTS = 60

# Independent values a resampled (interpolated) stage is taken to carry when the
# caller does not say. SMI Fig 3.48 (2026-11-10): sigma'' = sigma' tan(phi) from a
# degree 6-8 polynomial in phase and a degree 3-4 one in sigma', resampled at 8
# points per decade; about 10 of those 14 coefficients fall in the 0.01-100 Hz band
# the 32 grid points cover. Errors computed on the 32 points were ~1.8x too small.
_INTERPOLATED_INDEPENDENT_POINTS = 10


def _sig(values) -> List[float]:
    """Four significant figures: enough to plot, a quarter of the JSON."""
    return [float(f"{v:.4g}") for v in values]


def fit_sigma_imag_series_tool(
    series: Annotated[str, "Digitized spectrum series to fit (see characterization__list_datasets)"],
    run_id: Annotated[Optional[str], "Which ingested run. Omit for the most recent."] = None,
    independent_points_per_stage: Annotated[
        Optional[int],
        "How many independent values each stage's points carry, when they were resampled "
        "from a smoothing fit (digitization_method '...interpolated'). Omit to use 10, or the "
        "point count for stages read marker by marker.",
    ] = None,
) -> SigmaImagSeriesFit:
    """Fit every stage of a digitized sigma'' series and report what each constrains.

    Each stage also carries its digitized points (frequency_hz, sigma_imag) and the
    fitted curve on a smooth grid (curve_frequency_hz, curve_sigma_imag), so a
    "points with the fitted curve" plot needs only this result.

    One call per dataset, not per spectrum. The result carries tau, its standard
    error, the identifiability flag and the chargeability for every stage, in the
    shape the modelling tools take, so nothing has to be copied between calls.

    Read `tau_is_identifiable` per stage before using any tau. On the column data
    this was built for, 7 of 15 spectra were still rising at the highest measured
    frequency or returned tau with an interval wider than tau itself.
    """
    import numpy as np

    from src.drt.sigma_imag import cole_cole_sigma_imag
    from tools.dataset_registry import load_digitized_spectra

    table, _run = load_digitized_spectra(series, run_id)
    if table.empty:
        raise ValueError(f"Series {series!r} has no rows to fit.")

    stages: List[SigmaImagStageFit] = []
    for (series_key, stage), group in table.groupby(["series_key", "stage"], sort=True):
        group = group.sort_values("frequency_hz")
        # Points read off a smoothing fit are not independent measurements; their
        # errors are scaled to what the curve actually carries (see fit_sigma_imag_spectrum).
        interpolated = bool(group["digitization_method"].astype(str)
                            .str.contains("interpolated").all())
        n_independent = None
        if interpolated:
            n_independent = min(len(group), independent_points_per_stage
                                or _INTERPOLATED_INDEPENDENT_POINTS)
        fit = fit_sigma_imag_spectrum(
            group["frequency_hz"].tolist(), group["sigma_imag"].tolist(),
            n_independent=n_independent,
        )

        levels = group["sigma_real_level"].dropna().unique()
        sigma_real = float(levels[0]) if len(levels) else None
        chargeability = chargeability_std = peak_loss_ratio = None
        if sigma_real and sigma_real > 0:
            chargeability, chargeability_std = seigel_chargeability(
                fit.d_sigma, fit.d_sigma_std, sigma_real)
            peak = float(cole_cole_sigma_imag(
                np.array([fit.peak_frequency_hz]), fit.d_sigma, fit.tau_s, fit.c)[0])
            peak_loss_ratio = peak / sigma_real

        # The points and the fitted curve, so the stage can be plotted as data
        # with its fit. Without them the agent had parameters only and refused a
        # requested "sigma'' with the fitted curve" plot (2026-11-09).
        freq = group["frequency_hz"].to_numpy(dtype=float)
        grid = np.logspace(np.log10(freq.min()), np.log10(freq.max()), _CURVE_POINTS)

        stages.append(SigmaImagStageFit(
            frequency_hz=_sig(freq), sigma_imag=_sig(group["sigma_imag"].to_numpy(dtype=float)),
            curve_frequency_hz=_sig(grid), curve_sigma_imag=_sig(fit.curve(grid)),
            curve_sigma_imag_main=_sig(fit.curve(grid, main_only=True)),
            series_key=str(series_key), stage=str(stage), n_points=fit.n_points,
            tau_s=fit.tau_s, tau_s_std=fit.tau_s_std,
            relative_tau_error=fit.relative_tau_error,
            tau_is_identifiable=fit.tau_is_identifiable,
            c=fit.c, c_std=fit.c_std, d_sigma=fit.d_sigma, d_sigma_std=fit.d_sigma_std,
            peak_frequency_hz=fit.peak_frequency_hz,
            sigma_real_level=sigma_real,
            chargeability=chargeability, chargeability_std=chargeability_std,
            peak_loss_ratio=peak_loss_ratio,
            n_terms=fit.n_terms,
            delta_bic_two_terms=fit.delta_bic_two_terms,
            second_tau_s=fit.second_tau_s,
            d_sigma_one_term=fit.d_sigma_one_term,
            main_term_ambiguous=fit.main_term_ambiguous,
            independent_points=n_independent if n_independent is not None else fit.n_points,
            error_scale=fit.error_scale,
            warnings=fit.warnings,
        ))

    methods = table["digitization_method"].value_counts().to_dict()
    n_ident = sum(1 for s in stages if s.tau_is_identifiable)
    ambiguous = [s.stage for s in stages if s.main_term_ambiguous]

    limitations = [
        "These spectra were digitized from a figure. Point-reading error is not "
        "included in any standard error here, so every interval is optimistic.",
        "Chargeability is the Seigel m = d_sigma / (sigma' + d_sigma), with sigma' "
        "the single level the figure labelled the stage with, taken as the "
        "low-frequency sigma_0. That level carries no error, so chargeability_std "
        "reflects the fit only.",
        "d_sigma is the whole relaxation strength, so for a broad spectrum (small c) "
        "or one whose peak is off-band it is an extrapolation; its standard error "
        "says how far. peak_loss_ratio (sigma''_peak / sigma') is reported too but "
        "is not comparable with the forward model's m.",
    ]
    rescaled = [s for s in stages if s.error_scale > 1.0]
    if rescaled:
        limitations.append(
            f"{len(rescaled)} stage(s) are curves resampled from a smoothing fit, not "
            f"independent readings: their standard errors were scaled up by "
            f"{min(s.error_scale for s in rescaled):.2f}-{max(s.error_scale for s in rescaled):.2f} "
            f"to the ~{rescaled[0].independent_points} independent values each carries. "
            f"delta BIC on them overstates the evidence for a second relaxation by about the "
            f"square of that factor; the second term is kept as a fitting device, not reported "
            f"as a second mechanism."
        )
    if ambiguous:
        limitations.append(
            f"At {', '.join(ambiguous)} both relaxation terms peak inside the band, so the "
            f"split of sigma'' between them is not unique: the lower-frequency term is "
            f"reported, and its chargeability depends on the split and is not comparable with the other "
            f"stages."
        )
    hand_placed = sum(n for m, n in methods.items() if "manual" in m or "occluded" in m)
    if hand_placed:
        limitations.append(
            f"{hand_placed} of {int(sum(methods.values()))} points were placed by hand "
            f"over occluded or merged markers and carry more error than the rest."
        )

    return SigmaImagSeriesFit(
        series=series,
        stages=stages,
        n_stages=len(stages),
        n_with_identifiable_tau=n_ident,
        digitization_methods={str(k): int(v) for k, v in methods.items()},
        interpretation=(
            f"Fitted {len(stages)} spectra from {series!r}. tau is resolved in "
            f"{n_ident} of them; the rest either peak outside the measured band or "
            f"return tau with an interval wider than half its value, and must not be "
            f"used to constrain chemistry."
        ),
        limitations=limitations,
    )
