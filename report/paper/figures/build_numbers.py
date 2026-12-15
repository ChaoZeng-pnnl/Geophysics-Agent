#!/usr/bin/env python3
"""Build out/numbers.json: every value the manuscript quotes, with its provenance.

Each entry is read from char_data.json / model_data.json and the two column
evaluations (apatite_protocol, pnnl_smi), which the tools wrote.
The checks at the bottom fail loudly if a value has drifted from the committed
run records the plan cites.
"""
import json
import subprocess
from pathlib import Path

OUT = Path(__file__).resolve().parent / "out"
# SMI evaluation in use: re-run 2026-11-11 on the corrected sigma'' fits (day 15 left out as
# main_term_ambiguous; day 55 c floor; errors scaled for resampled points). pnnl_smi/out is the earlier run.
SMI_RUN = "out_20261111"


def main() -> int:
    char = json.loads((OUT / "char_data.json").read_text())
    model = json.loads((OUT / "model_data.json").read_text())
    ev = json.loads((OUT.parent.parent.parent / "apatite_protocol" / "out" / "evaluation.json").read_text())
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                            cwd=OUT).stdout.strip()

    sf = char["series_fit"]
    repro = char["reproducibility"]
    f4 = model["fig4"]
    axis = model["fig5_axis"]
    f6 = model["fig6"]
    rates = sorted(s["pore_volumes_per_day"] for s in axis["bootstrap"])
    ratio = [s["chargeability"] / s["peak_loss_ratio"] for s in sf["stages"]
             if s["chargeability"] and s["peak_loss_ratio"]]
    tau = model["fig3_tau"]
    at_03 = min(tau, key=lambda r: abs(r["spread"] - 0.3))

    def entry(value, tool, note=""):
        return {"value": value, "tool": tool, "note": note}

    n = {
        "apatite.tau_resolved": entry(f"{sf['n_with_identifiable_tau']} of {sf['n_stages']}",
                                      "characterization__fit_sigma_imag_series"),
        "apatite.seigel_over_peak_ratio_range": entry([round(min(ratio), 1), round(max(ratio), 1)],
                                                      "characterization__fit_sigma_imag_series"),
        "controls.inflation_range": entry(
            [round(min(repro[c][p]["inflation_factor"] for c in repro for p in ("tau_s", "chargeability", "c")), 1),
             round(max(repro[c][p]["inflation_factor"] for c in repro for p in ("tau_s", "chargeability", "c")), 1)],
            "characterization__series_reproducibility"),
        "model.tau_mean_over_peak_at_spread_0.3": entry(round(at_03["tau_mean_s"] / at_03["tau_peak_s"], 3),
                                                        "modeling_estimate_sip_parameters"),
        "time_axis.formation_factor": entry(axis["best"]["formation_factor"], "modeling_reconcile_time_axis"),
        "time_axis.relative_scatter_pct": entry(axis["best"]["relative_scatter_pct"], "modeling_reconcile_time_axis"),
        "time_axis.pv_per_day_p5_p95": entry([round(rates[int(0.05 * len(rates))], 4),
                                              round(rates[int(0.95 * len(rates)) - 1], 4)],
                                             "modeling_reconcile_time_axis (bootstrap, seed 0)"),
    }
    for column in ("col32_1mMNaCl", "col11_10mMNaCl"):
        res = f4[column]["residual_sigma"]
        cal = f4[column]["calibration"]
        n[f"{column}.calibrated_radius_m"] = entry(cal["pore_radius_m"], "modeling_column_calibration")
        n[f"{column}.reduced_chi2"] = entry(cal["reduced_chi_square"], "modeling_column_calibration")
        n[f"{column}.measured_c"] = entry(round(f4[column]["measured_c"], 3), "characterization__series_reproducibility")
        n[f"{column}.predicted_c_calibrated"] = entry(round(res["full calibration"]["predicted_c"], 3),
                                                      "modeling_estimate_sip_parameters")
        for cond in res:
            for param in ("tau_s", "chargeability"):
                n[f"{column}.residual_sigma.{cond}.{param}"] = entry(
                    res[cond][param], "modeling_compare_sip_prediction_to_observation")
    # Two bootstraps exist and differ: figure 5's resamples the mapping only; the
    # sensitivity tool also perturbs the effluent (5%). Cite each with its source.
    sens = f6["1"]["sensitivity"]
    n["time_axis.pv_per_day_p5_p50_p95_with_effluent_error"] = entry(
        sens["pore_volumes_per_day_p5_p50_p95"], "modeling_timeline_sensitivity (40 samples, 5% effluent error, seed 0)")
    n["time_axis.formation_factor_p5_p50_p95_with_effluent_error"] = entry(
        sens["formation_factor_p5_p50_p95"], "modeling_timeline_sensitivity")
    for key, r in f6.items():
        last = r["fluid_only"]["points"][-1]
        n[f"pair{key}.budget_verdict"] = entry(r["budget"]["verdict"], "modeling_confounder_budget")
        n[f"pair{key}.chargeability_fold"] = entry(r["budget"]["chargeability_fold_change"],
                                                   "modeling_confounder_budget")
        n[f"pair{key}.fluid_only_verdict"] = entry(r["fluid_only"]["verdict"],
                                                   "modeling_fluid_only_chargeability")
        n[f"pair{key}.fluid_only_residual_sigma_const_sqrtI"] = entry(
            [last["residual_sigma_constant"], last["residual_sigma_scaled"]], "modeling_fluid_only_chargeability")
        n[f"pair{key}.robust"] = entry(r["sensitivity"]["robust"], "modeling_timeline_sensitivity")
    for pair, d in model["fig7"]["ranking"].items():
        best = d["candidates"][0]
        n[f"pair{pair}.best_next_measurement"] = entry(
            {"name": best["name"], "relative_std_after": best["relative_std_after"]},
            "modeling_rank_next_measurements")

    # --- The apatite column on its documented protocol (figures 5-6) ---------
    pool = ev["pooled_exponent"]
    n["protocol.pooled_salinity_exponent"] = entry([round(pool["b"], 3), round(pool["b_std"], 3)],
                                                   "modeling_fit_surface_salinity_exponent per pair, pooled by "
                                                   "modeling_pool_surface_salinity_exponent (pairs 2, 3; pair 1 left out)")
    n["protocol.static_end_window_us_cm"] = entry([round(v, 0) for v in ev["protocol"]["static_end_window"][:2]],
                                                  "effluent, first flush pore volume (PNNL-30440 Fig 3.8)")
    n["protocol.post_flush_window_us_cm"] = entry([round(v, 0) for v in ev["protocol"]["post_flush_window"][:2]],
                                                  "effluent, end of record")
    for key, r in ev["pairs"].items():
        dv = r["bulk"]["derivation"]
        n[f"pair{key}.apparent_F"] = entry([round(dv["apparent_formation_factor"], 2),
                                            round(dv["apparent_formation_factor_std"], 2)],
                                           "modeling_fluid_from_bulk_conductivity")
        n[f"pair{key}.bulk_over_effluent_ratios"] = entry([round(c["ratio"], 2) for c in dv["checks"]],
                                                          "modeling_fluid_from_bulk_conductivity")
        f = r["protocol"]["exponent"]["pre+day7"]["fit"]
        n[f"pair{key}.salinity_exponent_own"] = entry([round(f["exponent"], 3), f["exponent_std"]],
                                                      "modeling_fit_surface_salinity_exponent")
        rob = r["protocol"]["robustness_27"]
        n[f"pair{key}.protocol_robustness_27"] = entry(
            {"budget": rob["budget"], "fluid_only_pooled_b": rob["fluid_only_pooled_b"]},
            "evaluate.py, AGW +/-100 x each effluent window +/-1 sigma")
        for v in ("protocol", "bulk"):
            pts = r[v]["fluid_only_pooled_b"]["points"]
            n[f"pair{key}.{v}.residual_sigma_pooled_b"] = entry(
                {q["label"]: q["residual_sigma_fitted"] for q in pts if q["residual_sigma_fitted"] is not None},
                "modeling_fluid_only_chargeability (pooled b)")

    # --- SMI layered column: the positive control (figure 7) -----------------
    smi = json.loads((OUT.parent.parent.parent / "pnnl_smi" / SMI_RUN / "evaluation.json").read_text())
    si = smi["inputs"]
    n["smi.agw_window_us_cm"] = entry([round(v, 1) for v in si["agw_window_us_cm"][:2]] + [si["agw_window_us_cm"][2]],
                                      "effluent days 40-58.5 (PNNL-30440 Fig 3.52), median, sd, n")
    n["smi.first_sample_us_cm"] = entry(round(si["first_sample_us_cm"], 0), "effluent, day 37")
    bd = smi["bulk_derivation"]
    n["smi.apparent_F"] = entry([round(bd["apparent_formation_factor"], 2), round(bd["apparent_formation_factor_std"], 2)],
                                "modeling_fluid_from_bulk_conductivity (F anchored day 46)")
    n["smi.bulk_derived_fluid_us_cm"] = entry({x["label"]: round(x["fluid_conductivity_us_cm"], 0) for x in bd["stages"]},
                                              "modeling_fluid_from_bulk_conductivity")
    n["smi.seigel_m"] = entry({k: [round(v["chargeability"], 4), round(v["chargeability_std"], 4)]
                               for k, v in si["stages"].items()}, "characterization__fit_sigma_imag_series")
    n["smi.tau_resolved"] = entry(sorted(k for k, v in si["stages"].items() if v["tau_is_identifiable"]),
                                  "characterization__fit_sigma_imag_series")
    for v in ("agw", "bulk"):
        ver = smi["versions"][v]
        n[f"smi.{v}.budget"] = entry([ver["budget"]["verdict"], ver["budget"]["surface_term_fold_change"],
                                      ver["budget"]["excluded_from_fold_change"]], "modeling_confounder_budget")
        n[f"smi.{v}.residual_sigma_pooled_b"] = entry(
            {q["label"]: q["residual_sigma_fitted"] for q in ver["fluid_only_pooled_b"]["points"]
             if q["residual_sigma_fitted"] is not None}, "modeling_fluid_only_chargeability (pooled b)")
        rob = ver["robustness"]
        n[f"smi.{v}.robustness"] = entry({"runs": rob["n_runs"], "fluid_only": rob["fluid_only_verdicts"],
                                          "budget": rob["budget_verdicts"]}, "modeling_stage_fluid_robustness")
        tol = smi["error_inflation"]["by_version"][v]["tolerance"]
        n[f"smi.{v}.verdict_flip_factor"] = entry(tol["verdict_flip_factor"], "modeling_chargeability_error_tolerance")
        n[f"smi.{v}.repeatability_threshold"] = entry(tol["verdict_repeatability_threshold_fraction"],
                                                      "modeling_chargeability_error_tolerance")
        n[f"smi.{v}.stage_flip_factors"] = entry({x["label"]: x["flip_factor"] for x in tol["stages"] if x["flip_factor"]},
                                                 "modeling_chargeability_error_tolerance")
    tol = smi["error_inflation"]["by_version"]["agw"]["tolerance"]
    n["smi.empirical_factor"] = entry([tol["empirical_factor"], tol["near_repeat_sigma"]],
                                      "modeling_chargeability_error_tolerance (near-repeat days 26/27, 46/55)")
    n["controls.m_between_run_fraction"] = entry(
        {c: round(repro[c]["chargeability"]["between_run_std"] / repro[c]["chargeability"]["median"], 3) for c in repro},
        "characterization__series_reproducibility")

    (OUT / "numbers.json").write_text(json.dumps({"commit": commit, "numbers": n}, indent=1))
    print(f"wrote {len(n)} values (commit {commit})")

    # The values the plan cites, from the committed run records.
    checks = [
        ("F = 8.4305", abs(axis["best"]["formation_factor"] - 8.4305) < 1e-3),
        # Old mapping, two-term sigma'' fits (m no longer inflated by a second relaxation):
        # every pair's budget reads mostly fluid with all stages determined.
        ("old-mapping budgets: all three mostly fluid, m folds 7.91 / 3.61 / 8.14",
         [f6[k]["budget"]["verdict"] for k in ("1", "2", "3")] == ["mostly_fluid"] * 3
         and [round(f6[k]["budget"]["chargeability_fold_change"], 2) for k in ("1", "2", "3")] == [7.91, 3.61, 8.14]),
        ("col32 tau -0.46 sigma", abs(f4["col32_1mMNaCl"]["residual_sigma"]["full calibration"]["tau_s"] + 0.46) < 0.01),
        ("col32 m -0.34 sigma", abs(f4["col32_1mMNaCl"]["residual_sigma"]["full calibration"]["chargeability"] + 0.34) < 0.01),
        ("calibrations 2.774 / 13.74 um",
         abs(f4["col32_1mMNaCl"]["calibration"]["pore_radius_m"] - 2.774e-6) < 1e-9
         and abs(f4["col11_10mMNaCl"]["calibration"]["pore_radius_m"] - 1.374e-5) < 1e-8),
        ("tau resolved 12 of 15 (two-term fits)", sf["n_with_identifiable_tau"] == 12 and sf["n_stages"] == 15),
        ("no apatite verdict robust under the old mapping", not any(r["sensitivity"]["robust"] for r in f6.values())),
        ("pooled exponent 0.140 +/- 0.129 from pair 3 (pairs 1-2 too uncertain)",
         abs(pool["b"] - 0.140) < 0.001 and abs(pool["b_std"] - 0.129) < 0.001 and pool["tool"]["used_labels"] == ["3"]),
        ("protocol budget: pairs 1 and 3 mostly fluid 27/27, pair 2 splits 18/9",
         ev["pairs"]["1"]["protocol"]["robustness_27"]["budget"] == {"mostly_fluid": 27}
         and ev["pairs"]["3"]["protocol"]["robustness_27"]["budget"] == {"mostly_fluid": 27}
         and ev["pairs"]["2"]["protocol"]["robustness_27"]["budget"] == {"mostly_fluid": 18, "surface_change_survives": 9}),
        ("pooled b: fluid explains pairs 1 and 3 in 27/27, pair 2 in 18/27",
         ev["pairs"]["1"]["protocol"]["robustness_27"]["fluid_only_pooled_b"] == {"fluid_explains": 27}
         and ev["pairs"]["2"]["protocol"]["robustness_27"]["fluid_only_pooled_b"]
         == {"fluid_explains": 18, "surface_change_indicated": 9}),
        ("pair 3 fluid explains in 27/27 with pooled b",
         ev["pairs"]["3"]["protocol"]["robustness_27"]["fluid_only_pooled_b"] == {"fluid_explains": 27}),
        ("all six bulk-over-effluent checks above 1",
         all(c["ratio"] > 1 for r in ev["pairs"].values() for c in r["bulk"]["derivation"]["checks"])),
        ("through day 40, every pair within 2 sigma (pooled b, protocol fluid)",
         all(abs(q["residual_sigma_fitted"]) <= 2 for r in ev["pairs"].values()
             for q in r["protocol"]["fluid_only_pooled_b"]["points"]
             if q["residual_sigma_fitted"] is not None and q["label"] != "day70")),
    ]
    sv = smi["versions"]
    tols = {v: smi["error_inflation"]["by_version"][v]["tolerance"] for v in ("agw", "bulk")}
    checks += [
        ("SMI: day 15 left out as main_term_ambiguous", smi["inputs"]["excluded_main_term_ambiguous"] == ["day15"]),
        ("SMI: fluid-only surface change in 18/18 runs, both fluid versions",
         all(sv[v]["robustness"]["n_runs"] == 18 and sv[v]["robustness"]["fluid_only_verdicts"]
             == {"surface_change_indicated": 1.0} for v in sv)),
        ("SMI: budget surface change in both versions (x1.84 / x1.59); day 3 left out in bulk",
         all(sv[v]["budget"]["verdict"] == "surface_change_survives" for v in sv)
         and round(sv["agw"]["budget"]["surface_term_fold_change"], 2) == 1.84
         and round(sv["bulk"]["budget"]["surface_term_fold_change"], 2) == 1.59
         and sv["agw"]["budget"]["excluded_from_fold_change"] == []
         and sv["bulk"]["budget"]["excluded_from_fold_change"] == ["day3"]),
        ("SMI: verdict flips at 3.0x (AGW) and 2.34x (bulk); m repeatability 18% / 14%",
         tols["agw"]["verdict_flip_factor"] == 3.0 and tols["bulk"]["verdict_flip_factor"] == 2.34
         and round(tols["agw"]["verdict_repeatability_threshold_fraction"], 2) == 0.18
         and round(tols["bulk"]["verdict_repeatability_threshold_fraction"], 2) == 0.14),
        ("SMI: near-repeat stages imply 1.0x, where the change still holds",
         all(abs(tols[v]["empirical_factor"] - 1.0) < 0.001
             and tols[v]["verdict_at_empirical_factor"] == "surface_change_indicated" for v in tols)),
    ]
    for name, ok in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(ok for _, ok in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
