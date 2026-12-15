#!/usr/bin/env python3
"""Re-evaluate the apatite column against its documented protocol (PNNL-30440).

The earlier analysis inferred a constant-flow day-to-pore-volume mapping from the
shapes of two curves (F = 8.43, PV = 1.385 + 0.058 day). The report says the
flow was not constant: about 3 PV of polyphosphate at 0.025 mL/min, then about
six weeks static, then an AGW flush, with SIP at days 7, 12, 30/40 (static) and
70 (post-flush). This runs three versions side by side, through the tools only:

  inferred   the earlier result (model_data.json, figure 6)
  protocol   fluid per stage from the protocol and the effluent windows it
             identifies, no flow mapping
  bulk       fluid from bulk sigma' with F anchored on the pre-injection stage,
             checked against the same effluent windows and the lab F

Run from Modeling-tool/ with its venv. Reads report/paper/figures/out/*.json,
writes report/apatite_protocol/out/{evaluation.json, summary.md}.
"""
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())

from tools.bulk_fluid import fluid_from_bulk_conductivity  # noqa: E402
from tools.fluid_correction import fit_surface_salinity_exponent, fluid_only_chargeability  # noqa: E402
from tools.inverse import build_observation_timeline, confounder_budget, fit_forward_to_stages  # noqa: E402

HERE = Path(__file__).resolve().parent
FIG = HERE.parent / "paper" / "figures" / "out"
OUT = HERE / "out"
DAYS = {"pre": 0.0, "day7": 7.0, "day12": 12.0, "day30": 30.0, "day40": 40.0, "day70": 70.0}

# --- Protocol facts, each with its source in PNNL-30440 Rev 1 ----------------
AGW_US_CM, AGW_STD = 300.0, 100.0   # "AGW (< 300 uS/cm)", Sec 3.2.1.3; 250-400 in other columns' AGW effluent
LAB_F, LAB_F_STD = 3.75, 0.14        # Hanford sediment, Table B.3 (8-cm columns, calibrated cell constant)
STATIC_END_DAY = 40.0                # "monitored for approximately 40 days ... then flushed", Sec 3.2.1.3
FLUSH_FIRST_PV = (2.85, 3.85)        # first pore volume after "Begin Groundwater Flush" (2.9 PV), Fig 3.8
RECORD_END_PV = 6.5                  # last samples of the flush, Fig 3.8; day 70 is post-flush
MIN_REL_M_ERROR = 0.3                # a reference stage needs m known to better than 30%
PROTO_STD: dict = {}                 # each stage's protocol-fluid 1-sigma (uS/cm), set in main()


def window(effluent, lo, hi=None):
    vals = [v for x, v in zip(effluent["x_values"], effluent["values"]) if x >= lo and (hi is None or x <= hi)]
    if len(vals) < 2:
        raise ValueError(f"effluent window {lo}-{hi} PV holds {len(vals)} samples")
    return statistics.median(vals), statistics.stdev(vals), len(vals)


def stages_by_pair(series_fit):
    by = {}
    for s in series_fit["stages"]:
        by.setdefault(s["series_key"], []).append(s)
    for v in by.values():
        v.sort(key=lambda s: DAYS[s["stage"]])
    return dict(sorted(by.items()))


def analyse(stages, fluid_us_cm, source, fluid_std_us_cm):
    """Budget, fluid-only and D_eff-held fit for one pair with per-stage fluid."""
    args = dict(
        column="pair", stage_labels=[s["stage"] for s in stages],
        stage_time_days=[DAYS[s["stage"]] for s in stages],
        observed_tau_s=[s["tau_s"] for s in stages], observed_tau_s_std=[s["tau_s_std"] for s in stages],
        tau_identifiable=[s["tau_is_identifiable"] for s in stages],
        sigma_real_us_cm=[s["sigma_real_level"] for s in stages],
        observed_chargeability=[s["chargeability"] for s in stages],
        observed_chargeability_std=[s["chargeability_std"] for s in stages],
        stage_fluid_conductivity_us_cm=fluid_us_cm, stage_fluid_source=source)
    tl = build_observation_timeline(**args)
    pts = [p for p in tl.points if p.fluid_conductivity_s_m and p.observed_chargeability]
    budget = confounder_budget(
        labels=[p.label for p in pts], fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in pts],
        observed_chargeability=[p.observed_chargeability for p in pts],
        observed_chargeability_std=[p.observed_chargeability_std for p in pts])
    # Anchor the fluid-only prediction on the first stage whose m is well determined.
    ref = next(i for i, p in enumerate(pts)
               if p.observed_chargeability_std and p.observed_chargeability_std / p.observed_chargeability < MIN_REL_M_ERROR)
    fluid = fluid_only_chargeability(
        labels=[p.label for p in pts], fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in pts],
        ionic_strength_mol_l=[p.ionic_strength_mol_l for p in pts],
        observed_chargeability=[p.observed_chargeability for p in pts],
        observed_chargeability_std=[p.observed_chargeability_std for p in pts],
        mean_pore_radius_m=20e-6, reference_index=ref,
        fluid_conductivity_std_sm=[fluid_std_us_cm[p.label] * 1e-4 for p in pts])
    fit = fit_forward_to_stages(**args, hold_surface_diffusivity=True)
    exponent = {name: fitted_exponent(pts, ref, calib, fluid_std_us_cm) for name, calib in CALIBRATIONS.items()}
    return {"n_stages_with_fluid": len(pts), "budget": budget.model_dump(),
            "fluid_only": fluid.model_dump(), "fit": fit.model_dump(), "exponent": exponent}


