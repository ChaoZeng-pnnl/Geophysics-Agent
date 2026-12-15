#!/usr/bin/env python3
"""Drive modeling_column_calibration through MCP and check its argument blocks
reproduce the real observations when passed to the forward tools unchanged.

Observations come from the deployed characterization service (read-only); the
modeling server is the local checkout, in process, so this tests the change
before it ships. Run from Modeling-tool/ with its venv.
"""
import asyncio
import json
import sys

from fastmcp import Client

DEPLOYED = "https://geophysics.pnnl.gov/sip-model/"


def modeling_target():
    """`--deployed` checks the live service; otherwise the local checkout, in process."""
    if "--deployed" in sys.argv:
        return DEPLOYED
    sys.path.insert(0, ".")
    from mcp_server import mcp_app
    return mcp_app

CHAR = "https://geophysics.pnnl.gov/sip-char/"
COLUMNS = {"col32_1mMNaCl": 109.48, "col11_10mMNaCl": 1045.27}


def payload(result):
    return json.loads(result.content[0].text)


async def main() -> int:
    ok = True
    async with Client(CHAR) as char, Client(modeling_target()) as model:
        names = {t.name for t in await model.list_tools()}
        print(f"modeling_column_calibration registered: {'modeling_column_calibration' in names}")
        ok &= "modeling_column_calibration" in names

        listing = payload(await model.call_tool("modeling_column_calibration", {}))
        print(f"list: found={listing['found']} available={listing['available_columns']}")
        missing = payload(await model.call_tool("modeling_column_calibration", {"column": "col99"}))
        print(f"unknown column: found={missing['found']} args={missing['estimate_sip_parameters_arguments']}")
        ok &= not missing["found"] and not missing["estimate_sip_parameters_arguments"]

        for column, uscm in COLUMNS.items():
            cal = payload(await model.call_tool("modeling_column_calibration", {"column": column}))
            r = payload(await char.call_tool("characterization__series_reproducibility",
                                             {"series": column, "geometric_factor_cm": 2.85}))
            by = {p["parameter"]: p for p in r["parameters"]}
            fs = payload(await model.call_tool("modeling_fluid_state_from_conductivity",
                                               {"specific_conductance_us_cm": uscm}))
            fluid = {"fluid_conductivity_sm": fs["fluid_conductivity_s_m"],
                     "ionic_strength_mol_l": fs["ionic_strength_mol_l"]}

            pred = payload(await model.call_tool(
                "modeling_estimate_sip_parameters",
                {**cal["estimate_sip_parameters_arguments"], **fluid}))
            coupled = payload(await model.call_tool(
                "modeling_couple_phreeqc_to_sip",
                {**cal["couple_phreeqc_to_sip_arguments"], **fluid,
                 "mineral": "Calcite", "moles_precipitated_mol_l": 0.0}))

            mis = payload(await model.call_tool("modeling_compare_sip_prediction_to_observation", {
                "predicted_tau_s": pred["tau_mean_s"],
                "observed_tau_s": by["tau_s"]["median"],
                "observed_tau_s_std": by["tau_s"]["median_within_fit_std"],
                "observed_tau_s_reproducibility": by["tau_s"]["between_run_std"],
                "predicted_chargeability": pred["chargeability_mean"],
                "observed_chargeability": by["chargeability"]["median"],
                "observed_chargeability_std": by["chargeability"]["median_within_fit_std"],
                "observed_chargeability_reproducibility": by["chargeability"]["between_run_std"],
            }))
            res = {x["parameter"]: x["residual_in_sigma"] for x in mis["parameters"]}
            # The coupling result rounds tau and m for display, so compare at 0.1%.
            agree = (abs(coupled["initial_tau_s"] / pred["tau_mean_s"] - 1) < 1e-3
                     and abs(coupled["initial_chargeability"] / pred["chargeability_mean"] - 1) < 1e-3)
            print(f"\n{column}: {cal['interpretation']}")
            print(f"  predicted tau={pred['tau_mean_s']:.4g}s m={pred['chargeability_mean']:.4f} | "
                  f"observed tau={by['tau_s']['median']:.4g}s m={by['chargeability']['median']:.4f}")
            print(f"  residuals: {res}  verdict={mis['verdict']}")
            print(f"  couple_phreeqc_to_sip baseline matches estimate_sip_parameters: {agree}")
            ok &= mis["verdict"] == "consistent" and agree
    print(f"\n{'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
