#!/usr/bin/env python3
"""Modeling-side data for figures 3-7, computed by the registered tools.

Run from Modeling-tool/ with its venv after char_data.py. Reads
out/char_data.json, writes out/model_data.json. No physics is reimplemented
here: every prediction, residual, verdict and ranking is a tool's output.
"""
import json
import math
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

import numpy as np  # noqa: E402

from tools.calibration import column_calibration  # noqa: E402
from tools.design import rank_next_measurements  # noqa: E402
from tools.fluid_correction import fluid_only_chargeability  # noqa: E402
from tools.inverse import (  # noqa: E402
    build_observation_timeline,
    confounder_budget,
    fit_forward_to_stages,
    reconcile_time_axis,
)
from tools.openpnm_tools import estimate_sip_parameters  # noqa: E402
from tools.sensitivity import timeline_sensitivity  # noqa: E402
from tools.sip_misfit import compare_sip_prediction_to_observation  # noqa: E402

OUT = Path(__file__).resolve().parent / "out"
DAYS = {"pre": 0.0, "day7": 7.0, "day12": 12.0, "day30": 30.0, "day40": 40.0, "day70": 70.0}
FLUID_ONLY_RADIUS_M = 20e-6   # the fluid-only prediction barely depends on it
N_BOOT = 40
SEED = 0


def pair_stages(series_fit):
    by = {}
    for s in series_fit["stages"]:
        by.setdefault(s["series_key"], []).append(s)
    for stages in by.values():
        stages.sort(key=lambda s: DAYS[s["stage"]])
    return dict(sorted(by.items()))


def timeline_args(stages, effluent, mapping):
    return dict(
        stage_labels=[s["stage"] for s in stages],
        stage_time_days=[DAYS[s["stage"]] for s in stages],
        observed_tau_s=[s["tau_s"] for s in stages],
        observed_tau_s_std=[s["tau_s_std"] for s in stages],
        tau_identifiable=[s["tau_is_identifiable"] for s in stages],
        sigma_real_us_cm=[s["sigma_real_level"] for s in stages],
        observed_chargeability=[s["chargeability"] for s in stages],
        observed_chargeability_std=[s["chargeability_std"] for s in stages],
        effluent_pore_volumes=effluent["x_values"],
        effluent_conductivity_us_cm=effluent["values"],
        pore_volumes_per_day=mapping["pore_volumes_per_day"],
        pore_volumes_at_day_zero=mapping["pore_volumes_at_day_zero"],
    )


# ---------------------------------------------------------------------------
def fig3_tau_definitions():
    cal = column_calibration("col32_1mMNaCl").calibration
    rows = []
    for spread in np.logspace(math.log10(0.05), math.log10(3.0), 25):
        est = estimate_sip_parameters(
            mean_pore_radius_m=cal.pore_radius_m, std_pore_radius_m=spread * cal.pore_radius_m,
            fluid_conductivity_sm=cal.fluid_conductivity_s_m,
            ionic_strength_mol_l=cal.ionic_strength_mol_l,
            surface_conductance_s=cal.surface_conductance_s, porosity=cal.porosity,
            surface_diffusivity_m2_s=cal.surface_diffusivity_m2_s)
        rows.append({"spread": float(spread), "tau_mean_s": est.tau_mean_s,
                     "tau_peak_s": est.tau_peak_s, "c": est.c_exponent})
    return rows