# The injection is the calibration: salinity rises ~20x within a week, before the
# report's slow apatite precipitation has had time to act. Day 12 is added as a
# sensitivity case -- if precipitation had started by then, b would move.
CALIBRATIONS = {"pre+day7": ["pre", "day7"], "pre+day7+day12": ["pre", "day7", "day12"]}


def fitted_exponent(pts, ref, calib, fluid_std_us_cm=None):
    """Fit Sigma_s ~ I^b on the calibration stages, then test every other stage."""
    common = dict(labels=[p.label for p in pts],
                  fluid_conductivity_sm=[p.fluid_conductivity_s_m for p in pts],
                  ionic_strength_mol_l=[p.ionic_strength_mol_l for p in pts],
                  observed_chargeability=[p.observed_chargeability for p in pts],
                  observed_chargeability_std=[p.observed_chargeability_std for p in pts])
    fit = fit_surface_salinity_exponent(**common, calibration_labels=calib, mean_pore_radius_m=20e-6)
    fluid = fluid_only_chargeability(**common, mean_pore_radius_m=20e-6, reference_index=ref,
                                     surface_salinity_exponent=fit.exponent,
                                     surface_salinity_exponent_std=fit.exponent_std or 0.0,
                                     exponent_calibration_labels=calib,
                                     fluid_conductivity_std_sm=None if fluid_std_us_cm is None else
                                     [fluid_std_us_cm[p.label] * 1e-4 for p in pts])
    return {"fit": fit.model_dump(), "fluid_only": fluid.model_dump()}


def _fold(v):
    """An undetermined budget has no fold-change."""
    return "-" if v is None else f"{v:.2f}"


