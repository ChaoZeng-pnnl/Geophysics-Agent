#!/usr/bin/env python3
"""Draw figures 6-11 (results) from out/char_data.json, out/model_data.json and the two
column evaluations (report/apatite_protocol, report/pnnl_smi).

Every panel's plotted values are also written to out/csv/figN_panel.csv, so a
reader can check any point. Nothing is computed here beyond unit conversion and
percentiles of already-computed tool outputs.

Colour: the reference palette's first three categorical slots, which validate
all-pairs for colour-vision deficiency in light mode. A pair keeps its colour in
every figure.
"""
import csv
import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import numpy as np  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
CSV = OUT / "csv"

BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#8c8b87", "#e6e5e1"
PAIR_COLOR = {"1": BLUE, "2": ORANGE, "3": AQUA}
DAYS = {"pre": 0.0, "day7": 7.0, "day12": 12.0, "day30": 30.0, "day40": 40.0, "day70": 70.0}
FULL_W = 7.2   # journal double-column width, inches

plt.rcParams.update({
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8.5, "legend.fontsize": 7,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.edgecolor": MUTED,
    "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 1.4,
    "lines.markersize": 5, "legend.frameon": False, "savefig.dpi": 300,
    "font.family": "DejaVu Sans",
})


def write_csv(name, header, rows):
    CSV.mkdir(parents=True, exist_ok=True)
    with open(CSV / f"{name}.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def tag(ax, letter):
    ax.text(-0.14, 1.04, letter, transform=ax.transAxes, fontsize=9, fontweight="bold",
            va="bottom", ha="left", color=INK)


def save(fig, name):
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight")
    plt.close(fig)
    print(f"  {name}")


def stages_by_pair(series_fit):
    by = {}
    for s in series_fit["stages"]:
        by.setdefault(s["series_key"], []).append(s)
    for v in by.values():
        v.sort(key=lambda s: DAYS[s["stage"]])
    return dict(sorted(by.items()))


# ---------------------------------------------------------------------------
def figure6(char, model):
    fig, axes = plt.subplots(2, 2, figsize=(FULL_W, 5.2))
    (a, b), (c, d) = axes

    # (a) a resolved spectrum against one whose peak lies outside the band
    spectra = {(s["series_key"], s["stage"]): s for s in char["spectra"]}
    rows = []
    for (key, stage), color in ((("1", "day7"), BLUE), (("2", "day40"), ORANGE)):
        s = spectra[(key, stage)]
        label = (f"pair {key}, {stage.replace('day', 'day ')}: τ "
                 f"{'resolved' if s['tau_is_identifiable'] else 'not resolved'}"
                 f"{', two relaxations' if s.get('n_terms') == 2 else ''}")
        a.plot(s["frequency_hz"], s["sigma_imag"], "o", color=color, ms=3.5, label=label)
        a.plot(s["curve_frequency_hz"], s["curve_sigma_imag"], "-", color=color, lw=1.1)
        if s.get("n_terms") == 2:      # the main relaxation alone: the part that carries m
            a.plot(s["curve_frequency_hz"], s["curve_main_sigma_imag"], "--", color=color, lw=0.9)
        a.axvline(s["peak_frequency_hz"], color=color, lw=0.8, ls=":")
        rows += [[key, stage, f, v] for f, v in zip(s["frequency_hz"], s["sigma_imag"])]
        band = s["band_hz"]
    a.axvspan(1e-4, band[0], color=GRID, alpha=0.6, lw=0)
    a.axvspan(band[1], 1e6, color=GRID, alpha=0.6, lw=0)
    a.set_xscale("log")
    a.set_xlim(band[0] / 3, band[1] * 30)
    a.set_xlabel("Frequency (Hz)")
    a.set_ylabel("σ″ (µS/cm)")
    a.set_title("Is the relaxation resolved?", loc="left")
    lo, hi = a.get_ylim()
    a.set_ylim(lo, hi + (hi - lo) * 0.35)        # headroom for the legend
    a.plot([], [], "-", color=INK2, lw=1.1, label="fit (all terms)")
    a.plot([], [], "--", color=INK2, lw=0.9, label="main relaxation (carries m)")
    a.legend(loc="upper left", fontsize=6.5)
    a.text(0.985, 0.03, "outside\nmeasured\nband", transform=a.transAxes, fontsize=6.3,
           color=INK2, ha="right", va="bottom")
    tag(a, "a")
    write_csv("fig6a_spectra", ["pair", "stage", "frequency_hz", "sigma_imag_uScm"], rows)

    # (b) sigma''_peak / sigma' against Seigel m, as a function of c
    rows = []
    for st in char["series_fit"]["stages"]:
        if st["chargeability"] and st["peak_loss_ratio"]:
            ratio = st["chargeability"] / st["peak_loss_ratio"]
            b.plot(st["c"], ratio, "o", color=PAIR_COLOR[st["series_key"]],
                   mfc=PAIR_COLOR[st["series_key"]] if st["tau_is_identifiable"] else "white", mew=1.1)
            rows.append([st["series_key"], st["stage"], st["c"], st["chargeability"],
                         st["peak_loss_ratio"], ratio, st["tau_is_identifiable"]])
    cs = np.linspace(0.04, 1.0, 200)
    b.plot(cs, 2 / np.tan(cs * np.pi / 4), color=MUTED, lw=1.0, label="Cole-Cole, small m: 2 / tan(cπ/4)")
    b.set_yscale("log")
    b.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    b.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    b.set_yticks([2, 5, 10, 20, 50])
    b.set_xlabel("Cole-Cole width exponent c")
    b.set_ylabel("Seigel m  /  (σ″peak / σ′)")
    b.set_title("σ″peak/σ′ is not chargeability", loc="left")
    for k, col in PAIR_COLOR.items():
        b.plot([], [], "o", color=col, label=f"pair {k}")
    b.plot([], [], "o", color=INK2, mfc="white", label="τ not resolved")
    b.legend(loc="upper right", fontsize=6.5)
    tag(b, "b")
    write_csv("fig6b_chargeability_definitions",
              ["pair", "stage", "c", "seigel_m", "peak_loss_ratio", "ratio", "tau_resolved"], rows)

    # (c) between-run scatter against the single-fit error
    rows = []
    labels = {"tau_s": "τ", "chargeability": "m", "c": "c"}
    xs = np.arange(3)
    for offset, (column, color, name) in zip((-0.12, 0.12), (("col32_1mMNaCl", BLUE, "col32, 1 mM NaCl"),
                                                             ("col11_10mMNaCl", ORANGE, "col11, 10 mM NaCl"))):
        vals = [char["reproducibility"][column][p]["inflation_factor"] for p in labels]
        c.plot(xs + offset, vals, "o", color=color, label=name, ms=6)
        for p, v in zip(labels, vals):
            rows.append([column, p, char["reproducibility"][column][p]["between_run_std"],
                         char["reproducibility"][column][p]["median_within_fit_std"], v])
    c.axhline(1, color=MUTED, lw=0.9, ls="--")
    c.text(2.35, 1.12, "equal", fontsize=6.5, color=INK2)
    c.set_xticks(xs, [labels[p] for p in labels])
    c.set_yscale("log")
    c.set_xlim(-0.5, 2.7)
    c.set_ylabel("Between-run / single-fit error")
    c.set_title("Single-fit error understates repeatability", loc="left")
    c.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    c.set_yticks([1, 2, 5, 10, 20])
    c.legend(loc="upper left", fontsize=6.5)
    tag(c, "c")
    write_csv("fig6c_reproducibility",
              ["column", "parameter", "between_run_std", "median_within_fit_std", "inflation"], rows)

    # (d) population-mean tau against the spectrum's tau
    t = model["fig3_tau"]
    spread = [r["spread"] for r in t]
    ratio = [r["tau_mean_s"] / r["tau_peak_s"] for r in t]
    d.plot(spread, ratio, color=BLUE)
    d.axvline(0.3, color=MUTED, lw=0.9, ls="--")
    d.text(0.32, max(ratio) * 0.6, "spread assumed\nin calibration", fontsize=6.5, color=INK2)
    d.set_xscale("log")
    d.set_yscale("log")
    d.set_xlabel("Pore-size spread (std / mean radius)")
    d.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    d.set_ylabel(r"$\tau_{\rm mean}\,/\,\tau_{\rm peak}$")
    d.set_title("The population mean is not the spectrum's τ", loc="left")
    tag(d, "d")
    write_csv("fig6d_tau_definitions", ["spread", "tau_mean_s", "tau_peak_s", "c"],
              [[r["spread"], r["tau_mean_s"], r["tau_peak_s"], r["c"]] for r in t])

    fig.tight_layout(h_pad=2.2, w_pad=2.5)
    save(fig, "fig6_trustworthy_observables")


# ---------------------------------------------------------------------------
def figure7(char, model):
    f4 = model["fig4"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL_W, 2.9), gridspec_kw={"width_ratios": [1.15, 1]})

    conditions = ["generic defaults", "radius only", "full calibration"]
    rows = []
    for col_i, (column, name) in enumerate((("col32_1mMNaCl", "col32"), ("col11_10mMNaCl", "col11"))):
        for p_i, (param, color, marker) in enumerate((("tau_s", BLUE, "o"), ("chargeability", ORANGE, "s"))):
            ys = [f4[column]["residual_sigma"][cnd][param] for cnd in conditions]
            xs = np.arange(3) + (col_i * 2 + p_i - 1.5) * 0.12
            a.plot(xs, ys, marker, color=color, mfc=color if col_i == 0 else "white", mew=1.1, ls="none")
            rows += [[column, cnd, param, y] for cnd, y in zip(conditions, ys)]
    a.axhspan(-2, 2, color=GRID, lw=0)
    a.axhline(0, color=MUTED, lw=0.8)
    a.set_yscale("symlog", linthresh=2)
    a.set_yticks([-10, -2, 0, 2, 10, 100])
    a.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    a.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    a.set_ylim(-25, 400)
    a.set_xticks(range(3), conditions)
    a.set_ylabel("Residual (between-run σ)")
    a.set_title("Forward model against the NaCl controls", loc="left")
    a.plot([], [], "o", color=BLUE, label="τ")
    a.plot([], [], "s", color=ORANGE, label="m")
    a.plot([], [], "o", color=INK2, label="col32 (filled)")
    a.plot([], [], "o", color=INK2, mfc="white", label="col11 (open)")
    a.legend(loc="upper right", fontsize=6.5, ncol=2)
    a.text(-0.42, 1.2, "±2σ", fontsize=6.5, color=INK2, va="center")
    tag(a, "a")
    write_csv("fig7a_calibration_residuals", ["column", "condition", "parameter", "residual_sigma"], rows)

    rows = []
    for column, color, name in (("col32_1mMNaCl", BLUE, "col32"), ("col11_10mMNaCl", ORANGE, "col11")):
        w = f4[column]["c_vs_spread"]
        b.plot([r["spread"] for r in w], [r["c"] for r in w], color=color, label=f"model, {name} calibration")
        mc, ms = f4[column]["measured_c"], f4[column]["measured_c_std"]
        b.axhspan(mc - ms, mc + ms, color=color, alpha=0.18, lw=0)
        b.text(0.055, mc + ms + 0.01, f"measured c, {name}", fontsize=6.5, color=INK2)
        rows += [[column, r["spread"], r["c"], mc, ms] for r in w]
    apatite_c = [s["c"] for s in char["series_fit"]["stages"]]
    b.axhspan(min(apatite_c), max(apatite_c), color=MUTED, alpha=0.25, lw=0)
    b.text(0.055, max(apatite_c) + 0.01, "measured c, apatite column", fontsize=6.5, color=INK2)
    b.axvline(0.3, color=MUTED, lw=0.9, ls="--")
    b.set_xscale("log")
    b.set_ylim(0, 1.05)
    b.set_xlabel("Pore-size spread (std / mean radius)")
    b.set_ylabel("Cole-Cole c")
    b.set_title("The model cannot make spectra this broad", loc="left")
    b.legend(loc="upper right", fontsize=6.5)
    tag(b, "b")
    write_csv("fig7b_width_floor", ["column", "spread", "model_c", "measured_c", "measured_c_std"], rows)

    fig.tight_layout(w_pad=2.5)
    save(fig, "fig7_calibration_controls")


