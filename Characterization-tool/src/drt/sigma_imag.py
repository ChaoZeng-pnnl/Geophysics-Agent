"""Fit a Cole-Cole relaxation to an imaginary-conductivity spectrum.

The fitting already in this package takes complex impedance from an instrument
run. Digitized literature spectra often give only sigma''(f) -- the polarization
curve -- plus a single sigma' level per stage, so there is no complex impedance
to hand to those routines. This module fits that curve directly.

The model is the imaginary part of a Cole-Cole relaxation:

    sigma''(w) = d_sigma * (w*tau)^c * sin(c*pi/2)
                 / (1 + 2*(w*tau)^c * cos(c*pi/2) + (w*tau)^(2c))

which peaks at w = 1/tau, i.e. f_peak = 1/(2*pi*tau).

The part that matters more than the fit: **tau is only identifiable when that
peak falls inside the measured band**. A spectrum still rising at the highest
measured frequency has its relaxation at or above that frequency, and any tau
returned for it is the starting guess wearing a confidence interval. The fit
reports `peak_in_band` and refuses to claim tau when it is False, in the same
spirit as parameter_standard_errors returning None for a rank-deficient fit.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

import numpy as np
from scipy.optimize import least_squares

# How far inside the measured band the peak must sit before tau is treated as
# resolved. 0.0 would accept a peak sitting exactly on the last sample, where
# the curve is still rising and only one side of the relaxation was observed.
_EDGE_MARGIN_DECADES = 0.1

# Largest relative standard error on tau that still counts as a measurement.
# A peak inside the band is necessary but not sufficient: a Cole-Cole with a
# small c is so broad that it can place a nominal peak almost anywhere and fit
# a nearly flat curve, returning a tau whose own standard error is several
# times its value. 0.5 means the interval must be narrower than +/-50%.
_MAX_RELATIVE_TAU_ERROR = 0.5

# A second relaxation term is kept only when BIC prefers it by more than this:
# "very strong" evidence on the Kass-Raftery scale. Between 0 and this, the data
# cannot choose, and the two models' disagreement is carried into d_sigma's error.
_DELTA_BIC_TWO_TERMS = 10.0

# A second term must reach at least this fraction of the largest measured sigma''
# somewhere in the band to count as a relaxation. Without it a term of zero
# amplitude "won" on BIC when both fits sat at machine precision, which turned a
# single clean relaxation into a two-term fit with no standard errors.
_MIN_TERM_SHARE = 0.01

# Below this the relaxation is broad enough to be worth remarking on: sigma''(f)
# approaches a power law across the band, so the peak is shallow. This is a
# NOTE, not a gate. Broad relaxations are the norm in natural sediment -- c of
# 0.1 to 0.5 is ordinary -- and a shallow peak can still sit at a
# well-determined frequency. Identifiability is decided by the standard error
# on tau, not by the shape of the curve.
_BROAD_RELAXATION_C = 0.3

# Lowest c a fitted term may take. Below about 0.1 a Cole-Cole term is nearly a
# power law across the band: with a peak decades outside it, it acts as a flat
# background that can absorb most of sigma'' and leave the real peak to a small
# narrow term. SMI day 55 (2026-11-10) fitted c = 0.064 peaking at 1e-5 Hz plus
# a 0.39 Hz term of a thirtieth the amplitude, although its spectrum peaks at
# 0.26 Hz like day 46's. Fitted sediment spectra here sit at c = 0.2-0.6.
_MIN_C = 0.10


def cole_cole_sigma_imag(
    freq_hz: np.ndarray, d_sigma: float, tau_s: float, c: float
) -> np.ndarray:
    """Imaginary conductivity of a Cole-Cole relaxation, in d_sigma's units."""
    omega_tau_c = np.power(2.0 * np.pi * np.asarray(freq_hz, dtype=float) * tau_s, c)
    half = c * np.pi / 2.0
    denom = 1.0 + 2.0 * omega_tau_c * np.cos(half) + omega_tau_c ** 2
    return d_sigma * omega_tau_c * np.sin(half) / denom


