#!/usr/bin/env python3
"""Score the interpretation chain against the synthetic column's known truth.

For every spectral variant (matched, then a growing unmodelled high-frequency
term) and every scenario, replicate 0 is "the measurement" and goes through the
tools the agent calls, in the agent's order:

  fluid_state_from_conductivity   measured fluid (5% error) -> sigma_w, I
  confounder_budget               m * sigma_w
  fit_surface_salinity_exponent   across day 0 -> day 5 (the salinity step), A and C
  pool_surface_salinity_exponent  A and C share the sediment
  fluid_only_chargeability        reference day 0, pooled b
  stage_fluid_robustness          fluid +/-1 sigma x b in {0, pooled, 0.5}
  chargeability_error_tolerance   pooled b

Replicates 1-2 give the between-run scatter, to set an empirical error multiple.
Scores: each tested stage claims a change if it sits > 2 sigma from the fluid
alone, either way (as the verdict counts it); truth is S != 1, always an increase. The verdict is right if it matches the scenario.

Run from Modeling-tool/ with its venv after fit_spectra.py. Writes
out/evaluation.json and out/summary.md.
"""
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())
from tools.fluid_correction import (  # noqa: E402
    fit_surface_salinity_exponent, fluid_only_chargeability, pool_surface_salinity_exponent)
from tools.inverse import confounder_budget, fluid_state_from_conductivity  # noqa: E402
from tools.verdict_robustness import chargeability_error_tolerance, stage_fluid_robustness  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
EXPECTED = {"A_fluid_only": "fluid_explains", "B_surface_only": "surface_change_indicated",
            "C_both": "surface_change_indicated", "D_null_noisy": "fluid_explains"}
CALIBRATE = ["day0", "day5"]


