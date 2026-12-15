#!/usr/bin/env python3
"""Positive control: the Hanford layer after the 100% SMI layer (PNNL-30440 Fig 3.48).

The apatite column tested whether the tools can *decline* to claim a surface
change. This layer tests the other side: the report attributes its rising
sigma'' to iron released from the SMI upstream, under constant AGW flow, so the
tools should find a surface change the pore fluid cannot explain.

Two fluid versions, both through the tools only:

  agw    every stage from day 15 at the measured AGW window (effluent, days
         41-58). The figure caption's "constant flow" read as constant fluid.
         Day 3 is left out: its sigma' (197 against 61) shows a different fluid.
  bulk   fluid from bulk sigma' with F anchored on day 46 at that same window,
         checked against it at day 55. No constant-fluid assumption.

Both are tested with the budget (m * sigma_w) and the fluid-only prediction at
b = 0, 0.5 and the Hanford b pooled from the apatite column's pair fits
(modeling_pool_surface_salinity_exponent), then for robustness over each
stage's fluid error, b and the reference stage (modeling_stage_fluid_robustness),
and for how much larger the m errors may be before the verdict turns
(modeling_chargeability_error_tolerance).

The first effluent sample (day 37, 1148 uS/cm) is not used as a stage fluid; it
is compared with the bulk-derived fluid either side of it.

Run from Modeling-tool/ with its venv after series_fit.py. Writes
out/evaluation.json and out/summary.md.
"""
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

from tools.bulk_fluid import fluid_from_bulk_conductivity  # noqa: E402
from tools.fluid_correction import fluid_only_chargeability, pool_surface_salinity_exponent  # noqa: E402
from tools.inverse import confounder_budget, fluid_state_from_conductivity  # noqa: E402
from tools.verdict_robustness import chargeability_error_tolerance, stage_fluid_robustness  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("SMI_OUT", HERE / "out"))   # SMI_OUT: write a re-run beside the committed one

AGW_WINDOW_DAYS = (40.0, 58.5)       # continuous AGW, before the injection at day 59 (Fig 3.52 caption)
FIRST_SAMPLE_DAY = 37.0              # earliest effluent point; read separately
APATITE_EVAL = HERE.parent / "apatite_protocol" / "out" / "evaluation.json"   # Hanford sediment exponent fits
LAB_F, LAB_F_STD = 3.75, 0.14        # Hanford, Table B.3 -- an 8-cm cell; this column is 0.5-in. ID
MIN_REL_M_ERROR = 0.3
MEAN_PORE_RADIUS_M = 20e-6           # weak dependence: the reference stage fixes Sigma_s/r
ANCHOR_STAGE, CHECK_STAGE = "day46", "day55"


def day(label: str) -> float:
    return float(label[3:])


def effluent():
    rows = list(_read_csv(OUT / "fig3_52_effluent.csv"))
    cond = [(float(r["days"]), float(r["value"])) for r in rows if r["series"] == "solution_conductivity_uScm"]
    win = [v for d, v in cond if AGW_WINDOW_DAYS[0] <= d <= AGW_WINDOW_DAYS[1]]
    if len(win) < 3:
        raise ValueError(f"AGW window holds {len(win)} effluent samples")
    first = [v for d, v in cond if abs(d - FIRST_SAMPLE_DAY) < 1.0]
    if len(first) != 1:
        raise ValueError(f"expected one effluent sample near day {FIRST_SAMPLE_DAY}, found {len(first)}")
    return statistics.median(win), statistics.stdev(win), len(win), first[0]


def _read_csv(path):
    import csv
    with open(path, newline="") as fh:
        yield from csv.DictReader(fh)


def reference(stages):
    return next(i for i, s in enumerate(stages)
                if s["chargeability_std"] and s["chargeability_std"] / s["chargeability"] < MIN_REL_M_ERROR)