@dataclass
class SigmaImagFit:
    """A fitted sigma'' relaxation and what the data could actually constrain."""
    d_sigma: float
    tau_s: float
    c: float
    d_sigma_std: Optional[float]
    tau_s_std: Optional[float]
    c_std: Optional[float]
    peak_frequency_hz: float
    peak_in_band: bool
    band_hz: Tuple[float, float]
    rmse: float
    n_points: int
    warnings: List[str]
    n_terms: int = 1
    delta_bic_two_terms: Optional[float] = None     # BIC(one term) - BIC(two terms)
    second_d_sigma: Optional[float] = None
    second_tau_s: Optional[float] = None
    second_c: Optional[float] = None
    d_sigma_one_term: Optional[float] = None        # for comparison when two terms were kept
    main_term_ambiguous: bool = False               # both terms peak in band: split not unique
    error_scale: float = 1.0                        # sqrt(n_points / n_independent) applied to the errors

    def curve(self, freq_hz, main_only: bool = False) -> np.ndarray:
        """The fitted sigma''(f): the main term, plus the second when one was kept."""
        out = cole_cole_sigma_imag(freq_hz, self.d_sigma, self.tau_s, self.c)
        if not main_only and self.n_terms == 2 and self.second_d_sigma is not None:
            out = out + cole_cole_sigma_imag(
                freq_hz, self.second_d_sigma, self.second_tau_s, self.second_c)
        return out

    @property
    def relative_tau_error(self) -> Optional[float]:
        """sigma_tau / tau, the width of the interval relative to the value."""
        if self.tau_s_std is None or self.tau_s <= 0:
            return None
        return self.tau_s_std / self.tau_s

    @property
    def tau_is_identifiable(self) -> bool:
        """Whether this spectrum constrains tau at all.

        Three things must hold, and the first alone is not enough: the peak must
        lie inside the measured band, the fit must support an interval, and that
        interval must be narrower than +/-50%. Spectra do return tau with a
        standard error several times tau itself -- a number, but not a
        measurement, and fitting chemistry to it would be fitting noise.
        """
        rel = self.relative_tau_error
        return self.peak_in_band and rel is not None and rel <= _MAX_RELATIVE_TAU_ERROR


def _standard_errors(result, n_params: int) -> Optional[List[float]]:
    """1-sigma errors from the Jacobian, or None when the fit cannot support them.

    Same construction as drt.sip_analysis.parameter_standard_errors: invert
    J^T J through the SVD so a rank-deficient (unidentifiable) fit is rejected
    rather than dressed in a plausible-looking number.
    """
    jac = np.asarray(getattr(result, "jac", None), dtype=float)
    residuals = np.asarray(getattr(result, "fun", None), dtype=float)
    if jac.ndim != 2 or residuals.ndim != 1:
        return None
    dof = residuals.size - n_params
    if dof <= 0:
        return None
    _, singular, vt = np.linalg.svd(jac, full_matrices=False)
    if singular.size < n_params or singular[-1] <= singular[0] * 1e-12:
        return None
    covariance = (vt.T / singular ** 2) @ vt
    variance = np.diag(covariance) * (float(residuals @ residuals) / dof)
    if np.any(variance < 0) or not np.all(np.isfinite(variance)):
        return None
    return [float(math.sqrt(v)) for v in variance]