def fig4_calibration(repro):
    out = {}
    for column in ("col32_1mMNaCl", "col11_10mMNaCl"):
        res = column_calibration(column)
        cal, block = res.calibration, res.estimate_sip_parameters_arguments
        fluid = {"fluid_conductivity_sm": cal.fluid_conductivity_s_m,
                 "ionic_strength_mol_l": cal.ionic_strength_mol_l}
        obs = repro[column]
        variants = {
            "generic defaults": dict(mean_pore_radius_m=10e-6, std_pore_radius_m=3e-6, porosity=0.35),
            "radius only": dict(mean_pore_radius_m=cal.pore_radius_m,
                                std_pore_radius_m=0.3 * cal.pore_radius_m, porosity=0.35),
            "full calibration": block,
        }
        residuals = {}
        for name, args in variants.items():
            est = estimate_sip_parameters(**args, **fluid)
            mis = compare_sip_prediction_to_observation(
                predicted_tau_s=est.tau_peak_s, observed_tau_s=obs["tau_s"]["median"],
                observed_tau_s_reproducibility=obs["tau_s"]["between_run_std"],
                predicted_chargeability=est.chargeability_mean,
                observed_chargeability=obs["chargeability"]["median"],
                observed_chargeability_reproducibility=obs["chargeability"]["between_run_std"])
            residuals[name] = {p.parameter: p.residual_in_sigma for p in mis.parameters}
            residuals[name]["predicted_c"] = est.c_exponent

        width = []
        for spread in np.logspace(math.log10(0.05), math.log10(8.0), 30):
            est = estimate_sip_parameters(
                mean_pore_radius_m=cal.pore_radius_m, std_pore_radius_m=spread * cal.pore_radius_m,
                surface_conductance_s=cal.surface_conductance_s, porosity=cal.porosity,
                surface_diffusivity_m2_s=cal.surface_diffusivity_m2_s, **fluid)
            width.append({"spread": float(spread), "c": est.c_exponent})
        out[column] = {"residual_sigma": residuals, "c_vs_spread": width,
                       "measured_c": obs["c"]["median"], "measured_c_std": obs["c"]["between_run_std"],
                       "calibration": cal.model_dump()}
    return out


def fig5_axis(series_fit, effluent):
    post = [s for s in series_fit["stages"] if s["stage"] != "pre"]
    days = [DAYS[s["stage"]] for s in post]
    bulk = [s["sigma_real_level"] for s in post]
    best = reconcile_time_axis(stage_time_days=days, stage_bulk_conductivity_us_cm=bulk,
                               effluent_pore_volumes=effluent["x_values"],
                               effluent_conductivity_us_cm=effluent["values"]).model_dump()
    rng = np.random.default_rng(SEED)
    samples = []
    for _ in range(N_BOOT):
        pick = rng.integers(0, len(days), len(days))
        try:
            m = reconcile_time_axis(stage_time_days=[days[i] for i in pick],
                                    stage_bulk_conductivity_us_cm=[bulk[i] for i in pick],
                                    effluent_pore_volumes=effluent["x_values"],
                                    effluent_conductivity_us_cm=effluent["values"])
        except ValueError:
            continue
        samples.append({"pore_volumes_per_day": m.pore_volumes_per_day,
                        "pore_volumes_at_day_zero": m.pore_volumes_at_day_zero,
                        "formation_factor": m.formation_factor})
    stage_pv = {}
    for label, day in DAYS.items():
        pv = [s["pore_volumes_at_day_zero"] + s["pore_volumes_per_day"] * day for s in samples]
        stage_pv[label] = {"best": best["pore_volumes_at_day_zero"] + best["pore_volumes_per_day"] * day,
                           "p5": float(np.percentile(pv, 5)), "p95": float(np.percentile(pv, 95))}
    return {"best": best, "bootstrap": samples, "stage_pore_volumes": stage_pv,
            "reconcile_days": days, "reconcile_bulk": bulk}


def fig6_fluid_vs_surface(series_fit, effluent, axis):
    out = {}
    for key, stages in pair_stages(series_fit).items():
        args = timeline_args(stages, effluent, axis["best"])
        timeline = build_observation_timeline(column=f"pair{key}", **args)
        usable = [p for p in timeline.points if p.fluid_conductivity_s_m and p.observed_chargeability]
        budget = confounder_budget(
            labels=[p.label for p in usable],
            fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in usable],
            observed_chargeability=[p.observed_chargeability for p in usable],
            observed_chargeability_std=[p.observed_chargeability_std for p in usable])
        fluid = fluid_only_chargeability(
            labels=[p.label for p in usable],
            fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in usable],
            ionic_strength_mol_l=[p.ionic_strength_mol_l for p in usable],
            observed_chargeability=[p.observed_chargeability for p in usable],
            observed_chargeability_std=[p.observed_chargeability_std for p in usable],
            mean_pore_radius_m=FLUID_ONLY_RADIUS_M)
        sens = timeline_sensitivity(
            stage_labels=args["stage_labels"], stage_time_days=args["stage_time_days"],
            observed_chargeability=args["observed_chargeability"],
            observed_chargeability_std=args["observed_chargeability_std"],
            effluent_pore_volumes=effluent["x_values"],
            effluent_conductivity_us_cm=effluent["values"],
            reconcile_stage_time_days=axis["reconcile_days"],
            reconcile_stage_bulk_conductivity_us_cm=axis["reconcile_bulk"],
            effluent_relative_error=0.05, mean_pore_radius_m=FLUID_ONLY_RADIUS_M,
            n_samples=N_BOOT, seed=SEED)
        fit = fit_forward_to_stages(column=f"pair{key}", **args, hold_surface_diffusivity=True)
        out[key] = {"timeline": timeline.model_dump(), "budget": budget.model_dump(),
                    "fluid_only": fluid.model_dump(), "sensitivity": sens.model_dump(),
                    "fit_d_held": fit.model_dump()}
        print(f"  pair {key}: budget {budget.verdict}, fluid-only {fluid.verdict}, robust {sens.robust}")
    return out