def run(stages, fluid_us_cm, ref, b=None, b_std=0.0, fluid_std_us_cm=None):
    """Budget and fluid-only prediction for one set of per-stage fluids, with their errors."""
    states = [fluid_state_from_conductivity(v) for v in fluid_us_cm]
    common = dict(labels=[s["stage"] for s in stages],
                  fluid_conductivity_sm=[x.fluid_conductivity_s_m for x in states],
                  observed_chargeability=[s["chargeability"] for s in stages],
                  observed_chargeability_std=[s["chargeability_std"] for s in stages])
    budget = confounder_budget(**common)
    fluid = fluid_only_chargeability(**common, ionic_strength_mol_l=[x.ionic_strength_mol_l for x in states],
                                     mean_pore_radius_m=MEAN_PORE_RADIUS_M, reference_index=ref,
                                     fluid_conductivity_std_sm=None if fluid_std_us_cm is None
                                     else [e * 1e-4 for e in fluid_std_us_cm],
                                     **({} if b is None else dict(surface_salinity_exponent=b,
                                                                  surface_salinity_exponent_std=b_std)))
    return budget, fluid


def describe(fluid, key):
    return "; ".join(f"{p.label} {getattr(p, key):+.1f}s" for p in fluid.points if getattr(p, key) is not None)