def fit_sigma_imag_spectrum(
    frequency_hz: Sequence[float],
    sigma_imag: Sequence[float],
    edge_margin_decades: float = _EDGE_MARGIN_DECADES,
    n_independent: Optional[int] = None,
) -> SigmaImagFit:
    """Fit sigma''(f) to a Cole-Cole relaxation.

    ``n_independent`` is how many independent values the points really carry,
    when fewer than the number of points: a curve read off a smoothing fit and
    resampled on a grid has as many points as the grid but only as much
    information as the smoothing fit's coefficients. The residuals of such
    points are correlated, so a standard error computed as if each point were
    a measurement is too small by about sqrt(n_points / n_independent); the
    errors are scaled by that factor. BIC is still computed on the points (it
    only compares the two models on the same data), but its size then
    overstates the evidence by about the same ratio, and the fit says so.

    Raises
    ------
    ValueError
        On fewer than four points, non-positive frequencies, non-finite values,
        or an all-zero spectrum -- cases where a fit would be meaningless rather
        than merely uncertain.
    """
    f = np.asarray(frequency_hz, dtype=float)
    s = np.asarray(sigma_imag, dtype=float)
    if f.shape != s.shape:
        raise ValueError(f"frequency and sigma_imag differ in length: {f.shape} vs {s.shape}.")
    if f.size < 4:
        raise ValueError(f"need at least 4 points to fit 3 parameters, got {f.size}.")
    if not np.all(np.isfinite(f)) or not np.all(np.isfinite(s)):
        raise ValueError("frequency and sigma_imag must be finite.")
    if np.any(f <= 0):
        raise ValueError("frequencies must be positive (the model is fitted in log frequency).")
    if np.all(s <= 0):
        raise ValueError("sigma_imag is everywhere non-positive; there is no relaxation to fit.")

    order = np.argsort(f)
    f, s = f[order], s[order]
    f_lo, f_hi = float(f[0]), float(f[-1])

    one, two = _fit_terms(f, s, 1), _fit_terms(f, s, 2)
    n = f.size

    def bic(res, k):
        rss = float(res.fun @ res.fun)
        return n * math.log(max(rss / n, 1e-300)) + k * math.log(n)
    delta_bic = bic(one, 3) - bic(two, 6) if two is not None else None
    use_two = (delta_bic is not None and delta_bic > _DELTA_BIC_TWO_TERMS
               and _both_terms_contribute(f, s, two.x))

    second = None
    main_ambiguous = False
    if use_two:
        x = two.x
        terms = [(x[0], x[1], x[2]), (x[3], x[4], x[5])]
        main, main_ambiguous = _choose_main_term(f, s, terms, edge_margin_decades)
        (d_sigma, log_tau, c), second = terms[main], terms[1 - main]
        stds6 = _standard_errors(two, n_params=6)
        stds = None if stds6 is None else stds6[3 * main:3 * main + 3]
        result = two
    else:
        d_sigma, log_tau, c = one.x
        stds = _standard_errors(one, n_params=3)
        result = one
    tau_s = float(10.0 ** log_tau)
    peak_hz = 1.0 / (2.0 * np.pi * tau_s)

    error_scale = 1.0
    if n_independent is not None:
        if n_independent < 4:
            raise ValueError(f"n_independent must be at least 4, got {n_independent}.")
        if n_independent < n:
            error_scale = math.sqrt(n / n_independent)
    if stds is None:
        d_sigma_std = tau_std = c_std = None
    else:
        d_sigma_std, log_tau_std, c_std = (v * error_scale for v in stds)
        # delta method: sigma_tau = tau * ln(10) * sigma_log10(tau)
        tau_std = float(tau_s * math.log(10.0) * log_tau_std)

    model_note = None
    if two is not None and delta_bic is not None and 0.0 < delta_bic <= _DELTA_BIC_TWO_TERMS:
        # The data lean towards a second term but cannot choose: carry the disagreement.
        x = two.x
        alt_terms = [(x[0], x[1], x[2]), (x[3], x[4], x[5])]
        d_alt = alt_terms[_choose_main_term(f, s, alt_terms, edge_margin_decades)[0]][0]
        spread = abs(d_alt - d_sigma) / 2.0
        if d_sigma_std is not None:
            d_sigma_std = math.hypot(d_sigma_std, spread)
        model_note = (f"A second relaxation term improves the fit only weakly (delta BIC {delta_bic:.1f}); "
                      f"the one- and two-term amplitudes differ by {2 * spread:.3g}, carried into "
                      f"d_sigma's error.")

    margin = 10.0 ** edge_margin_decades
    peak_in_band = bool(f_lo * margin <= peak_hz <= f_hi / margin)

    warnings: List[str] = []
    if result.status == 0:
        warnings.append(f"The optimizer stopped at its evaluation cap ({_MAX_NFEV_PER_START} per start) without "
                        f"converging; the spectrum may contain a part the Cole-Cole model cannot follow "
                        f"(check QC and the frequency band).")
    if not peak_in_band:
        side = "above" if peak_hz > f_hi else "below"
        warnings.append(
            f"The relaxation peak is at {peak_hz:.3g} Hz, {side} the measured band "
            f"{f_lo:.3g}-{f_hi:.3g} Hz, so only one flank of the relaxation was "
            f"observed. tau = {tau_s:.4g} s is an extrapolation, not a measurement: "
            f"treat it as unconstrained and do not fit chemistry to it."
        )
    if stds is None:
        warnings.append(
            "No standard errors are available (the Jacobian is rank-deficient or "
            "there are no degrees of freedom left), so no interval should be quoted."
        )
    rel_err = (tau_std / tau_s) if (tau_std is not None and tau_s > 0) else None
    if rel_err is not None and rel_err > _MAX_RELATIVE_TAU_ERROR:
        warnings.append(
            f"tau = {tau_s:.4g} s carries a standard error of {tau_std:.3g} s "
            f"({rel_err * 100:.0f}% of the value), so it is not resolved by this "
            f"spectrum however well the curve is matched."
        )
    if error_scale > 1.0:
        warnings.append(
            f"These {n} points carry about {n_independent} independent values (they were "
            f"resampled from a smoothing fit), so the standard errors were scaled up by "
            f"{error_scale:.2f}. Digitizing error is still not in them: they are lower bounds."
            + (f" The delta BIC of {delta_bic:.0f} for a second term is likewise inflated about "
               f"{n / n_independent:.1f}x: the second term is a fitting device that keeps the "
               f"main amplitude honest, not evidence of a second mechanism."
               if use_two else ""))
    if use_two:
        warnings.append(
            f"A second relaxation is present (peak {1 / (2 * np.pi * 10 ** second[1]):.3g} Hz, "
            f"delta BIC {delta_bic:.0f} over one term). d_sigma, tau and c describe the main "
            f"relaxation; a single Cole-Cole would have absorbed the second and "
            f"inflated d_sigma ({one.x[0]:.3g} against {d_sigma:.3g}). What the second relaxation "
            f"is (Maxwell-Wagner, coupling, another polarization) is not decided here.")
    if main_ambiguous:
        warnings.append(
            f"Both relaxation terms peak inside the measured band ({peak_hz:.3g} Hz and "
            f"{1 / (2 * np.pi * 10 ** second[1]):.3g} Hz), so how sigma'' splits between them is "
            f"not unique. The main term is the lower-frequency one; tau "
            f"is defined by that choice, and d_sigma (and so chargeability) depends on the split "
            f"(the other term has d_sigma {second[0]:.3g}). Do not put this stage's "
            f"chargeability on a trend with single-relaxation stages.")
    if model_note:
        warnings.append(model_note)
    if c < _BROAD_RELAXATION_C:
        warnings.append(
            f"c = {c:.3f} is a broad relaxation: sigma''(f) is closer to a power law "
            f"than to a sharp peak across this band, so the peak is shallow. This is "
            f"ordinary for natural sediment and does not by itself invalidate tau -- "
            f"read the standard error for that."
        )
    if c >= 0.99:
        warnings.append(
            f"c = {c:.3f} is at the Debye limit; the relaxation is as narrow as the "
            "model allows and the width may be unresolved."
        )

    return SigmaImagFit(
        d_sigma=float(d_sigma),
        tau_s=tau_s,
        c=float(c),
        d_sigma_std=d_sigma_std,
        tau_s_std=tau_std,
        c_std=c_std,
        peak_frequency_hz=float(peak_hz),
        peak_in_band=peak_in_band,
        band_hz=(f_lo, f_hi),
        rmse=float(np.sqrt(np.mean(result.fun ** 2))),
        n_points=int(f.size),
        warnings=warnings,
        n_terms=2 if use_two else 1,
        delta_bic_two_terms=None if delta_bic is None else round(float(delta_bic), 2),
        second_d_sigma=None if second is None else float(second[0]),
        second_tau_s=None if second is None else float(10.0 ** second[1]),
        second_c=None if second is None else float(second[2]),
        d_sigma_one_term=float(one.x[0]) if use_two else None,
        main_term_ambiguous=main_ambiguous,
        error_scale=round(error_scale, 4),
    )


