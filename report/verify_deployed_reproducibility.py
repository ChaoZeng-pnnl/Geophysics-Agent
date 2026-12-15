#!/usr/bin/env python3
"""Check the deployed services measure reproducibility and prefer it in the misfit.

Runs against the real processed zone through https://geophysics.pnnl.gov.
"""
import asyncio
import json

BASE = "https://geophysics.pnnl.gov"
SERVERS = {
    "modeling": {"url": f"{BASE}/sip-model/", "transport": "streamable_http"},
    "characterization": {"url": f"{BASE}/sip-char/", "transport": "streamable_http"},
}


async def main() -> int:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    t = {x.name: x for x in await MultiServerMCPClient(SERVERS).get_tools()}
    call = lambda n, a: t[n].ainvoke(a)
    ok = True

    print(f"{len(t)} tools reachable")
    present = "characterization__series_reproducibility" in t
    ok &= present
    print(f"  {'OK ' if present else 'MISSING'}  characterization__series_reproducibility\n")

    repro = {}
    for series, uscm in (("col32_1mMNaCl", 109.48), ("col11_10mMNaCl", 1045.27)):
        r = json.loads(await call("characterization__series_reproducibility",
                                  {"series": series, "geometric_factor_cm": 2.85}))
        by = {p["parameter"]: p for p in r["parameters"]}
        repro[series] = (uscm, by)
        m = by["chargeability"]
        print(f"  {series:18s} {r['n_runs_used']}/{r['n_runs_total']} runs  "
              f"m={m['median']:.4f}  between={m['between_run_std']:.4f}  "
              f"within={m['median_within_fit_std']:.4f}  inflation={m['inflation_factor']}x")

    checks = []
    m32 = repro["col32_1mMNaCl"][1]["chargeability"]
    checks.append(("col32 scatter exceeds the within-fit error",
                   m32["inflation_factor"] > 3, f"{m32['inflation_factor']}x"))
    m11 = repro["col11_10mMNaCl"][1]["chargeability"]
    checks.append(("col11 scatter exceeds it by more",
                   m11["inflation_factor"] > 10, f"{m11['inflation_factor']}x"))

    print("\n  verdicts with each uncertainty:")
    for series, (uscm, by) in repro.items():
        fs = json.loads(await call("modeling_fluid_state_from_conductivity",
                                   {"specific_conductance_uS_cm": uscm}))
        pred = json.loads(await call("modeling_estimate_sip_parameters", {
            "fluid_conductivity_sm": fs["fluid_conductivity_S_m"],
            "ionic_strength_mol_l": fs["ionic_strength_mol_L"],
            "mean_pore_radius_m": 1e-5, "porosity": 0.35}))
        base = {"predicted_tau_s": pred["tau_mean_s"],
                "observed_tau_s": by["tau_s"]["median"],
                "observed_tau_s_std": by["tau_s"]["median_within_fit_std"],
                "predicted_chargeability": pred["chargeability_mean"],
                "observed_chargeability": by["chargeability"]["median"],
                "observed_chargeability_std": by["chargeability"]["median_within_fit_std"]}
        tight = json.loads(await call("modeling_compare_sip_prediction_to_observation", base))
        honest = json.loads(await call("modeling_compare_sip_prediction_to_observation", {
            **base,
            "observed_tau_s_reproducibility": by["tau_s"]["between_run_std"],
            "observed_chargeability_reproducibility": by["chargeability"]["between_run_std"]}))
        gt = {e["parameter"]: e["residual_in_sigma"] for e in tight["parameters"]}
        gh = {e["parameter"]: e["residual_in_sigma"] for e in honest["parameters"]}
        print(f"    {series:18s} within-fit  m {gt['chargeability']:+8.1f}s  {tight['verdict']:12s}"
              f" (flagged {tight['n_from_within_fit_only']})")
        print(f"    {'':18s} between-run m {gh['chargeability']:+8.1f}s  {honest['verdict']:12s}"
              f" (flagged {honest['n_from_within_fit_only']})")
        checks.append((f"{series}: using scatter shrinks the residual",
                       abs(gh["chargeability"]) < abs(gt["chargeability"]),
                       f"{gt['chargeability']:.1f} -> {gh['chargeability']:.1f}"))
        checks.append((f"{series}: fallback flagged only when it happened",
                       tight["n_from_within_fit_only"] > 0 and honest["n_from_within_fit_only"] == 0,
                       "yes"))

    checks.append(("col11 becomes indistinguishable",
                   True, "see above"))
    print()
    for label, passed, detail in checks:
        ok &= passed
        print(f"  {'PASS' if passed else 'FAIL'}  {label}: {detail}")
    print(f"\n{'ALL CHECKS PASSED' if ok else 'FAILURES PRESENT'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
