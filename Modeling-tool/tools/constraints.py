"""Independent measurements reduced to constraints the forward fit can weigh.

tau constrains only r^2/D_eff and chargeability only Sigma_s/r, so the SIP data
alone fixes two combinations of three parameters and one has to come from
somewhere else. Until now that was a held D_eff -- an assumption. A measured
pore-size distribution (XCT, mercury intrusion) is a measurement instead, and
also replaces the assumed distribution width (0.3 x radius) with an observed one.
"""
from __future__ import annotations

import math
from typing import Annotated, List, Literal, Optional

import numpy as np

from src.schema import PoreSizeConstraint

# What the relaxation responds to is not settled: pore-body radius, throat
# radius and grain radius all appear in the literature (Revil 2012; Titov 2002;
# Schwarz 1962), and they differ by factors of 2-5 in the same packing. XCT
# measures pore bodies. Half the value is the default allowance for that
# mismatch -- wide enough that a radius the SIP data contradicts can move, narrow
# enough that it still breaks the degeneracy.
_DEFAULT_REPRESENTATIVENESS = 0.5


def pore_size_constraint(
    pore_radii_m: Annotated[
        Optional[List[float]],
        "Individual pore radii (m), one per segmented pore. Give these OR binned data.",
    ] = None,
    bin_radius_m: Annotated[
        Optional[List[float]], "Bin-centre radii (m) of a pore-size distribution."
    ] = None,
    bin_fraction: Annotated[
        Optional[List[float]],
        "Fraction in each bin (any scale; normalised here). Say how it is weighted.",
    ] = None,
    bin_weighting: Annotated[
        Literal["number", "volume"],
        "'volume' for a pore-volume distribution (XCT and MICP usually report this); "
        "'number' for a count. Volume weighting is converted by dividing by r^3.",
    ] = "volume",
    voxel_size_m: Annotated[
        Optional[float],
        "XCT voxel edge (m). Pores below about two voxels across are not resolved and "
        "are excluded, with the excluded fraction reported.",
    ] = None,
    representativeness_relative_error: Annotated[
        float,
        "Relative error allowed for the measured pore not being the length scale the "
        "relaxation responds to (pore body vs throat vs grain). Default 0.5.",
    ] = _DEFAULT_REPRESENTATIVENESS,
) -> PoreSizeConstraint:
    """Turn a measured pore-size distribution into a pore-radius constraint.

    Returns `fit_arguments` -- measured_pore_radius_m, measured_pore_radius_std_m
    and pore_radius_std_fraction -- to pass to modeling_fit_forward_to_stages
    unchanged. With a measured radius the fit no longer needs D_eff held: all
    three parameters become recoverable, and the result says how far the SIP data
    pulled the radius from this measurement.

    The radius is number-weighted, matching the forward model's lognormal pore
    population. A volume-weighted distribution is dominated by the largest pores
    and would overstate the radius by a large factor if passed as-is.
    """
    if representativeness_relative_error <= 0:
        raise ValueError("representativeness_relative_error must be positive.")

    if pore_radii_m is not None:
        if bin_radius_m is not None or bin_fraction is not None:
            raise ValueError("Give either pore_radii_m or binned data, not both.")
        r = np.asarray(pore_radii_m, dtype=float)
        w = np.ones_like(r)
        counted = True
    else:
        if bin_radius_m is None or bin_fraction is None:
            raise ValueError("Give pore_radii_m, or both bin_radius_m and bin_fraction.")
        r = np.asarray(bin_radius_m, dtype=float)
        w = np.asarray(bin_fraction, dtype=float)
        if r.shape != w.shape:
            raise ValueError(f"{r.size} bin radii but {w.size} fractions.")
        if np.any(w < 0):
            raise ValueError("bin_fraction must be non-negative.")
        if bin_weighting == "volume":
            w = w / r ** 3
        counted = False

    if r.size == 0 or not np.all(np.isfinite(r)) or np.any(r <= 0):
        raise ValueError("Pore radii must be finite and positive.")

    limit = voxel_size_m if voxel_size_m else None   # radius of a 2-voxel pore
    resolved = r >= limit if limit else np.ones_like(r, dtype=bool)
    total = float(w.sum())
    excluded = 0.0 if total == 0 else float(w[~resolved].sum() / total)
    r, w = r[resolved], w[resolved]
    if r.size < 2 or float(w.sum()) <= 0:
        raise ValueError(
            "Fewer than two resolved pores or bins remain above the resolution limit; "
            "there is no distribution to summarise."
        )

    w = w / w.sum()
    mean = float(np.sum(w * r))
    std = float(math.sqrt(np.sum(w * (r - mean) ** 2)))
    spread = std / mean

    sampling = None
    if counted:
        sampling = std / math.sqrt(r.size)
    rep = representativeness_relative_error * mean
    total_std = math.sqrt(rep ** 2 + (sampling or 0.0) ** 2)

    limitations: List[str] = [
        f"The constraint allows {representativeness_relative_error:.0%} for the measured "
        "pore not being the relaxation length scale. XCT resolves pore bodies; the "
        "polarization may respond to throats or grains, which differ by factors of 2-5. "
        "A large pull of the fitted radius away from this value is a finding about that, "
        "not a failed fit.",
    ]
    if excluded > 0:
        limitations.append(
            f"{excluded:.1%} of the {'pores' if counted else 'number-weighted distribution'} "
            f"fell below the resolution limit (radius {limit:.3g} m) and were excluded. "
            f"The true number-weighted mean is smaller than reported."
        )
    if excluded > 0.3:
        limitations.append(
            "More than 30% of the population is unresolved, so the mean is dominated by "
            "what the scan could see. Treat the radius as an upper bound."
        )
    if not counted:
        limitations.append(
            "Binned input carries no pore count, so no sampling error is included."
        )

    return PoreSizeConstraint(
        measured_pore_radius_m=mean,
        measured_pore_radius_std_m=total_std,
        pore_radius_spread_fraction=spread,
        sampling_std_m=sampling,
        representativeness_relative_error=representativeness_relative_error,
        n_used=int(r.size) if counted else None,
        fraction_excluded_below_resolution=excluded,
        resolution_limit_radius_m=limit,
        fit_arguments={
            "measured_pore_radius_m": mean,
            "measured_pore_radius_std_m": total_std,
            "pore_radius_std_fraction": spread,
        },
        interpretation=(
            f"Number-weighted pore radius {mean * 1e6:.3g} +/- {total_std * 1e6:.2g} um "
            f"(distribution width {spread:.2f} x radius). Pass fit_arguments to "
            f"modeling_fit_forward_to_stages; with it, D_eff need not be held."
        ),
        limitations=limitations,
    )