# ---------------------------------------------------------------------------
STAGE_DAY = {"pre": -6.0, "day7": 7.0, "day12": 12.0, "day30": 30.0, "day40": 40.0, "day70": 70.0}
LIGHT, MID, DARK = "#d3d1cb", "#8c8b87", "#3d3c3a"


def _log_plain(ax, ticks):
    ax.set_yticks(ticks)
    ax.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())


def figure8(char, model, ev):
    """The apatite column on its documented protocol."""
    proto = ev["protocol"]
    fig = plt.figure(figsize=(FULL_W, 6.0))
    gs = fig.add_gridspec(2, 6, hspace=0.45, wspace=1.5, height_ratios=[1.15, 1])
    a = fig.add_subplot(gs[0, :4])
    b = fig.add_subplot(gs[0, 4:])
    c = fig.add_subplot(gs[1, :2])
    d = fig.add_subplot(gs[1, 2:4])
    e = fig.add_subplot(gs[1, 4:])

    # (a) schedule and the fluid each version assigns
    a.axvspan(-2, 0, color=MID, alpha=0.35, lw=0)
    a.axvspan(0, 40, color=GRID, alpha=0.9, lw=0)
    a.axvline(40, color=MUTED, lw=0.9, ls="--")
    a.text(-1, 1.02, "inject", transform=a.get_xaxis_transform(), fontsize=6.2, color=INK2, ha="center")
    a.text(20, 1.02, "static, no flow (~6 weeks)", transform=a.get_xaxis_transform(), fontsize=6.2,
           color=INK2, ha="center")
    a.text(55, 1.02, "AGW flush, then post-flush", transform=a.get_xaxis_transform(), fontsize=6.2,
           color=INK2, ha="center")
    rows = []
    anchors = [(STAGE_DAY["pre"], *proto["agw_us_cm"], "AGW (pre-injection water)"),
               (0.0, proto["injectate_us_cm"], 0.0, "injectate (first effluent)"),
               (40.0, *proto["static_end_window"][:2], "first flush pore volume"),
               (70.0, *proto["post_flush_window"][:2], "end of effluent record")]
    for x, v, sd, name in anchors:
        a.errorbar(x, v, yerr=sd or None, fmt="s", color=INK, mfc="white", mew=1.2, ms=6, capsize=2.5, zorder=4)
        rows.append(["anchor", name, x, v, sd])
    a.text(STAGE_DAY["pre"], proto["agw_us_cm"][0] * 0.5, "AGW", fontsize=6.2, color=INK2, ha="center")
    a.text(0, proto["injectate_us_cm"] * 1.45, "injectate", fontsize=6.2, color=INK2, ha="center")
    a.text(42, proto["static_end_window"][0] * 0.62, "first flush PV", fontsize=6.2, color=INK2)
    a.text(68.5, proto["post_flush_window"][0] * 0.72, "record end", fontsize=6.2, color=INK2, ha="right")
    for i, (key, r) in enumerate(ev["pairs"].items()):
        col, dx = PAIR_COLOR[key], (i - 1) * 1.6
        for st in r["bulk"]["derivation"]["stages"]:
            x = STAGE_DAY[st["label"]] + dx
            a.errorbar(x, st["fluid_conductivity_us_cm"], yerr=st["fluid_conductivity_std_us_cm"], fmt="o",
                       color=col, ms=4, capsize=1.5, lw=0.9)
            rows.append([f"pair{key}", f"bulk-derived {st['label']}", x, st["fluid_conductivity_us_cm"],
                         st["fluid_conductivity_std_us_cm"]])
        for pt in model["fig6"][key]["budget"]["points"]:
            x = STAGE_DAY[pt["label"]] + dx
            a.plot(x, pt["fluid_conductivity_s_m"] * 1e4, "x", color=col, ms=6, mew=1.4)
            rows.append([f"pair{key}", f"inferred mapping {pt['label']}", x, pt["fluid_conductivity_s_m"] * 1e4, ""])
    a.set_yscale("log")
    _log_plain(a, [100, 300, 1000, 3000, 10000])
    a.set_ylim(60, 60000)
    _log_plain(a, [100, 300, 1000, 3000, 10000])
    a.set_xlim(-9, 76)
    a.set_xticks([-6, 0, 7, 12, 30, 40, 70], ["pre", "0", "7", "12", "30", "40", "70"])
    a.set_xlabel("Day")
    a.set_ylabel("Pore-fluid conductivity (µS/cm)")
    from matplotlib.lines import Line2D
    a.legend(handles=[
        Line2D([], [], marker="s", color=INK, mfc="white", ls="none", label="independent anchor (protocol)"),
        Line2D([], [], marker="o", color=INK2, ls="none", label="bulk-derived, F fixed at pre"),
        Line2D([], [], marker="x", color=INK2, ls="none", mew=1.4, label="old constant-flow mapping"),
        *[Line2D([], [], marker="o", color=PAIR_COLOR[k], ls="none", label=f"pair {k}") for k in ("1", "2", "3")],
    ], loc="upper right", fontsize=5.8, ncol=2, borderaxespad=0.2)
    tag(a, "a")
    write_csv("fig8a_fluid_by_version", ["series", "item", "day", "fluid_us_cm", "std"], rows)

    # (b) apparent formation factor
    rows = []
    for i, (key, r) in enumerate(ev["pairs"].items()):
        dv = r["bulk"]["derivation"]
        b.errorbar(i, dv["apparent_formation_factor"], yerr=dv["apparent_formation_factor_std"], fmt="o",
                   color=PAIR_COLOR[key], ms=6, capsize=2.5)
        rows.append([key, dv["apparent_formation_factor"], dv["apparent_formation_factor_std"]])
    b.axhline(proto["inferred_F"], color=INK, lw=1.0, ls="--")
    b.text(0.5, proto["inferred_F"] * 0.97, f"inferred\n{proto['inferred_F']:.2f}", fontsize=6.2, color=INK,
           ha="center", va="top")
    lf, lsd = proto["lab_F"]
    b.axhspan(lf - lsd, lf + lsd, color=MID, alpha=0.5, lw=0)
    b.text(2.45, lf + lsd + 0.3, f"lab, 8-cm columns: {lf}", fontsize=6.2, color=INK2, ha="right")
    b.set_xticks(range(3), [f"pair {k}" for k in ev["pairs"]])
    b.set_xlim(-0.5, 2.5)
    b.set_ylim(0, 16)
    b.set_ylabel("Apparent formation factor F")
    b.set_title("Apparent F", loc="left")
    tag(b, "b")
    write_csv("fig8b_formation_factor", ["pair", "F_apparent", "std"], rows)

    # (c) bulk-derived fluid against the effluent windows
    rows = []
    for i, (key, r) in enumerate(ev["pairs"].items()):
        for chk in r["bulk"]["derivation"]["checks"]:
            x = (0 if chk["label"] in ("day30", "day40") else 1) + (i - 1) * 0.16
            c.plot(x, chk["ratio"], "o", color=PAIR_COLOR[key], ms=5.5)
            rows.append([key, chk["label"], chk["ratio"], chk["residual_sigma"]])
    c.axhline(1, color=MUTED, lw=0.9, ls="--")
    c.text(1.45, 1.04, "equal", fontsize=6.2, color=INK2, ha="right", va="bottom")
    c.set_xticks([0, 1], ["static end", "post-flush"])
    c.set_xlim(-0.5, 1.5)
    c.set_ylim(0, 3)
    c.set_ylabel("Bulk-derived / effluent")
    c.set_title("All six checks high", loc="left")
    tag(c, "c")
    write_csv("fig8c_fluid_checks", ["pair", "stage", "ratio", "residual_sigma"], rows)

    # (d, e) chargeability and resolved tau by stage
    rows = []
    for key, stages in stages_by_pair(char["series_fit"]).items():
        col = PAIR_COLOR[key]
        days = np.array([STAGE_DAY[s["stage"]] for s in stages])
        m = np.array([s["chargeability"] for s in stages])
        mstd = np.array([s["chargeability_std"] or 0 for s in stages])
        good = mstd < m
        d.errorbar(days[good], m[good], yerr=mstd[good], fmt="o-", color=col, capsize=2, lw=1.0, ms=4)
        d.plot(days[~good], m[~good], "o", color=col, mfc="white", mew=1.1, ms=4)
        res = [(STAGE_DAY[s["stage"]], s["tau_s"], s["tau_s_std"]) for s in stages if s["tau_is_identifiable"]]
        e.errorbar([q[0] for q in res], [q[1] for q in res], yerr=[q[2] for q in res], fmt="o", color=col,
                   capsize=2, ms=4)
        rows += [[key, s["stage"], s["chargeability"], s["chargeability_std"], s["tau_s"], s["tau_s_std"],
                  s["tau_is_identifiable"]] for s in stages]
    for ax in (d, e):
        ax.axvspan(0, 40, color=GRID, alpha=0.9, lw=0)
        ax.set_xticks([-6, 7, 12, 30, 40, 70], ["pre", "7", "12", "30", "40", "70"])
        ax.tick_params(axis="x", labelsize=6)
        ax.set_xlabel("Day")
        ax.set_yscale("log")
    _log_plain(d, [0.01, 0.03, 0.1, 0.3])
    d.set_ylabel("Seigel chargeability m")
    d.set_title("Chargeability", loc="left")
    d.plot([], [], "o", color=INK2, mfc="white", label="error > value")
    d.legend(loc="upper center", fontsize=6.2)
    _log_plain(e, [0.03, 0.1, 0.3, 1, 3])
    e.set_ylabel("τ (s), resolved only")
    e.set_title("Relaxation time", loc="left")
    for ax, letter in ((c, "c"), (d, "d"), (e, "e")):
        tag(ax, letter)
    write_csv("fig8de_sip_by_stage", ["pair", "stage", "seigel_m", "std", "tau_s", "tau_std", "tau_resolved"], rows)
    save(fig, "fig8_apatite_protocol")


