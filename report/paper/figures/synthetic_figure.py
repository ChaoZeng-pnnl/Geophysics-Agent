#!/usr/bin/env python3
"""Verification on a synthetic column with known truth (report/synthetic).

(a) one scenario walked through the chain: true m, fitted m, the fluid-alone
    prediction, and where the surface really changed;
(b) the verdict for every scenario and spectral variant, before and after the two
    fixes, with flagged-b cases marked;
(c) how well m is recovered as an unmodelled high-frequency term grows.

Run with the Modeling-tool venv (matplotlib). Reads report/synthetic/out.
"""
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from plot_figures import BLUE, FULL_W, GRID, INK, INK2, MUTED, ORANGE, plt, save, tag, write_csv  # noqa: E402

SYN = HERE.parents[1] / "synthetic" / "out"
SCEN = ["A_fluid_only", "B_surface_only", "C_both", "D_null_noisy"]
SCEN_LABEL = {"A_fluid_only": "A  fluid only", "B_surface_only": "B  surface only",
              "C_both": "C  both", "D_null_noisy": "D  nothing, noisy"}
GREEN = "#1baf7a"


def main() -> int:
    truth = json.loads((SYN / "truth.json").read_text())
    after = json.loads((SYN / "evaluation.json").read_text())
    before = json.loads((SYN / "evaluation_before_fixes.json").read_text())
    fits = json.loads((SYN / "fits.json").read_text())
    levels = truth["design"]["hf_levels_of_reference_main"]

    fig = plt.figure(figsize=(FULL_W, 5.4))
    gs = fig.add_gridspec(2, 2, hspace=0.6, wspace=0.35, height_ratios=[1, 1])
    a = fig.add_subplot(gs[0, 0])
    b = fig.add_subplot(gs[0, 1])
    c = fig.add_subplot(gs[1, :])

    # (a) scenario C, matched spectra, after the fixes
    sc = "C_both"
    stages = truth["scenarios"][sc]["stages"]
    res = after["variants"]["matched"]["scenarios"][sc]["stages"]
    days = [s["day"] for s in stages]
    rows = []
    for s in stages:
        if s["surface_changed"]:
            a.axvspan(s["day"] - 2.5, s["day"] + 2.5, color=GRID, lw=0)
    a.plot(days, [s["m_true"] for s in stages], "-", color=INK2, lw=1.2, label="true m")
    fr = {(f["stage"]): f for f in fits if f["scenario"] == sc and f["variant"] == "matched" and f["replicate"] == 0}
    a.errorbar(days, [fr[s["stage"]]["m"] for s in stages], yerr=[fr[s["stage"]]["m_std"] for s in stages],
               fmt="o", color=BLUE, ms=4.5, capsize=1.5, label="fitted m (tool)")
    for r, s in zip(res, stages):
        if r["detected"]:
            a.text(s["day"], fr[s["stage"]]["m"] + 0.004, "✓" if s["surface_changed"] else "✗",
                   ha="center", fontsize=8, color=INK)
        rows.append([s["stage"], s["day"], s["m_true"], fr[s["stage"]]["m"], fr[s["stage"]]["m_std"],
                     r["residual_sigma"], s["surface_changed"], r["detected"]])
    a.plot([], [], "s", color=GRID, ms=7, label="surface really changed")
    a.set_xlabel("Day")
    a.set_ylabel("Seigel chargeability m")
    a.set_title("C: salinity pulse, then a surface rise", loc="left")
    a.set_ylim(0.005, 0.064)
    a.legend(loc="lower right", fontsize=6.0)
    a.text(0.02, 0.95, "✓ change found by the fluid-only test", transform=a.transAxes, fontsize=6.0, color=INK2,
           va="top")
    tag(a, "a")
    write_csv("figsyn_a_walkthrough", ["stage", "day", "m_true", "m_fit", "m_fit_std", "residual_sigma",
                                       "surface_changed", "change_claimed"], rows)

    # (c) m recovery against the high-frequency term
    rows = []
    true = {(k, s["stage"]): s["m_true"] for k, v in truth["scenarios"].items() for s in v["stages"]}
    xs = list(levels)
    for i, v in enumerate(xs):
        r = [f["m"] / true[(f["scenario"], f["stage"])] for f in fits if f["variant"] == v]
        two = sum(f.get("n_terms", 1) == 2 for f in fits if f["variant"] == v) / len(r)
        q = statistics.quantiles(r, n=20)
        b.plot([i, i], [q[0], q[-1]], color=BLUE, lw=2.2, solid_capstyle="round")
        b.plot(i, statistics.median(r), "o", color=BLUE, ms=6, mec="white", mew=1)
        b.text(i, q[-1] * 1.06, f"{two:.0%} two-term", ha="center", fontsize=6.0, color=INK2)
        rows.append([v, levels[v], statistics.median(r), q[0], q[-1], two])
    b.axhline(1, color=INK2, lw=0.9, ls="--")
    b.set_yscale("log")
    b.set_ylim(0.5, 12)
    b.set_yticks([0.5, 1, 2, 5, 10], ["0.5", "1", "2", "5", "10"])
    b.set_xticks(range(len(xs)), [f"{levels[v]:g}×" for v in xs])
    b.set_xlabel("Unmodelled term above the band (× main relaxation)")
    b.set_ylabel("fitted m / true m")
    b.set_title("m is exact for the shape it assumes", loc="left")
    tag(b, "b")
    write_csv("figsyn_b_m_recovery", ["variant", "hf_level", "median_ratio", "p5", "p95", "two_term_fraction"], rows)

    # (c) verdict grid, before and after
    rows = []
    cell = {"right": GREEN, "wrong": ORANGE, "flagged": "#d3d1cb"}
    for bi, (name, ev) in enumerate((("before the fixes", before), ("after", after))):
        x0 = bi * (len(xs) + 1.2)
        for vi, v in enumerate(xs):
            vv = ev["variants"][v]
            flagged = bi == 1 and vv["b"].get("flagged_implausible")
            for si, s_ in enumerate(SCEN):
                r = vv["scenarios"][s_]
                state = "flagged" if flagged else ("right" if r["verdict_right"] else "wrong")
                c.add_patch(plt.Rectangle((x0 + vi, si), 0.94, 0.9, color=cell[state], lw=0))
                mark = {"right": "✓", "wrong": "✗", "flagged": "?"}[state]
                c.text(x0 + vi + 0.47, si + 0.45, mark, ha="center", va="center", fontsize=9,
                       color="white" if state != "flagged" else INK)
                rows.append([name, v, s_, state, r["verdict"]])
            c.text(x0 + vi + 0.47, -0.25, f"{levels[v]:g}×", ha="center", fontsize=6.5, color=INK2)
        c.text(x0 + len(xs) / 2, -0.75, name, ha="center", fontsize=8, fontweight="bold", color=INK)
    c.set_xlim(-0.2, 2 * len(xs) + 1.3)
    c.set_ylim(len(SCEN) + 0.1, -1.0)
    c.set_yticks([i + 0.45 for i in range(len(SCEN))], [SCEN_LABEL[s] for s in SCEN])
    c.set_xticks([])
    for sp in ("left", "bottom"):
        c.spines[sp].set_visible(False)
    c.grid(False)
    c.tick_params(axis="y", length=0)
    c.set_title("Verdict against the truth, by unmodelled high-frequency term", loc="left", pad=4)
    from matplotlib.patches import Patch
    c.legend(handles=[Patch(color=GREEN, label="right"), Patch(color=ORANGE, label="wrong"),
                      Patch(color="#d3d1cb", label="b outside 0–0.5: flagged, verdict withheld")],
             loc="upper center", bbox_to_anchor=(0.5, -0.04), ncol=3, fontsize=6.5)
    tag(c, "c")
    write_csv("figsyn_c_verdicts", ["when", "variant", "scenario", "state", "verdict"], rows)

    save(fig, "fig_synthetic_verification")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