def fig7_identifiability(series_fit, effluent, axis, fluid_results):
    # (a) The exact degeneracy on synthetic data with a known truth: moving
    # r -> k r, D_eff -> k^2 D_eff, Sigma_s -> k Sigma_s leaves tau and m unchanged.
    truth = dict(r=12e-6, d=1.0e-9, s=3e-9)
    fluids = [(0.30, 0.03), (0.20, 0.02), (0.10, 0.01), (0.06, 0.006)]
    noise = 0.03
    rng = np.random.default_rng(SEED)

    def predict(r, d, s, sw, ionic):
        return estimate_sip_parameters(
            mean_pore_radius_m=r, std_pore_radius_m=0.3 * r, fluid_conductivity_sm=sw,
            ionic_strength_mol_l=ionic, surface_conductance_s=s, surface_diffusivity_m2_s=d,
            porosity=0.35)

    obs = []
    for sw, ionic in fluids:
        e = predict(truth["r"], truth["d"], truth["s"], sw, ionic)
        obs.append((sw, ionic, e.tau_peak_s * (1 + noise * rng.standard_normal()),
                    e.chargeability_mean * (1 + noise * rng.standard_normal())))
    sigma_ln_r = math.sqrt(math.log(1 + 0.2 ** 2))
    profile = []
    for k in np.logspace(-0.35, 0.35, 41):
        chi = 0.0
        for sw, ionic, tau, m in obs:
            e = predict(k * truth["r"], k ** 2 * truth["d"], k * truth["s"], sw, ionic)
            chi += ((math.log10(e.tau_peak_s) - math.log10(tau)) / (noise / math.log(10))) ** 2
            chi += ((e.chargeability_mean - m) / (noise * m)) ** 2
        con = (math.log(k) / sigma_ln_r) ** 2
        profile.append({"k": float(k), "data_chi2": chi, "with_radius_chi2": chi + con})

    # (b) Measurement ranking on the apatite pairs, evaluated at the D_eff-held fit.
    ranking = {}
    for key, stages in pair_stages(series_fit).items():
        if key not in ("1", "2"):
            continue
        params = {p["name"]: p["value"] for p in fluid_results[key]["fit_d_held"]["parameters"]}
        args = timeline_args(stages, effluent, axis["best"])
        design = rank_next_measurements(
            **{k: v for k, v in args.items()},
            pore_radius_m=params["pore_radius_m"],
            surface_diffusivity_m2_s=params["surface_diffusivity_m2_s"],
            surface_conductance_s=params["surface_conductance_s"],
            formation_factor=axis["best"]["formation_factor"])
        ranking[key] = design.model_dump()
    return {"truth": truth, "noise": noise, "radius_constraint_rel": 0.2,
            "profile": profile, "ranking": ranking}


def main() -> None:
    char = json.loads((OUT / "char_data.json").read_text())
    series_fit = char["series_fit"]
    effluent = char["effluent"]["curves"]["solution_conductivity_uScm"]

    print("fig3 ...")
    fig3 = fig3_tau_definitions()
    print("fig4 ...")
    fig4 = fig4_calibration(char["reproducibility"])
    print("fig5 ...")
    axis = fig5_axis(series_fit, effluent)
    print(f"  F = {axis['best']['formation_factor']}, {len(axis['bootstrap'])} bootstrap mappings")
    print("fig6 ...")
    fig6 = fig6_fluid_vs_surface(series_fit, effluent, axis)
    print("fig7 ...")
    fig7 = fig7_identifiability(series_fit, effluent, axis, fig6)

    (OUT / "model_data.json").write_text(json.dumps(
        {"fig3_tau": fig3, "fig4": fig4, "fig5_axis": axis, "fig6": fig6, "fig7": fig7},
        indent=1, default=str))
    print(f"wrote {OUT / 'model_data.json'}")


if __name__ == "__main__":
    main()
