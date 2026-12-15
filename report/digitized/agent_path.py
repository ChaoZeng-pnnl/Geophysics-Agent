#!/usr/bin/env python3
"""The whole analysis using only registered tools, in the order the agent calls them.

The two services are separate containers reached over HTTP, so this runs them as
separate processes and passes JSON between them -- exactly what the agent does
with tool results. No arithmetic happens here: if this script had to compute
anything itself, the tool set would still be incomplete.

Usage:
  python agent_path.py characterization   # phase 1, prints JSON
  python agent_path.py modeling           # phase 2, reads phase 1's JSON on stdin
"""
import json
import os
import sys

# Run from inside each service's own directory; python puts THIS file's folder on
# sys.path, not the working directory, so the service's `tools` package needs adding.
sys.path.insert(0, os.getcwd())

DAYS = {"pre": 0.0, "day7": 7.0, "day12": 12.0, "day30": 30.0, "day40": 40.0, "day70": 70.0}


def characterization() -> dict:
    # Registered tools only. This used to call the registry's
    # load_digitized_series directly, which is not a tool -- so the replay passed
    # while the live agent had no way to read the effluent record at all.
    from tools.sip_loader import get_digitized_series, list_sip_datasets
    from tools.sigma_imag_fitting import fit_sigma_imag_series_tool

    datasets = [{"series": d["series"], "kind": d["kind"]} for d in list_sip_datasets()]
    fits = fit_sigma_imag_series_tool("apatite_column")
    cond = get_digitized_series(
        "apatite_effluent", curves=["solution_conductivity_uScm"]
    )["curves"]["solution_conductivity_uScm"]
    return {
        "datasets": datasets,
        "fit": fits.model_dump(),
        "effluent_pore_volumes": cond["x_values"],
        "effluent_conductivity_us_cm": cond["values"],
    }


def modeling(payload: dict) -> None:
    from tools.inverse import (
        build_observation_timeline,
        confounder_budget,
        estimate_forward_parameters,
        reconcile_time_axis,
    )

    fit = payload["fit"]
    eff_pv = payload["effluent_pore_volumes"]
    eff_ec = payload["effluent_conductivity_us_cm"]

    print("1. characterization__list_datasets")
    for d in payload["datasets"]:
        print(f"     {d['series']:20s} kind={d['kind']}")

    print("\n2. characterization__fit_sigma_imag_series('apatite_column')")
    print(f"     {fit['interpretation']}")
    print(f"     digitization: {fit['digitization_methods']}")

    by_pair: dict = {}
    for s in fit["stages"]:
        by_pair.setdefault(s["series_key"], []).append(s)
    for stages in by_pair.values():
        stages.sort(key=lambda s: DAYS[s["stage"]])

    print("\n3. modeling_reconcile_time_axis")
    post = [s for st in by_pair.values() for s in st if s["stage"] != "pre"]
    recon = reconcile_time_axis(
        stage_time_days=[DAYS[s["stage"]] for s in post],
        stage_bulk_conductivity_us_cm=[s["sigma_real_level"] for s in post],
        effluent_pore_volumes=eff_pv,
        effluent_conductivity_us_cm=eff_ec,
    )
    print(f"     {recon.interpretation}")
    print(f"     is_a_measurement={recon.is_a_measurement}")

    for pair, stages in sorted(by_pair.items()):
        print(f"\n--- pair {pair} ---")
        timeline = build_observation_timeline(
            column=f"pair{pair}",
            stage_labels=[s["stage"] for s in stages],
            stage_time_days=[DAYS[s["stage"]] for s in stages],
            observed_tau_s=[s["tau_s"] for s in stages],
            observed_tau_s_std=[s["tau_s_std"] for s in stages],
            tau_identifiable=[s["tau_is_identifiable"] for s in stages],
            sigma_real_us_cm=[s["sigma_real_level"] for s in stages],
            observed_chargeability=[s["chargeability"] for s in stages],
            observed_chargeability_std=[s["chargeability_std"] for s in stages],
            effluent_pore_volumes=eff_pv,
            effluent_conductivity_us_cm=eff_ec,
            pore_volumes_per_day=recon.pore_volumes_per_day,
            pore_volumes_at_day_zero=recon.pore_volumes_at_day_zero,
        )
        print(f"4. timeline: {timeline.n_with_fluid_chemistry}/{timeline.n_points} with fluid "
              f"chemistry, {timeline.n_with_identifiable_tau} with usable tau")

        usable = [p for p in timeline.points
                  if p.fluid_conductivity_s_m and p.observed_chargeability]
        budget = confounder_budget(
            labels=[p.label for p in usable],
            fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in usable],
            observed_chargeability=[p.observed_chargeability for p in usable],
            observed_chargeability_std=[p.observed_chargeability_std for p in usable],
        )
        print(f"5. confounder_budget: {budget.verdict} — m x{budget.chargeability_fold_change}, "
              f"surface x{budget.surface_term_fold_change}")

        est = estimate_forward_parameters(timeline)
        named = [p.name for p in est.parameters if p.identifiable] or ["none"]
        print(f"6. estimate_forward_parameters: chi2={est.chi_square:.1f} over "
              f"{est.n_residuals} residuals; identifiable: {', '.join(named)}")


if __name__ == "__main__":
    phase = sys.argv[1]
    if phase == "characterization":
        print(json.dumps(characterization()))
    else:
        modeling(json.load(sys.stdin))