def main() -> int:
    truth = json.loads((OUT / "truth.json").read_text())
    fits = json.loads((OUT / "fits.json").read_text())
    design = truth["design"]
    R = design["pore_radius_m"]
    variants = list(design["hf_levels_of_reference_main"])
    result = {"design": design, "variants": {}}

    for variant in variants:
        vres = {"scenarios": {}}
        prepared = {}
        for sc, sv in truth["scenarios"].items():
            stages = sv["stages"]
            labels = [s["stage"] for s in stages]
            by = {(f["stage"], f["replicate"]): f for f in fits if f["scenario"] == sc and f["variant"] == variant}
            m = [by[(lb, 0)]["m"] for lb in labels]
            m_std = [by[(lb, 0)]["m_std"] for lb in labels]
            fluid = [s["fluid_measured_us_cm"] for s in stages]
            fstd = [s["fluid_std_us_cm"] for s in stages]
            st = [fluid_state_from_conductivity(v) for v in fluid]
            sw, ionic = [x.fluid_conductivity_s_m for x in st], [x.ionic_strength_mol_l for x in st]
            # Between-run scatter over the three replicates, against the single-fit error.
            ratios = [statistics.stdev([by[(lb, r)]["m"] for r in range(3)])
                      / statistics.mean([by[(lb, r)]["m_std"] for r in range(3)]) for lb in labels]
            prepared[sc] = dict(labels=labels, m=m, m_std=m_std, fluid=fluid, fstd=fstd, sw=sw, ionic=ionic,
                                fstd_sm=[e * 1e-4 for e in fstd],
                                stages=stages, rep_ratio=statistics.mean(ratios))

        # b across the salinity step in A and C, pooled (they share the sediment).
        bfits = {}
        for sc in ("A_fluid_only", "C_both"):
            p = prepared[sc]
            bfits[sc] = fit_surface_salinity_exponent(
                labels=p["labels"], fluid_conductivity_sm=p["sw"], ionic_strength_mol_l=p["ionic"],
                observed_chargeability=p["m"], observed_chargeability_std=p["m_std"],
                calibration_labels=CALIBRATE, mean_pore_radius_m=R)
        pooled = pool_surface_salinity_exponent(
            labels=list(bfits), exponents=[b.exponent for b in bfits.values()],
            exponent_std=[b.exponent_std for b in bfits.values()])
        b, b_std = pooled.exponent, pooled.exponent_std
        b_flagged = not all(v.physically_plausible for v in bfits.values())
        two = [f for f in fits if f["variant"] == variant]
        vres["two_term_fraction"] = sum(f.get("n_terms", 1) == 2 for f in two) / len(two)
        vres["b"] = {"pooled": [b, b_std], "used": pooled.used_labels, "excluded": pooled.excluded_labels,
                     "flagged_implausible": b_flagged,
                     "per_scenario": {k: [v.exponent, v.exponent_std] for k, v in bfits.items()}}
        print(f"\n[{variant}] b = {b:.3f} +/- {b_std:.3f} (true {design['b_true']}); used {pooled.used_labels}")

        for sc, p in prepared.items():
            calib = CALIBRATE if sc in bfits else None
            common = dict(labels=p["labels"], observed_chargeability=p["m"], observed_chargeability_std=p["m_std"])
            budget = confounder_budget(**common, fluid_conductivity_sm=p["sw"])
            fo = fluid_only_chargeability(**common, fluid_conductivity_sm=p["sw"], ionic_strength_mol_l=p["ionic"],
                                          mean_pore_radius_m=R, reference_index=0,
                                          surface_salinity_exponent=b, surface_salinity_exponent_std=b_std,
                                          fluid_conductivity_std_sm=p["fstd_sm"],
                                          **({"exponent_calibration_labels": calib} if calib else {}))
            rob = stage_fluid_robustness(**common, fluid_conductivity_us_cm=p["fluid"],
                                         fluid_conductivity_std_us_cm=p["fstd"], mean_pore_radius_m=R,
                                         surface_salinity_exponents=[0.0, b, 0.5],
                                         surface_salinity_exponent_std=[0.0, b_std, 0.0])
            tol = chargeability_error_tolerance(**common, fluid_conductivity_sm=p["sw"],
                                                ionic_strength_mol_l=p["ionic"], mean_pore_radius_m=R,
                                                reference_index=0, surface_salinity_exponent=b,
                                                surface_salinity_exponent_std=b_std,
                                                fluid_conductivity_std_sm=p["fstd_sm"])
            # Score the tested stages (not the reference, not the calibration stages).
            score = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
            stage_rows = []
            for pt, s in zip(fo.points, p["stages"]):
                r = pt.residual_sigma_fitted
                tested = r is not None and not pt.used_for_exponent_fit and s["stage"] != "day0"
                # A claimed change is |r| > 2 either way (what the verdict counts). The planted
                # changes are increases, so a change claimed downward on a changed stage is a miss.
                detected = tested and abs(r) > 2
                if tested:
                    if s["surface_changed"]:
                        key = "tp" if (detected and r > 2) else "fn"
                    else:
                        key = "fp" if detected else "tn"
                    score[key] += 1
                stage_rows.append({"stage": s["stage"], "m_true": s["m_true"], "m_fit": p["m"][p["labels"].index(s["stage"])],
                                   "residual_sigma": r, "tested": tested, "detected": detected,
                                   "surface_changed": s["surface_changed"]})
            right = fo.verdict == EXPECTED[sc]
            vres["scenarios"][sc] = {
                "expected": EXPECTED[sc], "verdict": fo.verdict, "verdict_right": right,
                "budget": [budget.verdict, budget.surface_term_fold_change, budget.excluded_from_fold_change],
                "score": score, "stages": stage_rows,
                "robustness": {"fluid_only": rob.fluid_only_verdicts, "robust": rob.fluid_only_robust},
                "tolerance": {"flip": tol.verdict_flip_factor,
                              "repeatability": tol.verdict_repeatability_threshold_fraction},
                "replicate_scatter_over_fit_error": p["rep_ratio"],
            }
            print(f"  {sc:15s} {fo.verdict:25s} {'RIGHT' if right else 'WRONG'}  stages tp/fp/fn/tn "
                  f"{score['tp']}/{score['fp']}/{score['fn']}/{score['tn']}  robust {rob.fluid_only_verdicts}  "
                  f"flip {tol.verdict_flip_factor}  rep-scatter/fit-err {p['rep_ratio']:.1f}  "
                  f"budget {budget.verdict}")
        result["variants"][variant] = vres

    (OUT / "evaluation.json").write_text(json.dumps(result, indent=1, default=str))
    lines = ["# Synthetic column: interpretation scored against known truth", "",
             f"True b = {design['b_true']}. Unmodelled high-frequency term as a multiple of the main "
             "relaxation at the reference stage.", "",
             "| HF term | two-term fits | pooled b | b flagged | scenario | expected | verdict | stages tp/fp/fn/tn | robust |",
             "|---|---|---|---|---|---|---|---|---|"]
    for variant, v in result["variants"].items():
        for sc, r in v["scenarios"].items():
            s = r["score"]
            lines.append(f"| {design['hf_levels_of_reference_main'][variant]:g} | {v['two_term_fraction']:.0%} | "
                         f"{v['b']['pooled'][0]:.2f} | {'yes' if v['b']['flagged_implausible'] else 'no'} | {sc} | "
                         f"{r['expected']} | {r['verdict']} {'✓' if r['verdict_right'] else '✗'} | "
                         f"{s['tp']}/{s['fp']}/{s['fn']}/{s['tn']} | {r['robustness']['robust']} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