def main() -> int:
    # b for Hanford sediment: the apatite column's per-pair fits, pooled by the tool.
    fits = {k: r["protocol"]["exponent"]["pre+day7"]["fit"]
            for k, r in json.loads(APATITE_EVAL.read_text())["pairs"].items()}
    pooled = pool_surface_salinity_exponent(labels=list(fits), exponents=[f["exponent"] for f in fits.values()],
                                            exponent_std=[f["exponent_std"] for f in fits.values()])
    B_POOLED, B_POOLED_STD = pooled.exponent, pooled.exponent_std
    print(f"pooled Hanford b = {B_POOLED:.3f} +/- {B_POOLED_STD:.3f} (pairs {pooled.used_labels}, "
          f"left out {pooled.excluded_labels})")
    fit = json.loads((OUT / "fig3_48_series_fit.json").read_text())
    stages = sorted(fit["stages"], key=lambda s: day(s["stage"]))
    # A stage whose two relaxation terms both peak in band has no unique main term; the fit
    # tool says its chargeability must not go on a trend. Left out, and recorded.
    ambiguous = [s["stage"] for s in stages if s.get("main_term_ambiguous")]
    stages = [s for s in stages if s["stage"] not in ambiguous]
    if ambiguous:
        print(f"left out (main_term_ambiguous): {ambiguous}")
    w, w_std, w_n, first = effluent()
    print(f"AGW window (days {AGW_WINDOW_DAYS[0]:g}-{AGW_WINDOW_DAYS[1]:g}): {w:.0f} +/- {w_std:.0f} uS/cm (n={w_n}); "
          f"first sample day {FIRST_SAMPLE_DAY:g}: {first:.0f}")

    result = {"inputs": {"agw_window_us_cm": [w, w_std, w_n], "first_sample_us_cm": first,
                         "b_pooled": [B_POOLED, B_POOLED_STD], "lab_F": [LAB_F, LAB_F_STD],
                         "excluded_main_term_ambiguous": ambiguous,
                         "stages": {s["stage"]: {k: s[k] for k in ("chargeability", "chargeability_std", "tau_s",
                                                                  "tau_is_identifiable", "c", "sigma_real_level")}
                                    for s in stages}},
              "versions": {}}

    # --- (1) agw: constant fluid from day 15 ---------------------------------
    agw_stages = [s for s in stages if s["stage"] != "day3"]
    # --- (2) bulk: fluid from sigma', F anchored on day 46 ---------------------
    labels = [s["stage"] for s in stages]
    bulk = fluid_from_bulk_conductivity(
        labels=labels, sigma_bulk_us_cm=[s["sigma_real_level"] for s in stages],
        reference_index=labels.index(ANCHOR_STAGE), reference_fluid_us_cm=w, reference_fluid_std_us_cm=w_std,
        lab_formation_factor=LAB_F, lab_formation_factor_std=LAB_F_STD,
        check_labels=[CHECK_STAGE], check_fluid_us_cm=[w], check_fluid_std_us_cm=[w_std])
    derived = {st.label: st.fluid_conductivity_us_cm for st in bulk.stages}
    print(f"bulk: F_app {bulk.apparent_formation_factor:.2f} +/- {bulk.apparent_formation_factor_std:.2f} "
          f"(lab {LAB_F}: {bulk.lab_formation_factor_conflict_sigma:+.1f} sigma); "
          + "; ".join(f"{c.label} {c.ratio:.2f}x ({c.residual_sigma:+.1f}s)" for c in bulk.checks))
    print("  derived fluid: " + ", ".join(f"{k} {v:.0f}" for k, v in derived.items()))
    print(f"  first sample {first:.0f} uS/cm at day {FIRST_SAMPLE_DAY:g} against derived "
          f"{derived['day33']:.0f} (day 33) and {derived['day46']:.0f} (day 46): "
          f"{first / derived['day33']:.1f}x and {first / derived['day46']:.1f}x")

    versions = {"agw": (agw_stages, [w] * len(agw_stages), "measured AGW window, all stages"),
                "bulk": (stages, [derived[s["stage"]] for s in stages], f"bulk sigma', F from {ANCHOR_STAGE}")}
    # Each stage's fluid error: the AGW window's spread, or the bulk derivation's error.
    fluid_std = {"agw": [w_std] * len(agw_stages),
                 "bulk": [st.fluid_conductivity_std_us_cm for st in bulk.stages]}
    for name, (sts, fl, source) in versions.items():
        ref = reference(sts)
        budget, fluid = run(sts, fl, ref, fluid_std_us_cm=fluid_std[name])
        _, fluid_b = run(sts, fl, ref, B_POOLED, B_POOLED_STD, fluid_std_us_cm=fluid_std[name])
        result["versions"][name] = {"source": source, "fluid_us_cm": dict(zip([s["stage"] for s in sts], fl)),
                                    "reference_stage": sts[ref]["stage"], "budget": budget.model_dump(),
                                    "fluid_only": fluid.model_dump(), "fluid_only_pooled_b": fluid_b.model_dump()}
        print(f"\n[{name}] reference {sts[ref]['stage']}; budget {budget.verdict} "
              f"(surface term x{budget.surface_term_fold_change:.2f})")
        print(f"  fluid-only b=0/0.5 -> {fluid.verdict}: const [{describe(fluid, 'residual_sigma_constant')}]")
        print(f"                              sqrt  [{describe(fluid, 'residual_sigma_scaled')}]")
        print(f"  fluid-only pooled b -> {fluid_b.verdict}: [{describe(fluid_b, 'residual_sigma_fitted')}]")

    # --- robustness: each stage's fluid error x b x reference stage (tool) -----
    print()
    for name, (sts, fl, _) in versions.items():
        rob = stage_fluid_robustness(
            labels=[s["stage"] for s in sts], fluid_conductivity_us_cm=fl,
            fluid_conductivity_std_us_cm=fluid_std[name],
            observed_chargeability=[s["chargeability"] for s in sts],
            observed_chargeability_std=[s["chargeability_std"] for s in sts], mean_pore_radius_m=MEAN_PORE_RADIUS_M,
            surface_salinity_exponents=[0.0, B_POOLED, 0.5], surface_salinity_exponent_std=[0.0, B_POOLED_STD, 0.0],
            reference_labels=[lbl for lbl in ("day15", "day26", "day27") if lbl in [s["stage"] for s in sts]][:2])
        result["versions"][name]["robustness"] = rob.model_dump()
        print(f"[{name}] robustness ({rob.n_runs} runs): fluid-only {rob.fluid_only_verdicts}, "
              f"budget {rob.budget_verdicts}")

    # --- error inflation (tool) ------------------------------------------------
    # Every m error above is from a single fit; on the NaCl controls the
    # between-run scatter in m was 8.7x and 24x the single-fit error, and this
    # layer has no replicates. The tool finds the error multiple at which each
    # stage, and the verdict, falls back within 2 sigma of the fluid alone, and
    # reads an empirical multiple off near-repeat stages (an upper reading: both
    # pairs may hold real change). The k table is illustration for the README.
    near = [["day26", "day27"], ["day46", "day55"]]

    def inflated(sts, k):
        return [{**s, "chargeability_std": s["chargeability_std"] * k} for s in sts]

    scan = {}
    print()
    for name, (sts, fl, _) in versions.items():
        ref = reference(sts)
        states = [fluid_state_from_conductivity(v) for v in fl]
        tol = chargeability_error_tolerance(
            labels=[s["stage"] for s in sts], fluid_conductivity_sm=[x.fluid_conductivity_s_m for x in states],
            ionic_strength_mol_l=[x.ionic_strength_mol_l for x in states],
            observed_chargeability=[s["chargeability"] for s in sts],
            observed_chargeability_std=[s["chargeability_std"] for s in sts], mean_pore_radius_m=MEAN_PORE_RADIUS_M,
            reference_index=ref, surface_salinity_exponent=B_POOLED, surface_salinity_exponent_std=B_POOLED_STD,
            near_repeat_pairs=near, fluid_conductivity_std_sm=[e * 1e-4 for e in fluid_std[name]])
        scan[name] = {"tolerance": tol.model_dump(), "table": {}}
        print(f"[{name}] tolerance: verdict flips at k = {tol.verdict_flip_factor} (m repeatability "
              f"{tol.verdict_repeatability_threshold_fraction}); " + "; ".join(
                  f"{st.label} k={st.flip_factor} ({st.repeatability_threshold_fraction})"
                  for st in tol.stages if st.flip_factor) + f"; near-repeats {tol.near_repeat_sigma} -> "
              f"empirical k {tol.empirical_factor}: {tol.verdict_at_empirical_factor}")
        for k in (1.0, tol.empirical_factor, 2.0, 3.0, 5.0):
            budget, fluid = run(inflated(sts, k), fl, ref, B_POOLED, B_POOLED_STD, fluid_std[name])
            res = {p.label: round(p.residual_sigma_fitted, 2) for p in fluid.points
                   if p.residual_sigma_fitted is not None}
            scan[name]["table"][str(k)] = {"budget": budget.verdict, "fluid_only": fluid.verdict,
                                           "above_2_sigma": [lbl for lbl, r in res.items() if abs(r) > 2]}
            print(f"[{name}] k={k:<5g} budget {budget.verdict:24s} fluid-only {fluid.verdict:26s} "
                  f"> 2 sigma: {scan[name]['table'][str(k)]['above_2_sigma']}")
    result["error_inflation"] = {"near_repeat_pairs": near, "by_version": scan}

    result["bulk_derivation"] = bulk.model_dump()
    (OUT / "evaluation.json").write_text(json.dumps(result, indent=1, default=str))

    lines = ["# SMI layered column, Hanford layer after 100% SMI (Fig 3.48): positive control", "",
             f"AGW window {w:.0f} +/- {w_std:.0f} uS/cm (n={w_n}). Bulk F_app "
             f"{bulk.apparent_formation_factor:.2f} +/- {bulk.apparent_formation_factor_std:.2f}.", "",
             "| version | stages | reference | budget | surface x | fluid-only (b=0/0.5) | fluid-only (pooled b) |",
             "|---|---|---|---|---|---|---|"]
    for name, v in result["versions"].items():
        lines.append(f"| {name} | {len(v['fluid_us_cm'])} | {v['reference_stage']} | {v['budget']['verdict']} | "
                     f"{v['budget']['surface_term_fold_change']:.2f} | {v['fluid_only']['verdict']} | "
                     f"{v['fluid_only_pooled_b']['verdict']} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n" + "\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
