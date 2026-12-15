"""PHREEQC speciation and mineral saturation tools.

Backed by phreeqpython (Python bindings to the PHREEQC 3 engine — no subprocess).
All tools are deterministic; no LLM calls.

Mineral policy follows the same scheme as the sip_mvp geochemical_agent:
  allow_fast_precipitation   — thermodynamically and kinetically fast (e.g. FeS)
  allow_equilibrium_check    — thermodynamically allowed, check SI
  report_si_only             — kinetically inhibited at experiment timescales

Database: defaults to database/wateq4f_PWN_fixed.dat in this repository — a
corrected copy of the wateq4f_PWN.dat that phreeqpython ships, rebuilt by
database/build_fixed_database.py.  The shipped copy does not load at all (three
"Expecting log k" errors) and defines no diffusion coefficients for the major
ions, so it cannot compute specific conductance; both are repaired there.  It is
the only bundled database carrying phosphorus (PO4, Hydroxyapatite, Fluorapatite)
alongside Mackinawite, Greigite, Pyrite, Goethite and Siderite.  Pyrophosphate is
absent from every bundled database and is not modelled.  Override with the
PHREEQC_DATABASE env var (a bare filename resolves inside the phreeqpython
package, an absolute path is used as given).

Parameter naming: all parameters use pure snake_case so that langchain-mcp-adapters
(which lowercases all JSON schema property names) passes them through without a
case-mismatch pydantic validation error.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
import functools
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.schema import (
    AqueousState,
    MineralSiUnavailable,
    PhreeqcSpeciationResult,
    PrecipitationEquilibrationResult,
    SaturationIndex,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

# Database.  The default is the corrected wateq4f copy kept in this repository;
# see the module docstring and database/build_fixed_database.py for what was
# wrong with the shipped one and where each correction came from.  vitens.dat,
# the phreeqpython default this used to fall through to, has no phosphorus at
# all, so it cannot represent the column chemistry this project models.
_DEFAULT_DATABASE = str(Path(__file__).resolve().parent.parent / "database" / "wateq4f_PWN_fixed.dat")
_DATABASE: str = os.environ.get("PHREEQC_DATABASE") or _DEFAULT_DATABASE
_OUTPUT_DIR = os.environ.get("MODELING_OUTPUT_DIR") or None

_TARGET_MINERALS: List[str] = [
    "Mackinawite", "Pyrite", "Greigite", "Siderite",
    "Goethite", "Ferrihydrite", "Lepidocrocite",
    "Calcite", "Dolomite", "Aragonite",
    # Phosphate phases, reachable only since the database carries phosphorus.
    "Hydroxyapatite", "Vivianite",
]

_MINERAL_POLICY: Dict[str, str] = {
    "Mackinawite":    "allow_fast_precipitation",
    "Pyrite":         "report_si_only",
    "Greigite":       "allow_fast_precipitation",
    "Siderite":       "allow_equilibrium_check",
    "Goethite":       "allow_equilibrium_check",
    "Ferrihydrite":   "allow_equilibrium_check",
    "Lepidocrocite":  "allow_equilibrium_check",
    "Calcite":        "report_si_only",
    "Dolomite":       "report_si_only",
    "Aragonite":      "report_si_only",
    # Crystalline apatite does not nucleate directly at column temperatures; it
    # forms through amorphous calcium-phosphate precursors that SIP cannot tell
    # apart from it.  A positive SI here is a statement about the water, not
    # evidence that apatite is present, so this stays report-only until solid-
    # phase work (XRD/EXAFS/SEM) says otherwise.
    "Hydroxyapatite": "report_si_only",
    "Vivianite":      "report_si_only",
}

# Molar volumes (m³/mol) for converting mol/L precipitated → volume fraction.
# Used by couple_phreeqc_to_sip() in sip_mechanistic.py.
MINERAL_MOLAR_VOLUMES_M3_MOL: Dict[str, float] = {
    "Mackinawite":   2.04e-5,   # FeS: MW=87.9 g/mol, ρ≈4.3 g/cm³
    "Greigite":      7.21e-5,   # Fe3S4: MW=295.8 g/mol, ρ≈4.1 g/cm³
    "Pyrite":        2.39e-5,   # FeS2: MW=120.0 g/mol, ρ≈5.01 g/cm³
    "Goethite":      2.07e-5,   # FeOOH: MW=88.85 g/mol, ρ≈4.3 g/cm³
    "Ferrihydrite":  2.16e-5,   # Fe(OH)3 approx: MW≈106.9 g/mol, ρ≈3.8 g/cm³
    "Lepidocrocite": 2.26e-5,   # FeOOH polymorph: similar to Goethite
    "Siderite":      2.94e-5,   # FeCO3: MW=115.86 g/mol, ρ≈3.94 g/cm³
    "Calcite":       3.69e-5,   # CaCO3: MW=100.09 g/mol, ρ≈2.71 g/cm³
    "Dolomite":      6.44e-5,   # CaMg(CO3)2: MW=184.4 g/mol, ρ≈2.86 g/cm³
    # Masses computed from the formula; densities are the standard mineralogical
    # values.  The database defines no -Vm for these phases, so there is nothing
    # to take from it.
    "Hydroxyapatite": 1.590e-4,  # Ca5(PO4)3OH: MW=502.31 g/mol, ρ≈3.16 g/cm³
    "Vivianite":      1.893e-4,  # Fe3(PO4)2·8H2O: MW=501.60 g/mol, ρ≈2.65 g/cm³
    "Aragonite":     3.40e-5,   # CaCO3 polymorph: MW=100.09 g/mol, ρ≈2.95 g/cm³
}

# Primary element trackers for mass-balance precipitation accounting.
# Key: mineral name. Value: (element_symbol, stoichiometric_coefficient).
_MINERAL_FE_STOICH: Dict[str, float] = {
    "Mackinawite":   1.0,   # FeS
    "Greigite":      3.0,   # Fe3S4
    "Pyrite":        1.0,   # FeS2
    "Goethite":      1.0,   # FeOOH
    "Ferrihydrite":  1.0,   # Fe(OH)3
    "Lepidocrocite": 1.0,   # FeOOH
    "Siderite":      1.0,   # FeCO3
}

logger = logging.getLogger(__name__)

_SI_SENTINEL = -100.0   # phreeqpython uses ~-999 for "not computable"

# Smallest change in a dissolved total (mmol/kgw) treated as real movement
# rather than solver noise.
_MMOL_EPS = 1e-9

# How far above zero a final SI may sit and still count as equilibrium. The
# solver lands within ~1e-3 of zero when it converges, so anything above this
# means the phase was re-supersaturated after its own equalize() call.
_SI_EQUILIBRIUM_TOL = 0.05

# Wall-clock budget for one tool call, in seconds (PHREEQC_TIMEOUT_S).
# CLAUDE.md requires a timeout on every PHREEQC call. phreeqpython is in-process
# (no subprocess to kill) and the engine holds the GIL inside a C extension
# while it solves, so a budget can only be enforced BETWEEN engine calls, not
# during one. That is where this call spends its time: simulate_equilibrium_
# precipitation runs one add_solution, then one equalize plus four total()
# lookups per allowed mineral, then an si() per target mineral — tens of engine
# calls, any of which can be slow to converge. The deadline stops the walk and
# reports how far it got; it cannot interrupt a single hung engine call, and
# this says so rather than implying a guarantee it does not provide.
_DEFAULT_TIMEOUT_S = 60.0


def _timeout_s() -> float:
    raw = os.environ.get("PHREEQC_TIMEOUT_S", "").strip()
    if not raw:
        return _DEFAULT_TIMEOUT_S
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(
            f"PHREEQC_TIMEOUT_S must be a number of seconds, got {raw!r}."
        ) from exc
    if value <= 0:
        raise RuntimeError(
            f"PHREEQC_TIMEOUT_S must be positive, got {value}."
        )
    return value


class PhreeqcTimeout(RuntimeError):
    """A PHREEQC tool call ran past PHREEQC_TIMEOUT_S."""


class _Deadline:
    """A wall-clock budget checked between engine calls."""

    def __init__(self, budget_s: float):
        self.budget_s = budget_s
        self.started = time.monotonic()

    @property
    def elapsed_s(self) -> float:
        return time.monotonic() - self.started

    def check(self, stage: str) -> None:
        if self.elapsed_s > self.budget_s:
            raise PhreeqcTimeout(
                f"PHREEQC exceeded its {self.budget_s:g} s budget "
                f"({self.elapsed_s:.1f} s elapsed) at: {stage}. Raise "
                "PHREEQC_TIMEOUT_S, or reduce the number of minerals in the "
                "call. Note the budget is checked between engine calls, so a "
                "single non-converging solve can overrun it."
            )


# ---------------------------------------------------------------------------
# Engine singleton
# ---------------------------------------------------------------------------

@lru_cache(maxsize=4)
def _engine(database: Optional[str]):
    """Load a PHREEQC engine, or raise if the database did not actually load.

    phreeqpython's load_database() records the number of errors PHREEQC hit and
    returns normally either way, so a database that failed to parse produces an
    engine that answers every later query with "No database is loaded" — far
    from the thing that was actually wrong.  The copy of wateq4f_PWN.dat shipped
    inside phreeqpython fails exactly like this (three "Expecting log k"
    errors), which is why this repository carries a corrected one.  Check the
    count here so the failure is reported where it happens.
    """
    from phreeqpython import PhreeqPython

    engine = PhreeqPython(database=database) if database else PhreeqPython()

    error_count = getattr(engine.ip, "phc_database_error_count", 0) or 0
    if error_count:
        detail = engine.ip.get_error_string().strip() or "(engine reported no detail)"
        raise RuntimeError(
            f"PHREEQC refused to load the database {database!r}: {error_count} error(s). "
            f"Every speciation call against this engine would fail with 'No database "
            f"is loaded'. PHREEQC said:\n{detail}"
        )
    return engine


# IPhreeqc is a single-instance C library with global state, and _engine is
# cached, so every tool in this service shares one engine. FastMCP serves
# requests concurrently and the model issues tool calls in parallel, so two
# PHREEQC-backed tools can enter the engine at the same time. That is not slow
# or wrong, it is a segfault: the container exits 139 and every in-flight
# request dies with it. Observed in production -- three concurrent calls to
# modeling_fluid_state_from_conductivity and modeling_run_phreeqc_speciation
# took the service down and ECS restarted it.
#
# Hold this for the whole span of a tool's engine use, not per call: a
# speciation that creates a solution, reads it and forgets it must not be
# interleaved with another tool doing the same.
_ENGINE_LOCK = threading.RLock()


def serialise_engine(fn):
    """Run `fn` holding the engine lock, so no two tools are inside PHREEQC at once.

    A decorator rather than a `with` block inside each function: it covers the
    whole call including the parts that read a Solution afterwards, it releases
    on every path including exceptions, and it cannot be half-applied. The lock
    is re-entrant so one decorated tool may call another.

    Uncontended acquisition costs nothing measurable. The lock is for the
    concurrent case, where the alternative is a segfault.
    """
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        with _ENGINE_LOCK:
            return fn(*args, **kwargs)

    return wrapper


def _get_engine():
    """Deprecated: use `with phreeqc_engine() as engine:` so access is serialised.

    Kept so an external caller does not break, but it hands out the shared
    engine with no lock held, which is exactly how the service was crashed.
    """
    return _engine(_DATABASE)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _specific_conductance_uS_cm(sol) -> Optional[float]:
    """PHREEQC's specific conductance in µS/cm, or None if it gave nothing usable.

    phreeqpython exposes this as Solution.sc and returns µS/cm: a 1 mM NaCl
    solution comes back as 123 µS/cm, which matches the textbook value, and
    10 mM as 1176 µS/cm. Reported here because the SIP tools need a pore-fluid
    conductivity and, without this, the only one on offer was a default.

    The engine can return 0 for a solution with no charge carriers, and a
    non-positive conductivity is not a measurement of anything, so it is
    reported as absent rather than passed on as a number.
    """
    raw = getattr(sol, "sc", None)
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        logger.warning("PHREEQC returned a non-numeric specific conductance %r.", raw)
        return None
    if not math.isfinite(value) or value <= 0.0:
        logger.warning(
            "PHREEQC returned a specific conductance of %r µS/cm, which cannot be used "
            "as a fluid conductivity; reporting it as unavailable.", value,
        )
        return None
    return value


def _aqueous_state(sol) -> AqueousState:
    sc_uS_cm = _specific_conductance_uS_cm(sol)
    return AqueousState(
        pH=float(sol.pH),
        pe=float(sol.pe),
        ionic_strength_mol_L=float(sol.I),
        temperature_C=float(sol.temperature),
        density_kg_L=float(sol.density) if hasattr(sol, "density") else None,
        specific_conductance_uS_cm=round(sc_uS_cm, 4) if sc_uS_cm is not None else None,
        # 1 µS/cm = 1e-4 S/m.
        fluid_conductivity_S_m=round(sc_uS_cm * 1e-4, 10) if sc_uS_cm is not None else None,
    )


def _compute_si_list(
    sol, minerals: List[str], deadline: Optional["_Deadline"] = None
) -> Tuple[List[SaturationIndex], List[MineralSiUnavailable]]:
    """Saturation indices, plus the minerals that produced none and why.

    The failures used to be dropped on the floor, which made "this database
    has no Greigite" indistinguishable from "Greigite is undersaturated" —
    both just left the mineral out of the list. An absent SI is not a negative
    SI, and the caller cannot say so unless it is told.

    Note what this can and cannot distinguish: phreeqpython's si() returns a
    sentinel rather than raising for a phase the database does not define, so
    that case and "an element of the formula is absent from the solution" both
    arrive as no_value_returned. equalize() does raise for an undefined phase,
    which is why minerals_skipped is the authoritative database-presence signal.
    """
    result: List[SaturationIndex] = []
    unavailable: List[MineralSiUnavailable] = []
    for mineral in minerals:
        if deadline is not None:
            deadline.check(f"saturation index for {mineral}")
        try:
            si = sol.si(mineral)
        except Exception as exc:
            unavailable.append(MineralSiUnavailable(
                mineral=mineral,
                reason="engine_error",
                detail=str(exc)[:200] or None,
            ))
            continue
        if si is None or si < _SI_SENTINEL:
            unavailable.append(MineralSiUnavailable(
                mineral=mineral,
                reason="no_value_returned",
                detail=None if si is None else f"engine returned SI={si:g}",
            ))
            continue
        result.append(SaturationIndex(
            mineral=mineral,
            SI=round(float(si), 4),
            policy=_MINERAL_POLICY.get(mineral, "allow_equilibrium_check"),
        ))
    return result, unavailable


def _save_output(label: str, data: dict) -> Optional[str]:
    if not _OUTPUT_DIR:
        return None
    out_dir = Path(_OUTPUT_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{label}.json"
    path.write_text(json.dumps(data, indent=2))
    return str(path)


# ---------------------------------------------------------------------------
# Public tool functions
# ---------------------------------------------------------------------------

@serialise_engine
def run_phreeqc_speciation(
    ph: float = 7.0,
    temp_c: float = 25.0,
    pe: float = 4.0,
    ferrous_mg_l: Optional[float] = None,
    ferric_mg_l: Optional[float] = None,
    sulfate_mg_l: Optional[float] = None,
    sulfide_mg_l: Optional[float] = None,
    ca_mg_l: Optional[float] = None,
    mg_mg_l: Optional[float] = None,
    na_mg_l: Optional[float] = None,
    k_mg_l: Optional[float] = None,
    cl_mg_l: Optional[float] = None,
    phosphate_mg_l_as_p: Optional[float] = None,
    alkalinity_mg_l_as_caco3: Optional[float] = None,
    minerals: Optional[List[str]] = None,
    output_label: Optional[str] = None,
) -> PhreeqcSpeciationResult:
    """Run PHREEQC solution speciation and return saturation indices.

    Parameters
    ----------
    ph : solution pH.
    temp_c : temperature in degrees C.
    pe : redox potential (electron activity).
    ferrous_mg_l : dissolved Fe(II) / ferrous iron in mg/L.
    ferric_mg_l : dissolved Fe(III) / ferric iron in mg/L.
    sulfate_mg_l : dissolved sulfate (S(6)) in mg/L.
    sulfide_mg_l : dissolved sulfide (S(-2)) in mg/L.
    ca_mg_l, mg_mg_l, na_mg_l, k_mg_l, cl_mg_l : major ions in mg/L.
    phosphate_mg_l_as_p : dissolved phosphate in mg/L **as P**, not as PO4 — the
        database's gram-formula weight for this element is 30.9738 (atomic P), so
        a value entered as PO4 would be 3.07x too high. Requires a database with
        phosphorus; the default has it, most others do not.
    alkalinity_mg_l_as_caco3 : total alkalinity expressed as CaCO3 (mg/L).
    minerals : list of minerals to report SI for; defaults to all target minerals.
    output_label : if set and MODELING_OUTPUT_DIR is configured, write result JSON.
    """
    sol_dict: Dict[str, Any] = {"units": "mg/l", "temp": temp_c, "pH": ph, "pe": pe}

    if ferrous_mg_l is not None:
        sol_dict["Fe(2)"] = ferrous_mg_l
    if ferric_mg_l is not None:
        sol_dict["Fe(3)"] = ferric_mg_l
    if sulfate_mg_l is not None:
        sol_dict["S(6)"] = sulfate_mg_l
    if sulfide_mg_l is not None:
        sol_dict["S(-2)"] = sulfide_mg_l
    if ca_mg_l is not None:
        sol_dict["Ca"] = ca_mg_l
    if mg_mg_l is not None:
        sol_dict["Mg"] = mg_mg_l
    if na_mg_l is not None:
        sol_dict["Na"] = na_mg_l
    if k_mg_l is not None:
        sol_dict["K"] = k_mg_l
    if cl_mg_l is not None:
        sol_dict["Cl"] = cl_mg_l
    if phosphate_mg_l_as_p is not None:
        sol_dict["P"] = phosphate_mg_l_as_p
    if alkalinity_mg_l_as_caco3 is not None:
        sol_dict["Alkalinity"] = f"{alkalinity_mg_l_as_caco3} as CaCO3"

    deadline = _Deadline(_timeout_s())
    engine = _engine(_DATABASE)
    try:
        sol = engine.add_solution(sol_dict)
    except Exception as exc:
        raise RuntimeError(f"PHREEQC speciation failed: {exc}") from exc
    deadline.check("initial speciation")

    target = minerals or _TARGET_MINERALS
    si_list, si_unavailable = _compute_si_list(sol, target, deadline)
    supersaturated = [s.mineral for s in si_list if s.SI > 0]

    database_name = Path(_DATABASE).name
    result = PhreeqcSpeciationResult(
        database_used=database_name,
        aqueous_state=_aqueous_state(sol),
        saturation_indices=si_list,
        supersaturated_minerals=supersaturated,
        saturation_indices_unavailable=si_unavailable,
        solution_input_summary={k: v for k, v in sol_dict.items() if k != "units"},
    )

    if output_label:
        path = _save_output(f"speciation_{output_label}", result.model_dump())
        result = result.model_copy(update={"metadata_path": path})

    return result


@serialise_engine
def simulate_equilibrium_precipitation(
    ph: float = 7.0,
    temp_c: float = 25.0,
    pe: float = 4.0,
    ferrous_mg_l: Optional[float] = None,
    ferric_mg_l: Optional[float] = None,
    sulfate_mg_l: Optional[float] = None,
    sulfide_mg_l: Optional[float] = None,
    ca_mg_l: Optional[float] = None,
    mg_mg_l: Optional[float] = None,
    na_mg_l: Optional[float] = None,
    k_mg_l: Optional[float] = None,
    cl_mg_l: Optional[float] = None,
    phosphate_mg_l_as_p: Optional[float] = None,
    alkalinity_mg_l_as_caco3: Optional[float] = None,
    minerals_to_allow: Optional[List[str]] = None,
    output_label: Optional[str] = None,
) -> PrecipitationEquilibrationResult:
    """Equilibrate a solution against specified minerals and report precipitation amounts.

    Uses PHREEQC EQUILIBRIUM_PHASES to precipitate minerals until SI <= 0.
    This is a thermodynamic equilibrium calculation — kinetics are not modelled.

    Parameters
    ----------
    minerals_to_allow : minerals allowed to precipitate; defaults to fast-precipitation phases.
    All other parameters same as run_phreeqc_speciation.
    """
    sol_dict: Dict[str, Any] = {"units": "mg/l", "temp": temp_c, "pH": ph, "pe": pe}
    if ferrous_mg_l is not None:
        sol_dict["Fe(2)"] = ferrous_mg_l
    if ferric_mg_l is not None:
        sol_dict["Fe(3)"] = ferric_mg_l
    if sulfate_mg_l is not None:
        sol_dict["S(6)"] = sulfate_mg_l
    if sulfide_mg_l is not None:
        sol_dict["S(-2)"] = sulfide_mg_l
    if ca_mg_l is not None:
        sol_dict["Ca"] = ca_mg_l
    if mg_mg_l is not None:
        sol_dict["Mg"] = mg_mg_l
    if na_mg_l is not None:
        sol_dict["Na"] = na_mg_l
    if k_mg_l is not None:
        sol_dict["K"] = k_mg_l
    if cl_mg_l is not None:
        sol_dict["Cl"] = cl_mg_l
    if phosphate_mg_l_as_p is not None:
        sol_dict["P"] = phosphate_mg_l_as_p
    if alkalinity_mg_l_as_caco3 is not None:
        sol_dict["Alkalinity"] = f"{alkalinity_mg_l_as_caco3} as CaCO3"

    allowed = minerals_to_allow or [
        m for m, p in _MINERAL_POLICY.items()
        if p in {"allow_fast_precipitation", "allow_equilibrium_check"}
    ]

    deadline = _Deadline(_timeout_s())
    engine = _engine(_DATABASE)
    try:
        sol_initial = engine.add_solution(sol_dict)
    except Exception as exc:
        raise RuntimeError(f"PHREEQC initial speciation failed: {exc}") from exc
    deadline.check("initial speciation")

    initial_state = _aqueous_state(sol_initial)

    # equalize() takes a list of mineral name strings and modifies the solution in place.
    # Try each mineral individually so missing phases don't abort the whole calculation.
    # Amounts precipitated are recovered via element mass balance (Fe, S) because
    # phreeqpython v2 does not expose per-phase moles through a public API.
    available_minerals: List[str] = []
    skipped_minerals: List[str] = []
    not_tracked: List[str] = []
    # None, not 0.0, until a mineral's amount is actually measured. A mineral
    # the Fe/S mass balance cannot follow (Calcite, Dolomite, Aragonite — their
    # limiting element is Ca or Mg) used to keep the 0.0 it was seeded with,
    # which reads as "equilibrated, precipitated nothing" when what happened was
    # "precipitated an amount nobody counted".
    amounts: Dict[str, Optional[float]] = {mineral: None for mineral in allowed}

    for mineral in allowed:
        deadline.check(f"equilibration with {mineral}")
        # Snapshot dissolved element totals before this equilibration step (mol/kgw)
        try:
            fe_before = float(sol_initial.total_element("Fe"))
        except Exception:
            fe_before = 0.0
        try:
            s_before = float(sol_initial.total_element("S"))
        except Exception:
            s_before = 0.0

        try:
            sol_initial.equalize([mineral])
            available_minerals.append(mineral)
        except Exception:
            skipped_minerals.append(mineral)
            continue

        # Post-equilibration totals
        try:
            fe_after = float(sol_initial.total_element("Fe"))
        except Exception:
            fe_after = fe_before
        try:
            s_after = float(sol_initial.total_element("S"))
        except Exception:
            s_after = s_before

        delta_fe = max(0.0, fe_before - fe_after)   # mmol/kgw removed from solution
        delta_s  = max(0.0, s_before  - s_after)

        # The mass balance only follows Fe and S, so a mineral limited by any
        # other element cannot be quantified here — say so instead of counting
        # the zero that Fe and S happened to move.
        fe_stoich = _MINERAL_FE_STOICH.get(mineral)
        if fe_stoich is None:
            not_tracked.append(mineral)
            continue

        # Choose primary element based on mineral stoichiometry
        if fe_stoich and delta_fe > _MMOL_EPS:
            mmol_precip = delta_fe / fe_stoich
        elif delta_s > _MMOL_EPS:
            mmol_precip = delta_s  # fallback for S-only minerals
        else:
            mmol_precip = 0.0

        # total_element(), not total(): total() sums only the species it can
        # match by name and silently misses complexes, so the dissolved total it
        # reports is low whenever the element is complexed. In a sulfate water
        # (CaSO4, NaSO4-) total("S") came back 14% under total_element("S"), and
        # for phosphate -- CaHPO4, HPO4-2, H2PO4- -- it was out by a factor of
        # 4.5. Both feed moles precipitated, and from there the forward model.
        #
        # phreeqpython's totals are reported in **mmol**/kgw, not mol/kgw, so
        # the deltas above are millimolar. Without the 1e-3 the reported amount
        # was 1000x the truth — 5 mg/L Fe (8.95e-05 mol/L) came back as
        # 2.8e-02 mol/L of Mackinawite, more iron than the solution holds — and
        # couple_phreeqc_to_sip turned that into a predicted SIP shift where the
        # true amount is far too small to shift anything.
        mol_precip = mmol_precip * 1e-3

        # Convert mol/kgw → mol/L (≈ 1 for dilute solutions; exact for density-corrected)
        mass_kg = float(getattr(sol_initial, "mass", 1.0))
        amounts[mineral] = round(mol_precip * mass_kg, 12)

    # equalize() modified sol_initial in place; capture post-equilibration state.
    sol_final = sol_initial
    final_state = _aqueous_state(sol_final)

    # Both lists travel in the result (see the schema). They used to reach only
    # warnings.warn, which nothing reads in a container, so a caller could not
    # tell "absent from the database" or "not quantified" from "precipitated
    # nothing".
    if skipped_minerals:
        logger.warning(
            "minerals absent from %s, no equilibration attempted: %s. Set "
            "PHREEQC_DATABASE to minteq.dat or llnl.dat for Ferrihydrite and "
            "Lepidocrocite.",
            Path(_DATABASE).name, skipped_minerals,
        )
    if not_tracked:
        logger.warning(
            "amount not quantifiable for %s: the mass balance follows Fe and S "
            "only, so these are reported as None, not zero.", not_tracked,
        )

    final_si, final_si_unavailable = _compute_si_list(sol_final, _TARGET_MINERALS, deadline)

    # Each mineral is equilibrated in its own equalize() call, in sequence, so a
    # phase brought to SI = 0 early can be pushed back into supersaturation by a
    # later one — Calcite raising pH re-supersaturates Mackinawite, and the run
    # then ends with SI = +4.9 for a mineral whose recorded amount was taken at
    # its own equilibrium. That amount is neither the equilibrium nor a kinetic
    # quantity, and nothing in the result used to say so.
    not_at_equilibrium = [
        si for si in final_si
        if si.mineral in allowed and si.SI > _SI_EQUILIBRIUM_TOL
    ]
    if not_at_equilibrium:
        logger.warning(
            "allowed minerals left supersaturated by the sequential equalize: %s. "
            "Their recorded amounts are not equilibrium amounts.",
            {si.mineral: si.SI for si in not_at_equilibrium},
        )

    # A proxy only: sigma is taken as proportional to ionic strength, with no ion
    # mobilities involved. The field used to be called fluid_conductivity_change_pct
    # and described as a conductivity change, which is more than it computes.
    ionic_strength_change: Optional[float] = None
    if initial_state.ionic_strength_mol_L > 1e-9:
        ionic_strength_change = round(
            100.0 * (final_state.ionic_strength_mol_L - initial_state.ionic_strength_mol_L)
            / initial_state.ionic_strength_mol_L,
            2,
        )

    database_name = Path(_DATABASE).name
    result = PrecipitationEquilibrationResult(
        database_used=database_name,
        minerals_allowed=allowed,
        initial_aqueous_state=initial_state,
        final_aqueous_state=final_state,
        amounts_precipitated_mol_L=amounts,
        minerals_not_tracked=not_tracked,
        minerals_skipped=skipped_minerals,
        final_saturation_indices=final_si,
        final_saturation_indices_unavailable=final_si_unavailable,
        minerals_not_at_equilibrium=not_at_equilibrium,
        ionic_strength_change_pct=ionic_strength_change,
    )

    if output_label:
        path = _save_output(f"precipitation_{output_label}", result.model_dump())
        result = result.model_copy(update={"metadata_path": path})

    return result