def _both_terms_contribute(f: np.ndarray, s: np.ndarray, x) -> bool:
    """Whether each of two fitted terms carries a visible share of the measured sigma''."""
    top = float(np.max(np.abs(s)))
    return all(
        float(np.max(cole_cole_sigma_imag(f, x[3 * j], 10.0 ** x[3 * j + 1], x[3 * j + 2])))
        >= _MIN_TERM_SHARE * top
        for j in (0, 1)
    )


def _choose_main_term(f: np.ndarray, s: np.ndarray, terms, edge_margin_decades: float):
    """Which of two fitted terms is the relaxation the stage is reported by.

    Returns (index, ambiguous). Normally the term carrying more of the in-band
    sigma'' is main; the other (often a Maxwell-Wagner or coupling tail above
    the band) is reported only. A small term is never promoted just because its
    peak lies in band: a single relaxation far above the band gets a spurious
    in-band second term of that kind, and choosing it would claim a tau that
    does not exist.

    When BOTH terms peak inside the band, in-band area is not a fair judge: a
    broad term spreads over the whole band and wins on area although it is not
    the relaxation of interest. SMI day 15 (2026-11-10) peaks at 0.25 Hz, and
    area chose a c = 0.30 term at 22 Hz over a c = 0.61 term at 0.10 Hz, so its
    tau fell off the 0.05-0.16 Hz trend of every later stage. Which term is
    "main" is then a definition, not a measurement, and the one used is the
    lower-frequency term: the double-layer / pore-size polarization the forward
    model describes, with Maxwell-Wagner and similar interfacial terms above it.
    (Choosing the term nearer the sigma'' maximum fails when a narrower
    high-frequency term is the taller one.) The split is flagged as ambiguous
    because d_sigma depends on it.
    """
    margin = 10.0 ** edge_margin_decades
    lo, hi = float(f[0]) * margin, float(f[-1]) / margin
    peaks = [1.0 / (2.0 * np.pi * 10.0 ** lt) for _d, lt, _c in terms]
    if all(lo <= p <= hi for p in peaks):
        return int(np.argmin(peaks)), True
    area = [float(np.sum(cole_cole_sigma_imag(f, d, 10.0 ** lt, c))) for d, lt, c in terms]
    return int(np.argmax(area)), False