def figure9(model, ev):
    """Fluid or surface, with the surface's salinity scaling measured."""
    fig = plt.figure(figsize=(FULL_W, 5.6))
    gs = fig.add_gridspec(2, 2, hspace=0.55, wspace=0.32, width_ratios=[1, 1.35])
    a = fig.add_subplot(gs[0, 0])
    b = fig.add_subplot(gs[0, 1])
    c = fig.add_subplot(gs[1, :])

    # (a) fitted exponent
    rows = []
    pool = ev["pooled_exponent"]
    a.axhspan(pool["b"] - pool["b_std"], pool["b"] + pool["b_std"], color=GRID, lw=0)
    a.axhline(pool["b"], color=INK2, lw=0.9)
    used = pool["tool"]["used_labels"]
    a.text(2.45, pool["b"] - pool["b_std"] - 0.04,
           f"pooled (pair{'s' if len(used) > 1 else ''} {', '.join(used)}): {pool['b']:.2f} ± {pool['b_std']:.2f}",
           fontsize=6.2, color=INK2, ha="right", va="top")
    for y, name in ((0.0, "b = 0: Σs ignores salinity"), (0.5, "b = ½: Σs ∝ √I")):
        a.axhline(y, color=INK, lw=0.9, ls="--")
        a.text(-0.45, y + 0.03, name, fontsize=6.2, color=INK)
    for i, (key, r) in enumerate(ev["pairs"].items()):
        for j, (version, mk) in enumerate((("protocol", "o"), ("bulk", "s"))):
            f = r[version]["exponent"]["pre+day7"]["fit"]
            x = i + (j - 0.5) * 0.25
            std = f["exponent_std"]
            usable = std is not None and std <= 0.2          # the pooling tool's cut
            a.errorbar(x, f["exponent"], yerr=std, fmt=mk, color=PAIR_COLOR[key], capsize=2, ms=5,
                       mfc=PAIR_COLOR[key] if usable else "white", mew=1.1, lw=1.0 if usable else 0.8)
            rows.append([key, version, f["exponent"], std])
    a.text(1.0, -0.62, "open: σ_b > 0.2, too uncertain to pool", fontsize=6.0, color=INK2,
           ha="center", va="top")
    a.set_xticks(range(3), [f"pair {k}" for k in ev["pairs"]])
    a.set_xlim(-0.5, 2.5)
    a.set_ylim(-1.05, 0.85)
    a.set_ylabel(r"$b$  in  $\Sigma_s \propto I^{\,b}$")
    a.set_title("Σs against salinity, measured", loc="left")
    from matplotlib.lines import Line2D
    a.legend(handles=[Line2D([], [], marker="o", color=INK2, ls="none", label="protocol fluid"),
                      Line2D([], [], marker="s", color=INK2, ls="none", label="bulk-derived fluid")],
             loc="lower right", fontsize=6.0)
    tag(a, "a")
    write_csv("fig9a_salinity_exponent", ["pair", "fluid_version", "b", "b_std"], rows)

    # (b) residual of every tested stage with the pooled exponent
    rows = []
    order = ["pre", "day7", "day12", "day30/40", "day70"]
    b.axhspan(-2, 2, color=GRID, lw=0)
    b.axhline(0, color=MUTED, lw=0.8)
    for i, (key, r) in enumerate(ev["pairs"].items()):
        for j, version in enumerate(("protocol", "bulk")):
            for q in r[version]["fluid_only_pooled_b"]["points"]:
                if q["residual_sigma_fitted"] is None:
                    continue
                lbl = "day30/40" if q["label"] in ("day30", "day40") else q["label"]
                x = order.index(lbl) + (i - 1) * 0.2 + (j - 0.5) * 0.08
                b.plot(x, q["residual_sigma_fitted"], "o", color=PAIR_COLOR[key],
                       mfc=PAIR_COLOR[key] if version == "protocol" else "white", mew=1.1, ms=5)
                rows.append([key, version, q["label"], q["residual_sigma_fitted"]])
    b.set_xticks(range(len(order)), order)
    b.set_ylim(-4, 4)
    b.text(4.45, -1.85, "±2σ", fontsize=6.2, color=INK2, ha="right")
    b.set_ylabel("Observed − fluid-only m (σ)")
    b.set_title(rf"Residual with $\Sigma_s \propto I^{{{pool['b']:.2f}}}$", loc="left")
    b.legend(handles=[Line2D([], [], marker="o", color=INK2, ls="none", label="protocol fluid"),
                      Line2D([], [], marker="o", color=INK2, mfc="white", ls="none", label="bulk-derived fluid"),
                      *[Line2D([], [], marker="o", color=PAIR_COLOR[k], ls="none", label=f"pair {k}")
                        for k in ("1", "2", "3")]],
             loc="upper left", fontsize=5.8, ncol=2, borderaxespad=0.2)
    tag(b, "b")
    write_csv("fig9b_residual_pooled_b", ["pair", "fluid_version", "stage", "residual_sigma"], rows)

    # (c) robustness: inferred mapping against the protocol
    rows, labels = [], []
    group = {"mostly_fluid": LIGHT, "fluid_explains": LIGHT, "depends_on_surface_scaling": MID,
             "surface_change_survives": DARK, "surface_change_indicated": DARK, "undetermined": "white"}
    y = 0
    for key in ev["pairs"]:
        inferred = next(s for s in model["fig6"][key]["sensitivity"]["by_matching"] if s["matching"] == "nearest")
        rob = ev["pairs"][key]["protocol"]["robustness_27"]
        total = 27.0
        bars = [
            (f"pair {key} · budget, old mapping (bootstrap)", inferred["budget_verdicts"]),
            (f"pair {key} · budget, protocol", {k: v / total for k, v in rob["budget"].items()}),
            (f"pair {key} · fluid-only, protocol, b measured", {k: v / total for k, v in rob["fluid_only_pooled_b"].items()}),
        ]
        for name, fr in bars:
            left = 0.0
            for verdict in ("mostly_fluid", "fluid_explains", "depends_on_surface_scaling",
                            "surface_change_survives", "surface_change_indicated", "undetermined"):
                v = fr.get(verdict, 0.0)
                if v:
                    und = verdict == "undetermined"
                    c.barh(y, v, left=left, color=group[verdict], edgecolor=MID if und else "white",
                           hatch="////" if und else None, linewidth=0.6 if und else 1.0, height=0.72)
                    left += v
                    rows.append([key, name, verdict, v])
            if abs(left - 1.0) > 1e-6:
                raise ValueError(f"{name}: verdict fractions sum to {left:.3f}; an unplotted verdict is in {sorted(fr)}")
            labels.append(name)
            y += 1
        y += 0.5
    import matplotlib.patheffects as pe
    c.axvline(0.9, color=INK, lw=1.1, ls="--",
              path_effects=[pe.Stroke(linewidth=2.8, foreground="white"), pe.Normal()])
    ticks, k = [], 0
    for key in ev["pairs"]:
        ticks += [k, k + 1, k + 2]
        k += 3.5
    c.set_yticks(ticks, labels, fontsize=6.0)
    c.invert_yaxis()
    c.set_xlim(0, 1)
    c.set_xlabel("Fraction of input variations giving each verdict")
    c.set_title("How robust each verdict is", loc="left")
    c.grid(axis="y", visible=False)
    from matplotlib.patches import Patch
    c.legend(handles=[Patch(facecolor=LIGHT, label="fluid explains it"),
                      Patch(facecolor=MID, label="depends on Σs scaling"),
                      Patch(facecolor=DARK, label="surface change"),
                      Patch(facecolor="white", edgecolor=MID, hatch="////", label="undetermined"),
                      Line2D([], [], color=INK, ls="--", lw=1.1, label="90%: robust")],
             loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=5, fontsize=6.2)
    tag(c, "c")
    write_csv("fig9c_robustness", ["pair", "row", "verdict", "fraction"], rows)
    save(fig, "fig9_fluid_or_surface")


