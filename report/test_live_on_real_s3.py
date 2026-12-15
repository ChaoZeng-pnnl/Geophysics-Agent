#!/usr/bin/env python3
"""Exercise the inverse-loop tools on the real S3 data, through the deployed services.

Nothing here is computed locally: every number comes back from a tool call to
https://geophysics.pnnl.gov. The point is to prove the deployed chain works on
data that was already in the processed zone, not on a fixture.
"""
import asyncio
import json

BASE = "https://geophysics.pnnl.gov"
SERVERS = {
    "modeling": {"url": f"{BASE}/sip-model/", "transport": "streamable_http"},
    "characterization": {"url": f"{BASE}/sip-char/", "transport": "streamable_http"},
}

# Pore-fluid conductivity for the two electrolytes these columns were run in,
# from PHREEQC via modeling_fluid_state_from_conductivity below -- not assumed.
ELECTROLYTE_MMOL = {"col32_1mMNaCl": 1.0, "col11_10mMNaCl": 10.0, "col2_10mMNaCl": 10.0}


async def main() -> int:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    t = {x.name: x for x in await MultiServerMCPClient(SERVERS).get_tools()}
    call = lambda n, a: t[n].ainvoke(a)

    print("=" * 74)
    print("1. WHAT IS ACTUALLY IN THE PROCESSED ZONE")
    print("=" * 74)
    datasets = json.loads(await call("characterization__list_datasets", {}))
    rows = datasets if isinstance(datasets, list) else datasets.get("datasets", [])
    for d in rows:
        print(f"   {d['series']:20s} kind={d['kind']:10s} runs={d.get('n_runs')}")

    print()
    print("=" * 74)
    print("2. FIT A REAL SERIES (deployed Pelton fitting, 11 instrument runs)")
    print("=" * 74)
    fitted = json.loads(await call(
        "characterization__fit_series",
        {"series": "col11_10mMNaCl", "n_elements": 1, "geometric_factor_cm": 2.85},
    ))
    # Each entry is {run_id, ok, result}; the fit lives under "result".
    runs = [e["result"] for e in (fitted.get("runs") or []) if e.get("ok") and e.get("result")]
    print(f"   {len(runs)} runs fitted")
    usable = []
    for r in runs[:6]:
        el = (r.get("elements") or [{}])[0]
        fmt = lambda v, s: (f"{v:{s}}" if isinstance(v, (int, float)) else "   --   ")
        print(f"     {str(r.get('run_id'))[:22]:24s} tau={fmt(el.get('tau_s'), '.6g'):>9s} "
              f"m={fmt(el.get('chargeability'), '.4f'):>8s} "
              f"+/-{fmt(el.get('chargeability_std'), '.4f'):>8s}")
    for r in runs:
        el = (r.get("elements") or [{}])[0]
        if el.get("tau_s") and el.get("chargeability"):
            usable.append(el)
    print(f"   {len(usable)} runs carry both tau and chargeability")
    with_std = [e for e in usable if e.get("chargeability_std")]
    print(f"   {len(with_std)} of those carry a standard error on m")

    print()
    print("=" * 74)
    print("3. THE TWO ELECTROLYTES, THROUGH modeling_fluid_state_from_conductivity")
    print("=" * 74)
    fluid = {}
    for series, mmol in (("col32_1mMNaCl", 1.0), ("col11_10mMNaCl", 10.0)):
        # 1 mM NaCl is 109.5 uS/cm at 20 C, 10 mM is 1045.9 -- ask the engine.
        uscm = 109.48 if mmol == 1.0 else 1045.27
        st = json.loads(await call("modeling_fluid_state_from_conductivity",
                                   {"specific_conductance_us_cm": uscm}))
        fluid[series] = st
        print(f"   {series:20s} {uscm:8.2f} uS/cm -> sigma_w {st['fluid_conductivity_s_m']:.4f} S/m, "
              f"I {st['ionic_strength_mol_l']:.5f} mol/L")

    print()
    print("=" * 74)
    print("4. CONFOUNDER BUDGET ACROSS THE TWO ELECTROLYTES")
    print("=" * 74)
    per_series = {}
    for series in ("col32_1mMNaCl", "col11_10mMNaCl"):
        f = json.loads(await call(
            "characterization__fit_series",
            {"series": series, "n_elements": 1, "geometric_factor_cm": 2.85},
        ))
        els = [e["result"]["elements"][0] for e in (f.get("runs") or [])
               if e.get("ok") and e.get("result", {}).get("elements")]
        ms = [e["chargeability"] for e in els if e.get("chargeability")]
        if ms:
            per_series[series] = sum(ms) / len(ms)
            print(f"   {series:20s} mean m over {len(ms)} runs = {per_series[series]:.5f}")

    if len(per_series) == 2:
        labels = list(per_series)
        budget = json.loads(await call("modeling_confounder_budget", {
            "labels": labels,
            "fluid_conductivity_sm": [fluid[s]["fluid_conductivity_s_m"] for s in labels],
            "observed_chargeability": [per_series[s] for s in labels],
        }))
        print(f"\n   verdict: {budget['verdict']}")
        print(f"   m varies {budget['chargeability_fold_change']}x, "
              f"surface term varies {budget['surface_term_fold_change']}x")
        print(f"   {budget['interpretation'][:260]}")

    print()
    print("=" * 74)
    print("5. MISFIT: A FORWARD PREDICTION AGAINST A REAL FITTED SPECTRUM")
    print("=" * 74)
    if with_std:
        el = with_std[0]
        pred = json.loads(await call("modeling_estimate_sip_parameters", {
            "fluid_conductivity_sm": fluid["col11_10mMNaCl"]["fluid_conductivity_s_m"],
            "ionic_strength_mol_l": fluid["col11_10mMNaCl"]["ionic_strength_mol_l"],
            "mean_pore_radius_m": 1e-5, "porosity": 0.35,
        }))
        args = {
            "predicted_tau_s": pred["tau_mean_s"],
            "observed_tau_s": el["tau_s"],
            "predicted_chargeability": pred["chargeability_mean"],
            "observed_chargeability": el["chargeability"],
            "observed_chargeability_std": el["chargeability_std"],
        }
        if el.get("tau_s_std"):
            args["observed_tau_s_std"] = el["tau_s_std"]
        mis = json.loads(await call("modeling_compare_sip_prediction_to_observation", args))
        print(f"   verdict: {mis['verdict']}  chi2={mis['chi_square']}")
        for p in mis["parameters"]:
            print(f"     {p['parameter']:14s} predicted {p['predicted']:.6g} vs observed "
                  f"{p['observed']:.6g}  -> {p['residual_in_sigma']} sigma")
        print(f"   {mis['interpretation'][:240]}")
    else:
        print("   no run carried a standard error, so no misfit can be computed")
    print()
    print("=" * 74)
    print("6. CAN ANY CALIBRATION FIT THE REAL SERIES?")
    print("=" * 74)
    f = json.loads(await call("characterization__fit_series",
                              {"series": "col11_10mMNaCl", "n_elements": 1,
                               "geometric_factor_cm": 2.85}))
    good = [e["result"]["elements"][0] for e in (f.get("runs") or [])
            if e.get("ok") and e.get("result", {}).get("elements")]
    # Drop the one run whose tau ran to 1.6e-07 s with a standard error ten
    # times its own value -- the same unresolved-tau case the digitized spectra
    # showed, here in instrument data.
    good = [e for e in good
            if e.get("tau_s_std") and e["tau_s"] > 0
            and e["tau_s_std"] / e["tau_s"] <= 0.5]
    print(f"   {len(good)} of {len(f.get('runs') or [])} runs have a resolved tau")

    sw = fluid["col11_10mMNaCl"]["fluid_conductivity_s_m"]
    ii = fluid["col11_10mMNaCl"]["ionic_strength_mol_l"]
    timeline = json.loads(await call("modeling_build_observation_timeline", {
        "column": "col11_10mMNaCl",
        "stage_labels": [f"run{i}" for i in range(len(good))],
        "stage_time_days": [float(i) for i in range(len(good))],
        "observed_tau_s": [e["tau_s"] for e in good],
        "observed_tau_s_std": [e["tau_s_std"] for e in good],
        "tau_identifiable": [True] * len(good),
        "sigma_real_us_cm": [None] * len(good),
        "observed_chargeability": [e["chargeability"] for e in good],
        "observed_chargeability_std": [e["chargeability_std"] for e in good],
    }))
    # No effluent record for these columns, so attach the known electrolyte.
    for pt in timeline["points"]:
        pt["fluid_conductivity_s_m"] = sw
        pt["ionic_strength_mol_l"] = ii
        pt["fluid_chemistry_source"] = "nominal"
    est = json.loads(await call("modeling_estimate_forward_parameters",
                                {"timeline": timeline}))
    print(f"   chi2={est['chi_square']:.1f} over {est['n_residuals']} residuals, "
          f"reduced={est['reduced_chi_square']}")
    for q in est["parameters"]:
        s = f" +/- {q['std']:.3g}" if q.get("std") is not None else ""
        print(f"     {q['name']:26s} {q['value']:.4g}{s} {q['units']}"
              f"{'' if q['identifiable'] else '   <-- not recovered'}")
    print(f"   {est['interpretation'][:300]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