def main() -> int:
    OUT.mkdir(exist_ok=True)
    char = json.loads((FIG / "char_data.json").read_text())
    model = json.loads((FIG / "model_data.json").read_text())
    eff = char["effluent"]["curves"]["solution_conductivity_uScm"]

    injectate = eff["values"][0]                       # first effluent sample, end of injection
    w1, w1_std, w1_n = window(eff, *FLUSH_FIRST_PV)    # pore water at the end of the static period
    w2, w2_std, w2_n = window(eff, RECORD_END_PV)      # pore water after the flush
    print(f"windows: injectate {injectate:.0f}; static-end {w1:.0f}+/-{w1_std:.0f} (n={w1_n}); "
          f"post-flush {w2:.0f}+/-{w2_std:.0f} (n={w2_n})")

    # Each stage's fluid error under the protocol: AGW for the pre-injection stage, the
    # window spreads for the static-end and post-flush stages, and for days 7/12 (time-
    # interpolated from the injectate) the static-end spread scaled by their position.
    PROTO_STD.update({"pre": AGW_STD, "day30": w1_std, "day40": w1_std, "day70": w2_std,
                      **{lbl: w1_std * DAYS[lbl] / STATIC_END_DAY for lbl in ("day7", "day12")}})

    result = {"protocol": {"agw_us_cm": [AGW_US_CM, AGW_STD], "lab_F": [LAB_F, LAB_F_STD],
                           "injectate_us_cm": injectate, "static_end_window": [w1, w1_std, w1_n],
                           "post_flush_window": [w2, w2_std, w2_n],
                           "inferred_F": model["fig5_axis"]["best"]["formation_factor"]},
              "pairs": {}}

    for key, stages in stages_by_pair(char["series_fit"]).items():
        labels = [s["stage"] for s in stages]

        # (2) protocol: fluid from the protocol windows; days 7/12 interpolated in
        # time from the injectate to the static-end window (an assumption, labelled).
        def protocol_fluid(label):
            d = DAYS[label]
            if label == "pre":
                return AGW_US_CM
            if d <= STATIC_END_DAY:
                if label in ("day30", "day40"):
                    return w1
                return injectate + (w1 - injectate) * d / STATIC_END_DAY
            return w2
        proto = [protocol_fluid(lbl) for lbl in labels]

        # (3) bulk-derived, anchored on the pre-injection stage
        bulk = fluid_from_bulk_conductivity(
            labels=labels, sigma_bulk_us_cm=[s["sigma_real_level"] for s in stages],
            reference_index=labels.index("pre"), reference_fluid_us_cm=AGW_US_CM,
            reference_fluid_std_us_cm=AGW_STD, lab_formation_factor=LAB_F,
            lab_formation_factor_std=LAB_F_STD,
            check_labels=[lbl for lbl in labels if lbl in ("day30", "day40")] + ["day70"],
            check_fluid_us_cm=[w1] * sum(lbl in ("day30", "day40") for lbl in labels) + [w2],
            check_fluid_std_us_cm=[w1_std] * sum(lbl in ("day30", "day40") for lbl in labels) + [w2_std])
        derived = [st.fluid_conductivity_us_cm for st in bulk.stages]

        inferred = model["fig6"][key]
        result["pairs"][key] = {
            "inferred": {"budget_verdict": inferred["budget"]["verdict"],
                         "surface_fold": inferred["budget"]["surface_term_fold_change"],
                         "fluid_only_verdict": inferred["fluid_only"]["verdict"],
                         "n_stages_with_fluid": len(inferred["budget"]["points"])},
            "protocol": {"fluid_us_cm": dict(zip(labels, proto)), "fluid_std_us_cm": dict(PROTO_STD),
                         **analyse(stages, proto, "protocol_effluent_windows", PROTO_STD)},
            "bulk": {"derivation": bulk.model_dump(),
                     **analyse(stages, derived, "bulk_derived_F_from_pre_stage",
                               {st.label: st.fluid_conductivity_std_us_cm for st in bulk.stages})},
        }
        b = bulk
        print(f"pair {key}: F_app {b.apparent_formation_factor:.2f}+/-{b.apparent_formation_factor_std:.2f} "
              f"(lab {LAB_F}: {b.lab_formation_factor_conflict_sigma:+.1f} sigma); checks "
              + "; ".join(f"{c.label} {c.ratio:.2f}x ({c.residual_sigma:+.1f}s)" for c in b.checks))

    # Robustness of the protocol version to its own uncertain inputs: the AGW
    # value and each effluent window taken at -1, 0, +1 of its spread. 27 runs per
    # pair through the budget and the fluid-only prediction (the fit is skipped).
    from collections import Counter
    import itertools
    for key, stages in stages_by_pair(char["series_fit"]).items():
        labels = [s["stage"] for s in stages]
        counts = {"budget": Counter(), "fluid_only": Counter(), "fluid_only_fitted_b": Counter(),
                  "fitted_b": []}
        for agw, a1, a2 in itertools.product((AGW_US_CM - AGW_STD, AGW_US_CM, AGW_US_CM + AGW_STD),
                                             (w1 - w1_std, w1, w1 + w1_std), (w2 - w2_std, w2, w2 + w2_std)):
            def f(label):
                d = DAYS[label]
                if label == "pre":
                    return agw
                if label in ("day30", "day40"):
                    return a1
                if d <= STATIC_END_DAY:
                    return injectate + (a1 - injectate) * d / STATIC_END_DAY
                return a2
            pts_fluid = [f(lbl) for lbl in labels]
            from tools.inverse import fluid_state_from_conductivity as fs
            states = [fs(v) for v in pts_fluid]
            ok = [i for i, s_ in enumerate(stages) if s_["chargeability"]]
            budget = confounder_budget(
                labels=[labels[i] for i in ok], fluid_conductivity_sm=[states[i].fluid_conductivity_s_m for i in ok],
                observed_chargeability=[stages[i]["chargeability"] for i in ok],
                observed_chargeability_std=[stages[i]["chargeability_std"] for i in ok])
            ref = next(j for j, i in enumerate(ok) if stages[i]["chargeability_std"]
                       and stages[i]["chargeability_std"] / stages[i]["chargeability"] < MIN_REL_M_ERROR)
            fluid = fluid_only_chargeability(
                labels=[labels[i] for i in ok], fluid_conductivity_sm=[states[i].fluid_conductivity_s_m for i in ok],
                ionic_strength_mol_l=[states[i].ionic_strength_mol_l for i in ok],
                observed_chargeability=[stages[i]["chargeability"] for i in ok],
                observed_chargeability_std=[stages[i]["chargeability_std"] for i in ok],
                mean_pore_radius_m=20e-6, reference_index=ref,
                fluid_conductivity_std_sm=[PROTO_STD[labels[i]] * 1e-4 for i in ok])
            counts["budget"][budget.verdict] += 1
            counts["fluid_only"][fluid.verdict] += 1

            class _P:   # the shape fitted_exponent reads
                pass
            pts = []
            for i in ok:
                q = _P()
                q.label, q.fluid_conductivity_s_m = labels[i], states[i].fluid_conductivity_s_m
                q.ionic_strength_mol_l = states[i].ionic_strength_mol_l
                q.observed_chargeability, q.observed_chargeability_std = (
                    stages[i]["chargeability"], stages[i]["chargeability_std"])
                pts.append(q)
            fe = fitted_exponent(pts, ref, CALIBRATIONS["pre+day7"], PROTO_STD)
            counts["fluid_only_fitted_b"][fe["fluid_only"]["verdict"]] += 1
            counts["fitted_b"].append(round(fe["fit"]["exponent"], 3))
        bs = sorted(counts.pop("fitted_b"))
        result["pairs"][key]["protocol"]["robustness_27"] = {k: dict(v) for k, v in counts.items()}
        result["pairs"][key]["protocol"]["robustness_27"]["fitted_b_min_max"] = [bs[0], bs[-1]]
        print(f"pair {key} robustness (27 input combinations): budget {dict(counts['budget'])}; "
              f"fluid-only {dict(counts['fluid_only'])}; fitted-b verdict "
              f"{dict(counts['fluid_only_fitted_b'])}, b {bs[0]}..{bs[-1]}")

    # Pairs sharing a sediment share its Sigma_s(I). Pool b over the pairs whose
    # pre-injection m is well determined, and apply it to every pair -- the only
    # way to test a pair whose own baseline cannot calibrate b.
    from tools.fluid_correction import pool_surface_salinity_exponent
    from tools.inverse import fluid_state_from_conductivity
    fits = {k: r["protocol"]["exponent"]["pre+day7"]["fit"] for k, r in result["pairs"].items()}
    pooled = pool_surface_salinity_exponent(labels=list(fits), exponents=[f["exponent"] for f in fits.values()],
                                            exponent_std=[f["exponent_std"] for f in fits.values()])
    b_pool, b_pool_std = pooled.exponent, pooled.exponent_std
    result["pooled_exponent"] = {"b": b_pool, "b_std": b_pool_std, "n_pairs": len(pooled.used_labels),
                                 "tool": pooled.model_dump()}
    print(f"\npooled exponent over {len(pooled.used_labels)} pair(s): b = {b_pool:.3f} +/- {b_pool_std:.3f} "
          f"(left out: {pooled.excluded_labels})")
    for key, stages in stages_by_pair(char["series_fit"]).items():
        labels = [s_["stage"] for s_ in stages]
        for v in ("protocol", "bulk"):
            fl = (result["pairs"][key]["protocol"]["fluid_us_cm"] if v == "protocol" else
                  {x["label"]: x["fluid_conductivity_us_cm"] for x in result["pairs"][key]["bulk"]["derivation"]["stages"]})
            fe_std = (PROTO_STD if v == "protocol" else
                      {x["label"]: x["fluid_conductivity_std_us_cm"]
                       for x in result["pairs"][key]["bulk"]["derivation"]["stages"]})
            sts = [fluid_state_from_conductivity(fl[lbl]) for lbl in labels]
            ref = next(i for i, s_ in enumerate(stages) if s_["chargeability_std"]
                       and s_["chargeability_std"] / s_["chargeability"] < MIN_REL_M_ERROR)
            out = fluid_only_chargeability(
                labels=labels, fluid_conductivity_sm=[x.fluid_conductivity_s_m for x in sts],
                ionic_strength_mol_l=[x.ionic_strength_mol_l for x in sts],
                observed_chargeability=[s_["chargeability"] for s_ in stages],
                observed_chargeability_std=[s_["chargeability_std"] for s_ in stages],
                mean_pore_radius_m=20e-6, reference_index=ref,
                surface_salinity_exponent=b_pool, surface_salinity_exponent_std=b_pool_std,
                fluid_conductivity_std_sm=[fe_std[lbl] * 1e-4 for lbl in labels])
            result["pairs"][key][v]["fluid_only_pooled_b"] = out.model_dump()
            print(f"  pair {key} {v:8s} pooled b -> {out.verdict}: " + "; ".join(
                f"{q.label} {q.residual_sigma_fitted:+.1f}s" for q in out.points if q.residual_sigma_fitted is not None))

    # Robustness of the pooled-b verdict to the protocol's uncertain inputs (the
    # same 27 combinations as above), so pair 1 is judged with an exponent it can use.
    import itertools
    from collections import Counter
    for key, stages in stages_by_pair(char["series_fit"]).items():
        labels = [s_["stage"] for s_ in stages]
        ref = next(i for i, s_ in enumerate(stages) if s_["chargeability_std"]
                   and s_["chargeability_std"] / s_["chargeability"] < MIN_REL_M_ERROR)
        counts = Counter()
        for agw, a1, a2 in itertools.product((AGW_US_CM - AGW_STD, AGW_US_CM, AGW_US_CM + AGW_STD),
                                             (w1 - w1_std, w1, w1 + w1_std), (w2 - w2_std, w2, w2 + w2_std)):
            def f(label):
                d = DAYS[label]
                if label == "pre":
                    return agw
                if label in ("day30", "day40"):
                    return a1
                if d <= STATIC_END_DAY:
                    return injectate + (a1 - injectate) * d / STATIC_END_DAY
                return a2
            sts = [fluid_state_from_conductivity(f(lbl)) for lbl in labels]
            out = fluid_only_chargeability(
                labels=labels, fluid_conductivity_sm=[x.fluid_conductivity_s_m for x in sts],
                ionic_strength_mol_l=[x.ionic_strength_mol_l for x in sts],
                observed_chargeability=[s_["chargeability"] for s_ in stages],
                observed_chargeability_std=[s_["chargeability_std"] for s_ in stages],
                mean_pore_radius_m=20e-6, reference_index=ref,
                surface_salinity_exponent=b_pool, surface_salinity_exponent_std=b_pool_std,
                fluid_conductivity_std_sm=[PROTO_STD[lbl] * 1e-4 for lbl in labels])
            counts[out.verdict] += 1
        result["pairs"][key]["protocol"]["robustness_27"]["fluid_only_pooled_b"] = dict(counts)
        print(f"  pair {key} pooled-b robustness (27): {dict(counts)}")

    print("\nfitted surface-salinity exponent:")
    for key, r in result["pairs"].items():
        for v in ("protocol", "bulk"):
            for cname, e in r[v]["exponent"].items():
                f, fo = e["fit"], e["fluid_only"]
                tested = "; ".join(f"{p['label']} {p['residual_sigma_fitted']:+.1f}s" for p in fo["points"]
                                   if p["residual_sigma_fitted"] is not None)
                print(f"  pair {key} {v:8s} [{cname}]: b = {f['exponent']:.2f} +/- "
                      f"{(f['exponent_std'] or float('nan')):.2f} (vs 0: {f['sigma_from_constant']}, vs 0.5: "
                      f"{f['sigma_from_sqrt']}) -> {fo['verdict']}: {tested}")
    (OUT / "evaluation.json").write_text(json.dumps(result, indent=1, default=str))

    lines = ["# Apatite column: inferred mapping against the documented protocol", "",
             f"Inferred F (constant-flow reconciliation): {result['protocol']['inferred_F']:.2f}. "
             f"Lab F (Table B.3): {LAB_F} +/- {LAB_F_STD}.", "",
             "| pair | version | stages with fluid | budget | surface x | fluid-only | fit reduced chi2 |",
             "|---|---|---|---|---|---|---|"]
    for key, r in result["pairs"].items():
        lines.append(f"| {key} | inferred | {r['inferred']['n_stages_with_fluid']} | {r['inferred']['budget_verdict']} | "
                     f"{_fold(r['inferred']['surface_fold'])} | {r['inferred']['fluid_only_verdict']} | - |")
        for v in ("protocol", "bulk"):
            x = r[v]
            lines.append(f"| {key} | {v} | {x['n_stages_with_fluid']} | {x['budget']['verdict']} | "
                         f"{_fold(x['budget']['surface_term_fold_change'])} | {x['fluid_only']['verdict']} | "
                         f"{x['fit']['reduced_chi_square'] if x['fit']['reduced_chi_square'] is None else round(x['fit']['reduced_chi_square'], 1)} |")
    (OUT / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