# Ordinal ramp for the SMI stages: reference blue steps 250..700 (step 250 is the
# lightest an ordinal mark may use on a light surface). Day 3 is a different
# fluid (the initial fill) and is drawn neutral, outside the ramp.
SMI_RAMP = ["#86b6ef", "#5598e7", "#3987e5", "#256abf", "#184f95", "#0d366b"]
SMI = HERE.parent.parent / "pnnl_smi" / "out_20261111"   # re-run on the corrected fits; see build_numbers.SMI_RUN


def figure10(char):
    """Positive control: the Hanford layer after the 100% SMI layer (PNNL-30440 Fig 3.48)."""
    ev = json.loads((SMI / "evaluation.json").read_text())
    stages = ev["inputs"]["stages"]
    order = sorted(stages, key=lambda s_: float(s_[3:]))
    excluded = ev["inputs"].get("excluded_main_term_ambiguous", [])   # fitted, but no unique main term
    later = [s_ for s_ in order if s_ != "day3"]
    colour = {s_: SMI_RAMP[i] for i, s_ in enumerate(later)}
    colour["day3"] = MUTED
    for s_ in excluded:
        colour[s_] = MUTED
    day = {s_: float(s_[3:]) for s_ in order + excluded}
    ref_stage = ev["versions"]["agw"]["reference_stage"]

    fig = plt.figure(figsize=(FULL_W, 5.6))
    gs = fig.add_gridspec(2, 2, hspace=0.55, wspace=0.32)
    a, b, c, d = (fig.add_subplot(gs[i, j]) for i in range(2) for j in range(2))

    # (a) sigma'' spectra on the analysis band
    rows = []
    with open(SMI / "fig3_48_spectra.csv", newline="") as fh:
        spec = list(csv.DictReader(fh))
    for st in sorted(order + excluded, key=lambda s_: day[s_]):
        pts = sorted((float(r["frequency_Hz"]), float(r["sigma_imag_uScm"])) for r in spec if r["stage"] == st)
        f, s2 = zip(*pts)
        plain = st == "day3" or st in excluded
        a.plot(f, s2, color=colour[st], lw=1.2 if plain else 1.6, ls=(":" if st in excluded else "--") if plain else "-",
               label=f"day {day[st]:g}" + (" (main term ambiguous)" if st in excluded else ""))
        rows += [[st, x, y] for x, y in pts]
    a.set_xscale("log")
    a.set_xlabel("Frequency (Hz)")
    a.set_ylabel("σ″ (µS/cm)")
    a.set_title("σ″ rises at constant flow", loc="left")
    a.set_ylim(0, 0.95)
    a.set_yticks([0, 0.2, 0.4, 0.6])
    a.legend(loc="upper left", fontsize=5.8, ncol=3, handlelength=1.6, columnspacing=0.9, frameon=False)
    tag(a, "a")
    write_csv("fig10a_smi_spectra", ["stage", "frequency_hz", "sigma_imag_us_cm"], rows)

    # (b) the pore fluid: effluent record, AGW window, bulk-derived fluid per stage
    rows = []
    with open(SMI / "fig3_52_effluent.csv", newline="") as fh:
        eff = [(float(r["days"]), float(r["value"])) for r in csv.DictReader(fh)
               if r["series"] == "solution_conductivity_uScm" and float(r["days"]) <= 58.5]
    w, w_std, _ = ev["inputs"]["agw_window_us_cm"]
    b.axhspan(w - w_std, w + w_std, xmin=0, xmax=1, color=GRID, lw=0)
    b.axhline(w, color=INK2, lw=0.9, ls="--")
    b.text(60, (w - w_std) * 0.97, f"AGW window {w:.0f} ± {w_std:.0f}", fontsize=6.2, color=INK2,
           ha="right", va="top")
    ex, ey = zip(*eff)
    b.plot(ex, ey, "D", color=INK, ms=4.5, label="effluent (measured)")
    first = max(eff, key=lambda t: t[1])
    b.annotate("first sample: not pore water\nat any SIP stage", first, xytext=(first[0] - 22, first[1] * 1.55),
               fontsize=6.0, color=INK2, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.7))
    der = {x["label"]: x for x in ev["bulk_derivation"]["stages"]}
    for st in order:
        v, e = der[st]["fluid_conductivity_us_cm"], der[st]["fluid_conductivity_std_us_cm"]
        b.errorbar(day[st], v, yerr=e, fmt="o", mfc="white", color=colour[st], ms=5, capsize=1.5, lw=0.9)
        rows.append([st, day[st], v, e, "bulk-derived"])
    rows += [["effluent", x, y, "", "measured"] for x, y in eff]
    b.plot([], [], "o", mfc="white", color=INK2, label="from bulk σ′ (F anchored day 46)")
    b.set_yscale("log")
    _log_plain(b, [100, 200, 300, 500, 1000, 2000])
    b.set_ylim(150, 2500)
    b.set_xlim(-2, 60)
    b.set_xlabel("Day")
    b.set_ylabel("Pore-fluid conductivity (µS/cm)")
    b.set_title("Pore fluid: AGW window and bulk-derived", loc="left")
    b.legend(loc="lower left", fontsize=6.0)
    tag(b, "b")
    write_csv("fig10b_smi_fluid", ["stage", "day", "us_cm", "std_us_cm", "source"], rows)

    # (c) observed m against the fluid-only prediction (pooled Hanford b)
    rows = []
    for name, ls, lab in (("agw", "-", "fluid alone, AGW at every stage"),
                          ("bulk", "--", "fluid alone, bulk-derived fluid")):
        pts = ev["versions"][name]["fluid_only_pooled_b"]["points"]
        xs = [day[p_["label"]] for p_ in pts]
        ys = [p_["predicted_fitted_exponent"] for p_ in pts]
        es = [p_["prediction_std"] for p_ in pts]
        if name == "agw":
            c.fill_between(xs, [y - 2 * e for y, e in zip(ys, es)], [y + 2 * e for y, e in zip(ys, es)],
                           color=GRID, lw=0)
        c.plot(xs, ys, ls, color=INK2, lw=1.1, label=lab)
        rows += [[name, p_["label"], day[p_["label"]], p_["predicted_fitted_exponent"], p_["prediction_std"],
                  p_["residual_sigma_fitted"]] for p_ in pts]
    for st in order:
        m, e = stages[st]["chargeability"], stages[st]["chargeability_std"]
        c.errorbar(day[st], m, yerr=e, fmt="o", color=colour[st], mfc=colour[st] if st != "day3" else "white",
                   ms=5.5, capsize=1.5, lw=1.0, zorder=3)
    c.annotate("reference", (day[ref_stage], stages[ref_stage]["chargeability"]), xytext=(day[ref_stage] - 12, 0.11), fontsize=6.0,
               color=INK2, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.7))
    c.annotate("day 3: m within 2σ of zero\n(day 15 left out: main term ambiguous)", (3, stages["day3"]["chargeability"]),
               xytext=(1, 0.175), fontsize=6.0, color=INK2, arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.7))
    c.set_xlim(-2, 60)
    c.set_ylim(-0.01, 0.2)
    for st in order:            # stages off the top of the axis are labelled, not dropped
        m_, e_ = stages[st]["chargeability"], stages[st]["chargeability_std"]
        if m_ > 0.2:
            c.annotate(f"day {day[st]:g}: m = {m_:.2f} ± {e_:.2f}\n(off scale, τ not resolved)",
                       (day[st], 0.197), xytext=(day[st] - 26, 0.15), fontsize=5.8, color=INK2,
                       arrowprops=dict(arrowstyle="->", color=MUTED, lw=0.7))
    c.set_xlabel("Day")
    c.set_ylabel("Seigel chargeability m")
    b_ = ev["inputs"]["b_pooled"]
    c.set_title(rf"Observed m against the fluid alone ($\Sigma_s \propto I^{{{b_[0]:.2f}}}$)", loc="left")
    c.legend(loc="lower right", fontsize=6.0, bbox_to_anchor=(1.0, 0.02))
    tag(c, "c")
    write_csv("fig10c_smi_fluid_only", ["fluid_version", "stage", "day", "predicted_m", "prediction_std",
                                       "residual_sigma"], rows)

    # (d) how well m must repeat for each stage's departure to stand
    rows = []
    rep = char["reproducibility"]
    ref_lines = {"col32\n(1 mM)": rep["col32_1mMNaCl"]["chargeability"],
                 "col11\n(10 mM)": rep["col11_10mMNaCl"]["chargeability"]}
    tested = [s_ for s_ in later if s_ != "day15"]
    tol = {v: ev["error_inflation"]["by_version"][v]["tolerance"] for v in ("agw", "bulk")}
    k_emp = tol["agw"]["empirical_factor"]
    # Near-repeat estimate, over the stages that do depart from the fluid (the others have no threshold).
    departing = [s_ for s_ in tested if any(st_["label"] == s_ and st_["repeatability_threshold_fraction"]
                                            for v in tol for st_ in tol[v]["stages"])]
    emp = [k_emp * stages[s_]["chargeability_std"] / stages[s_]["chargeability"] for s_ in departing]
    d.axvspan(min(emp) * 100, max(emp) * 100, color=GRID, lw=0)
    d.text(math.sqrt(min(emp) * max(emp)) * 100, len(tested) + 0.95,
           f"implied by near-repeat\nstages ({k_emp:.2f}× the fit errors)", fontsize=5.8, color=INK2,
           ha="center", va="bottom")
    for vi, (v, col, lab) in enumerate((("agw", BLUE, "AGW at every stage"), ("bulk", ORANGE, "bulk-derived fluid"))):
        thr = {st_["label"]: st_["repeatability_threshold_fraction"] for st_ in tol[v]["stages"]}
        ys = [i + (vi - 0.5) * 0.36 for i in range(len(tested))]
        labelled = False
        for y_, s_ in zip(ys, tested):
            if thr[s_] is None:     # already within 2 sigma of the fluid alone: nothing to flip
                if vi == 0:
                    d.text(2.15, y_ + 0.18, "within 2σ of the fluid alone", fontsize=5.6, color=MUTED, va="center")
                rows.append([v, s_, ""])
                continue
            d.barh(y_, thr[s_] * 100, height=0.32, color=col, edgecolor="white", linewidth=1.0,
                   label=None if labelled else lab)
            if not labelled:        # direct label on the first bar of each version
                d.text(thr[s_] * 100 * 1.06, y_, lab, fontsize=5.8, color=INK2, va="center")
                labelled = True
            rows.append([v, s_, thr[s_]])
    for (lab, r_), ls in zip(ref_lines.items(), ("--", ":")):
        frac = r_["between_run_std"] / r_["median"]
        d.axvline(frac * 100, color=INK, lw=1.0, ls=ls)
        d.text(frac * 100 * 1.06, -1.85, f"{lab}\n{frac:.0%}", fontsize=5.8, color=INK2, va="top")
        rows.append(["reference", lab, frac])
    d.set_xscale("log")
    d.set_xlim(2, 100)
    d.set_xticks([2, 5, 10, 20, 50, 100])
    d.xaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g%%"))
    d.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    d.set_ylim(-1.95, len(tested) + 1.0)
    d.set_yticks(range(len(tested)), [f"day {day[s_]:g}" for s_ in tested])
    d.invert_yaxis()
    d.grid(axis="y", visible=False)
    d.set_xlabel("Repeatability of m (1σ, % of m) at which the departure falls within 2σ")
    d.set_title("How well m must repeat for the change to stand", loc="left")
    d.text(2.1, -1.85, "between-run\nscatter of\nthe controls:", fontsize=5.8, color=INK2, va="top")
    tag(d, "d")
    write_csv("fig10d_smi_repeatability", ["fluid_version_or_reference", "stage_or_label", "fraction"], rows)

    save(fig, "fig10_smi_positive_control")


