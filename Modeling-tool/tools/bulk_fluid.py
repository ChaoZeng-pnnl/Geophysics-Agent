"""Pore-fluid conductivity from bulk sigma', anchored where the water is known.

The time-axis reconciliation infers when each SIP stage met which effluent
sample from the shape of two curves, assuming one constant flow rate. On the
apatite column that assumption is false: the protocol (PNNL-30440, App. A.1.5)
injects about 3 pore volumes, then holds the column static for about six weeks,
then flushes. No single PV-per-day mapping exists.

This takes the other route the data allow. A stage whose pore water is known --
the pre-injection stage saturated with artificial groundwater -- fixes the
column's apparent formation factor, F = sigma_w / (sigma' - sigma_s). Every other
stage then gets sigma_w = F (sigma' - sigma_s), with no flow mapping at all. Where
an independent fluid measurement exists (an effluent window the protocol ties to
a stage), the derived value is scored against it: agreement supports a constant
F and surface term; disagreement means the bulk change was not all fluid.
"""
from __future__ import annotations

import math
from typing import Annotated, List, Optional

from src.schema import BulkDerivedFluid, BulkDerivedFluidStage, FluidCheck
from tools.inverse import fluid_state_from_conductivity

_CHECK_LIMIT = 2.0


def fluid_from_bulk_conductivity(
    labels: Annotated[List[str], "Stage labels."],
    sigma_bulk_us_cm: Annotated[List[float], "Bulk real conductivity sigma' per stage (uS/cm)."],
    reference_index: Annotated[int, "The stage whose pore water is known (e.g. pre-injection)."],
    reference_fluid_us_cm: Annotated[float, "That stage's pore-water conductivity (uS/cm)."],
    reference_fluid_std_us_cm: Annotated[float, "Its 1-sigma (uS/cm). Required: it sets F's error."],
    surface_conductivity_us_cm: Annotated[
        float, "Bulk surface-conduction term sigma_s (uS/cm), held constant. 0 if unknown."
    ] = 0.0,
    surface_conductivity_std_us_cm: float = 0.0,
    lab_formation_factor: Annotated[
        Optional[float], "A formation factor measured on other columns, to compare (not used)."
    ] = None,
    lab_formation_factor_std: Optional[float] = None,
    check_labels: Annotated[
        Optional[List[str]], "Stages with an independent fluid measurement (e.g. an effluent window)."
    ] = None,
    check_fluid_us_cm: Optional[List[float]] = None,
    check_fluid_std_us_cm: Optional[List[float]] = None,
    temperature_c: float = 20.0,
) -> BulkDerivedFluid:
    """Derive each stage's pore-fluid conductivity from bulk sigma', with no flow mapping.

    Use when the protocol says the flow was not constant (static periods,
    injections) so a single pore-volume-per-day mapping does not exist. Assumes
    the formation factor and surface conduction stay as at the reference stage;
    the checks against independent fluid measurements are what test that, and
    a failed check is a finding (porosity or surface changed), not an error.
    """
    n = len(labels)
    if len(sigma_bulk_us_cm) != n:
        raise ValueError(f"sigma_bulk_us_cm has {len(sigma_bulk_us_cm)} entries for {n} stages.")
    if not 0 <= reference_index < n:
        raise ValueError(f"reference_index {reference_index} is outside 0..{n - 1}.")
    if reference_fluid_us_cm <= 0 or reference_fluid_std_us_cm <= 0:
        raise ValueError("The reference fluid conductivity and its std must be positive.")
    ref_bulk = sigma_bulk_us_cm[reference_index]
    if ref_bulk - surface_conductivity_us_cm <= 0:
        raise ValueError(
            f"Reference bulk sigma' {ref_bulk:g} uS/cm is not above the surface term "
            f"{surface_conductivity_us_cm:g}; the formation factor is undefined."
        )

    fluid_part = ref_bulk - surface_conductivity_us_cm
    f_app = reference_fluid_us_cm / fluid_part
    rel_f = math.hypot(reference_fluid_std_us_cm / reference_fluid_us_cm,
                       surface_conductivity_std_us_cm / fluid_part)
    f_std = f_app * rel_f

    stages: List[BulkDerivedFluidStage] = []
    by_label = {}
    for label, bulk in zip(labels, sigma_bulk_us_cm):
        part = bulk - surface_conductivity_us_cm
        if part <= 0:
            raise ValueError(f"Stage {label}: bulk sigma' {bulk:g} is not above the surface term.")
        sw = f_app * part
        sw_std = sw * math.hypot(rel_f, surface_conductivity_std_us_cm / part)
        state = fluid_state_from_conductivity(sw, temperature_c=temperature_c)
        stage = BulkDerivedFluidStage(
            label=label, sigma_bulk_us_cm=bulk, fluid_conductivity_us_cm=sw,
            fluid_conductivity_std_us_cm=sw_std, fluid_conductivity_s_m=sw * 1e-4,
            ionic_strength_mol_l=state.ionic_strength_mol_l)
        stages.append(stage)
        by_label[label] = stage

    checks: List[FluidCheck] = []
    if check_labels:
        if not (check_fluid_us_cm and check_fluid_std_us_cm
                and len(check_labels) == len(check_fluid_us_cm) == len(check_fluid_std_us_cm)):
            raise ValueError("check_labels, check_fluid_us_cm and check_fluid_std_us_cm must align.")
        for label, val, std in zip(check_labels, check_fluid_us_cm, check_fluid_std_us_cm):
            if label not in by_label:
                raise ValueError(f"Check label {label!r} is not a stage.")
            s = by_label[label]
            comb = math.hypot(s.fluid_conductivity_std_us_cm, std)
            res = (s.fluid_conductivity_us_cm - val) / comb
            checks.append(FluidCheck(
                label=label, derived_us_cm=s.fluid_conductivity_us_cm,
                derived_std_us_cm=s.fluid_conductivity_std_us_cm, independent_us_cm=val,
                independent_std_us_cm=std, ratio=s.fluid_conductivity_us_cm / val,
                residual_sigma=round(res, 3), consistent=abs(res) <= _CHECK_LIMIT))

    conflict = None
    if lab_formation_factor:
        comb = math.hypot(f_std, lab_formation_factor_std or 0.0)
        conflict = round((f_app - lab_formation_factor) / comb, 2)

    failed = [c for c in checks if not c.consistent]
    text = (f"Apparent formation factor {f_app:.2f} +/- {f_std:.2f}, fixed by {labels[reference_index]} "
            f"({reference_fluid_us_cm:g} uS/cm water at sigma' {ref_bulk:g}).")
    if conflict is not None and abs(conflict) > 2:
        text += (f" The lab value {lab_formation_factor:g} disagrees by {conflict:+.1f} sigma, so it "
                 f"does not describe this column -- different packing, or a cell constant "
                 f"estimated from geometry rather than calibrated.")
    if checks and not failed:
        text += (" Every independent fluid check agrees within 2 sigma: the bulk changes are "
                 "explained by the pore fluid with F and the surface term unchanged.")
    elif failed:
        text += (" Checks at " + ", ".join(f"{c.label} (derived/measured {c.ratio:.2f}, "
                                            f"{c.residual_sigma:+.1f} sigma)" for c in failed)
                 + " disagree: there the bulk change was not all pore fluid -- the formation "
                   "factor (porosity, clogging) or the surface conduction changed, or the "
                   "independent measurement is not the water at that stage.")

    return BulkDerivedFluid(
        reference_label=labels[reference_index], apparent_formation_factor=f_app,
        apparent_formation_factor_std=f_std, surface_conductivity_us_cm=surface_conductivity_us_cm,
        stages=stages, checks=checks, lab_formation_factor=lab_formation_factor,
        lab_formation_factor_conflict_sigma=conflict, interpretation=text,
        limitations=[
            "Assumes F and the surface term stay as at the reference stage. Precipitation "
            "that reduces porosity raises F; coatings change surface conduction. The checks "
            "test this only where an independent fluid measurement exists.",
            "Derived sigma_w uses sigma' itself, so it is not independent of the SIP data; "
            "m x sigma_w from it is the normalized chargeability, m x sigma' scaled by F.",
            "Ionic strength is the NaCl equivalent of the derived conductance.",
        ],
    )