# Hard cap per start. A spectrum the model cannot follow (e.g. instrument coupling left in the band) otherwise
# runs every start to 20000 evaluations: about a minute per sweep. Hitting the cap is reported as a warning.
_MAX_NFEV_PER_START = 2000


def _fit_terms(f: np.ndarray, s: np.ndarray, n_terms: int):
    """Least squares for one or two Cole-Cole terms, multi-start; best by cost.

    Returns None when no start converges for two terms (one term always returns).
    """
    lo = math.log10(1.0 / (2 * np.pi * f[-1])) - 3.0
    hi = math.log10(1.0 / (2 * np.pi * f[0])) + 3.0
    peak_lt = math.log10(1.0 / (2.0 * np.pi * f[int(np.argmax(s))]))
    amp = float(max(s.max(), 1e-12)) * 2.0
    if n_terms == 1:
        starts = [[amp, peak_lt, 0.5]]
        bounds = ([1e-12, lo, _MIN_C], [np.inf, hi, 1.0])
    else:
        band_lt = np.linspace(lo + 3.0, hi - 3.0, 4)
        edges = [lo + 2.0, hi - 2.0]                       # a term just outside the band
        starts = [[amp / 2, a, 0.4, amp / 2, b, 0.5] for a in [peak_lt, *band_lt] for b in edges]
        bounds = ([1e-12, lo, _MIN_C] * 2, [np.inf, hi, 1.0] * 2)

    def residuals(p):
        out = -s.copy()
        for j in range(n_terms):
            out = out + cole_cole_sigma_imag(f, p[3 * j], 10.0 ** p[3 * j + 1], p[3 * j + 2])
        return out
    best = None
    for x0 in starts:
        x0 = [min(max(v, lb + 1e-9), ub - 1e-9) for v, lb, ub in zip(x0, *bounds)]
        try:
            r = least_squares(residuals, x0=x0, bounds=bounds, max_nfev=_MAX_NFEV_PER_START)
        except ValueError:
            continue
        if best is None or r.cost < best.cost:
            best = r
    if best is None and n_terms == 1:
        raise ValueError("the one-term fit did not run")
    return best