def figure11(model):
    f7 = model["fig7"]
    fig, (a, b) = plt.subplots(1, 2, figsize=(FULL_W, 3.0), gridspec_kw={"width_ratios": [1, 1.25]})

    prof = f7["profile"]
    k = [p["k"] for p in prof]
    base = min(p["data_chi2"] for p in prof)
    data = [p["data_chi2"] - base for p in prof]
    base2 = min(p["with_radius_chi2"] for p in prof)
    con = [p["with_radius_chi2"] - base2 for p in prof]
    a.plot(k, data, color=MUTED, lw=1.6, ls="--", label="SIP data only: flat, nothing determined")
    a.plot(k, con, color=INK, lw=1.4, label="+ pore radius measured ±20%")
    a.axhline(1, color=MUTED, lw=0.8, ls="--")
    a.text(k[0] * 1.02, 1.3, "Δχ² = 1", fontsize=6.3, color=INK2)
    a.set_xscale("log")
    a.set_xticks([0.5, 0.7, 1, 1.4, 2])
    a.xaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    a.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    a.set_xlabel("k   (r → k·r,  D_eff → k²·D_eff,  Σs → k·Σs)")
    a.set_ylabel("Δχ² from the best fit")
    a.set_title("A degeneracy closed by one measurement", loc="left")
    a.legend(loc="upper center", fontsize=6.5)
    tag(a, "a")
    write_csv("fig11a_degeneracy_profile", ["k", "delta_chi2_data", "delta_chi2_with_radius"],
              list(zip(k, data, con)))

    rows = []
    # Colour is the electrode pair, as in figures 5-6; marker shape is the parameter.
    params = [("pore_radius_m", "r", None, "o"), ("surface_diffusivity_m2_s", "D_eff", None, "s"),
              ("surface_conductance_s", "Σs", None, "^")]
    names = {"independent_pore_radius": "radius ±20%", "independent_surface_conductance": "Σs ±30%",
             "replicate_runs": "3 replicates", "extend_frequency_band": "wider band",
             "measure_fluid_at_every_stage": "fluid at every stage"}
    order = list(names)
    ceiling = 3.0   # where "undetermined" is drawn
    for pi, pair in enumerate(sorted(f7["ranking"])):
        cands = {c["name"]: c for c in f7["ranking"][pair]["candidates"]}
        for ci, cname in enumerate(order):
            if cname not in cands:
                continue
            for j, (pname, plabel, col, mk) in enumerate(params):
                v = cands[cname]["relative_std_after"][pname]
                x = ci + (pi - 0.5) * 0.36 + (j - 1) * 0.1
                y = ceiling if v is None else v
                b.plot(x, y, mk, color=PAIR_COLOR[pair], ms=4.8)
                rows.append([pair, cname, pname, v, cands[cname]["information_gain"]])
    b.axhline(0.5, color=INK2, lw=0.9, ls="--")
    b.text(len(order) - 0.55, 0.47, "identifiable below (≤50%)", fontsize=6.3, color=INK2,
           ha="right", va="top")
    b.axhspan(ceiling * 0.8, ceiling * 1.3, color=GRID, lw=0)
    b.text(-0.45, ceiling * 1.05, "undetermined", fontsize=6.3, color=INK2, va="center")
    b.set_yscale("log")
    b.set_ylim(0.1, ceiling * 1.3)
    b.set_yticks([0.1, 0.2, 0.5, 1, 2])
    b.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
    b.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    b.set_xticks(range(len(order)), [names[n] for n in order], rotation=20, ha="right", fontsize=6.5)
    b.set_ylabel("Relative 1σ after the measurement")
    b.set_title("What to measure next (apatite pairs 1, 2)", loc="left")
    for pname, plabel, col, mk in params:
        b.plot([], [], mk, color=INK2, label=plabel)
    b.plot([], [], "o", color=BLUE, label="pair 1")
    b.plot([], [], "o", color=ORANGE, label="pair 2")
    b.legend(loc="lower right", fontsize=6.2, ncol=2)
    tag(b, "b")
    write_csv("fig11b_measurement_ranking", ["pair", "candidate", "parameter", "relative_std_after",
                                            "information_gain"], rows)

    fig.tight_layout(w_pad=2.5)
    save(fig, "fig11_identifiability_next_measurement")


def main():
    char = json.loads((OUT / "char_data.json").read_text())
    model = json.loads((OUT / "model_data.json").read_text())
    figure6(char, model)
    figure7(char, model)
    ev = json.loads((HERE.parent.parent / "apatite_protocol" / "out" / "evaluation.json").read_text())
    figure8(char, model, ev)
    figure9(model, ev)
    figure10(char)
    figure11(model)


if __name__ == "__main__":
    main()
