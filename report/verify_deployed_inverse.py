#!/usr/bin/env python3
"""Check the deployed services expose and run the inverse-loop tools."""
import asyncio
import math
import json

BASE = "https://geophysics.pnnl.gov"
SERVERS = {
    "modeling": {"url": f"{BASE}/sip-model/", "transport": "streamable_http"},
    "characterization": {"url": f"{BASE}/sip-char/", "transport": "streamable_http"},
}

EXPECTED = [
    "characterization__fit_sigma_imag_spectrum",
    "characterization__fit_sigma_imag_series",
    "modeling_fluid_state_from_conductivity",
    "modeling_build_observation_timeline",
    "modeling_reconcile_time_axis",
    "modeling_confounder_budget",
    "modeling_estimate_forward_parameters",
    "modeling_compare_sip_prediction_to_observation",
    "modeling_pool_surface_salinity_exponent",
    "modeling_stage_fluid_robustness",
    "modeling_chargeability_error_tolerance",
]


async def main() -> int:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    client = MultiServerMCPClient(SERVERS)
    tools = await client.get_tools()
    by_name = {t.name: t for t in tools}
    print(f"{len(tools)} tools reachable across both services\n")

    ok = True
    for name in EXPECTED:
        present = name in by_name
        ok &= present
        print(f"  {'OK ' if present else 'MISSING'}  {name}")

    checks = []

    # 1. The corrected database is live: 1 mM NaCl must give ~123 uS/cm at 25 C.
    r = json.loads(await by_name["modeling_run_phreeqc_speciation"].ainvoke(
        {"ph": 7.0, "temp_c": 25.0, "na_mg_l": 22.99, "cl_mg_l": 35.45, "minerals": []}))
    sc = r["aqueous_state"]["specific_conductance_uS_cm"]
    checks.append(("NaCl conductance benchmark", 115 <= sc <= 131, f"{sc} uS/cm"))

    # 2. Phosphate chemistry is reachable at all.
    r = json.loads(await by_name["modeling_run_phreeqc_speciation"].ainvoke(
        {"ph": 7.5, "temp_c": 20.0, "ca_mg_l": 80.0, "phosphate_mg_l_as_p": 15.0,
         "minerals": ["Hydroxyapatite"]}))
    sis = {s["mineral"]: s["SI"] for s in r["saturation_indices"]}
    checks.append(("apatite SI computed", "Hydroxyapatite" in sis, str(sis)))

    # 3. A measured conductance becomes a pore-fluid state.
    r = json.loads(await by_name["modeling_fluid_state_from_conductivity"].ainvoke(
        {"specific_conductance_us_cm": 1000.0}))
    checks.append(("fluid state solved", abs(r["fluid_conductivity_s_m"] - 0.1) < 1e-6,
                   f"I={r['ionic_strength_mol_l']}"))

    # 4. The confounder split runs and multiplies the right way round.
    r = json.loads(await by_name["modeling_confounder_budget"].ainvoke(
        {"labels": ["a", "b", "c", "d"],
         "fluid_conductivity_sm": [0.5, 0.2, 0.05, 0.02],
         "observed_chargeability": [0.001, 0.0025, 0.01, 0.025]}))
    checks.append(("confounder: pure fluid effect identified",
                   r["verdict"] == "mostly_fluid", r["verdict"]))

    # 4b. An m within 2 sigma of zero must not set the fold-change (SMI column,
    # PNNL-30440 Fig 3.48: day 3 = 0.024 +/- 0.029 once turned 2.33x into "fluid").
    r = json.loads(await by_name["modeling_confounder_budget"].ainvoke(
        {"labels": ["day3", "day15", "day26", "day27", "day33", "day46", "day55"],
         "fluid_conductivity_sm": [0.1082, 0.03344, 0.03398, 0.03341, 0.03341, 0.02925, 0.02929],
         "observed_chargeability": [0.0240, 0.0695, 0.1079, 0.1399, 0.1618, 0.1543, 0.1423],
         "observed_chargeability_std": [0.0289, 0.0032, 0.0072, 0.0136, 0.0173, 0.0091, 0.0070]}))
    checks.append(("confounder: undetermined m left out of the fold-change",
                   r.get("excluded_from_fold_change") == ["day3"]
                   and r["verdict"] == "surface_change_survives",
                   f"{r['verdict']}, excluded {r.get('excluded_from_fold_change')}, "
                   f"m x{r['chargeability_fold_change']}"))

    # 4c. Pooling b leaves out the uncertain fit (apatite pairs: 0.352 +/- 0.050).
    r = json.loads(await by_name["modeling_pool_surface_salinity_exponent"].ainvoke(
        {"labels": ["1", "2", "3"], "exponents": [-0.2, 0.32, 0.37], "exponent_std": [0.45, 0.08, 0.07]}))
    checks.append(("b pooled, uncertain fit left out",
                   r["excluded_labels"] == ["1"] and abs(r["exponent"] - 0.3484) < 1e-3,
                   f"b = {r['exponent']:.3f} +/- {r['exponent_std']:.3f}, left out {r['excluded_labels']}"))

    # 4d. m doubling at constant fluid: robust surface change, and a flip point.
    stage_args = {"labels": ["s1", "s2", "s3"], "observed_chargeability": [0.070, 0.071, 0.150],
                  "observed_chargeability_std": [0.003, 0.003, 0.006], "mean_pore_radius_m": 20e-6}
    r = json.loads(await by_name["modeling_stage_fluid_robustness"].ainvoke(
        {**stage_args, "fluid_conductivity_us_cm": [300.0] * 3, "fluid_conductivity_std_us_cm": [30.0] * 3,
         "surface_salinity_exponents": [0.35]}))
    checks.append(("stage-fluid robustness: robust surface change",
                   r["fluid_only_verdicts"] == {"surface_change_indicated": 1.0} and r["fluid_only_robust"],
                   f"{r['n_runs']} runs, {r['fluid_only_verdicts']}"))
    st = json.loads(await by_name["modeling_fluid_state_from_conductivity"].ainvoke(
        {"specific_conductance_us_cm": 300.0}))
    r = json.loads(await by_name["modeling_chargeability_error_tolerance"].ainvoke(
        {**stage_args, "fluid_conductivity_sm": [st["fluid_conductivity_s_m"]] * 3,
         "ionic_strength_mol_l": [st["ionic_strength_mol_l"]] * 3, "surface_salinity_exponent": 0.35,
         "surface_salinity_exponent_std": 0.05}))
    checks.append(("error tolerance: flip point and repeatability given",
                   r["verdict_flip_factor"] is not None and 1 < r["verdict_flip_factor"] < 10
                   and r["verdict_repeatability_threshold_fraction"] is not None,
                   f"flip at {r['verdict_flip_factor']}x, m repeatability "
                   f"{r['verdict_repeatability_threshold_fraction']}"))

    # 4e. Two relaxations: the main amplitude must not absorb the second (found on the
    # synthetic column). Main d_sigma = 1 at 0.3 Hz, second 0.8 at 40 Hz, 1% fixed ripple.
    def cc_imag(f, d, tau, c):
        wt = (2 * math.pi * f * tau) ** c
        return d * wt * math.sin(c * math.pi / 2) / (1 + 2 * wt * math.cos(c * math.pi / 2) + wt ** 2)
    fq = [10 ** (-2 + 4 * i / 32) for i in range(33)]
    two = [(cc_imag(f, 1.0, 1 / (2 * math.pi * 0.3), 0.4) + cc_imag(f, 0.8, 1 / (2 * math.pi * 40), 0.6))
           * (1 + 0.01 * math.sin(7.3 * i)) for i, f in enumerate(fq)]
    r = json.loads(await by_name["characterization__fit_sigma_imag_spectrum"].ainvoke(
        {"frequency_hz": fq, "sigma_imag": two}))
    checks.append(("sigma'' fit keeps a second relaxation out of the main amplitude",
                   r.get("n_terms") == 2 and abs(r["d_sigma"] - 1.0) < 0.05,
                   f"n_terms {r.get('n_terms')}, d_sigma {r['d_sigma']:.3f} (one term: {r.get('d_sigma_one_term')})"))

    # 4f. The fluid error is carried into the fluid-only prediction.
    r = json.loads(await by_name["modeling_fluid_only_chargeability"].ainvoke(
        {"labels": ["a", "b"], "fluid_conductivity_sm": [0.03, 0.24], "ionic_strength_mol_l": [0.0024, 0.021],
         "observed_chargeability": [0.04, 0.02], "observed_chargeability_std": [0.0005, 0.0005],
         "mean_pore_radius_m": 20e-6, "surface_salinity_exponent": 0.35,
         "fluid_conductivity_std_sm": [0.0015, 0.012]}))
    p_b = r["points"][1]
    checks.append(("fluid-only carries the fluid error",
                   (p_b.get("predicted_fitted_exponent_std") or 0) > 0
                   and not any("No fluid error was supplied" in l for l in r["limitations"]),
                   f"prediction std {p_b.get('predicted_fitted_exponent_std')}"))

    # 5. A spectrum whose peak is out of band must not claim tau.

    freqs = [10 ** (-2 + 4 * i / 40) for i in range(41)]
    tau = 1e-6
    sig = []
    for f in freqs:
        wt = (2 * math.pi * f * tau) ** 0.7
        half = 0.7 * math.pi / 2
        sig.append(1.5 * wt * math.sin(half) / (1 + 2 * wt * math.cos(half) + wt ** 2))
    r = json.loads(await by_name["characterization__fit_sigma_imag_spectrum"].ainvoke(
        {"frequency_hz": freqs, "sigma_imag": sig}))
    checks.append(("out-of-band tau refused", r["tau_is_identifiable"] is False,
                   f"peak {r['peak_frequency_hz']:.3g} Hz, in_band={r['peak_in_band']}"))

    # 6. The time-axis mapping never claims to be a measurement.
    r = json.loads(await by_name["modeling_reconcile_time_axis"].ainvoke(
        {"stage_time_days": [7.0, 12.0, 30.0, 70.0],
         "stage_bulk_conductivity_us_cm": [720.0, 690.0, 360.0, 70.0],
         "effluent_pore_volumes": [2.37, 3.45, 4.57, 5.69, 7.38],
         "effluent_conductivity_us_cm": [6800.0, 2051.0, 641.0, 521.0, 352.0]}))
    checks.append(("reconciliation flagged as inferred",
                   r["is_a_measurement"] is False and r["n_starting_points"] > 1,
                   f"{r['n_starting_points']} starts, F={r['formation_factor']}"))

    print()
    for label, passed, detail in checks:
        ok &= passed
        print(f"  {'PASS' if passed else 'FAIL'}  {label}: {detail}")

    print(f"\n{'ALL CHECKS PASSED' if ok else 'FAILURES PRESENT'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
