"""Shared style for the arXiv-paper figures: palette as plot_figures.py, PNG only, into report/paper/arxiv_figures/."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "arxiv_figures"
FULL_W = 7.2

BLUE, ORANGE, AQUA = "#2a78d6", "#eb6834", "#1baf7a"
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#8c8b87", "#e6e5e1"
C = {"data": INK, "agent": ORANGE, "paper": MUTED, "paper_refit": BLUE,
     "top": BLUE, "mid": ORANGE, "bot": AQUA, "held": "#efeeea"}
INJECTION_H = (0.0, 47.8833)

plt.rcParams.update({
    "font.size": 8, "axes.labelsize": 8, "axes.titlesize": 8, "legend.fontsize": 7,
    "xtick.labelsize": 7, "ytick.labelsize": 7, "axes.edgecolor": MUTED,
    "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2, "text.color": INK,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.6, "axes.axisbelow": True,
    "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 1.4,
    "lines.markersize": 5, "legend.frameon": False, "savefig.dpi": 600, "pdf.fonttype": 42,
    "font.family": "DejaVu Sans",
})


def tag(ax, letter):
    ax.text(-0.16, 1.04, letter, transform=ax.transAxes, fontsize=9, fontweight="bold", va="bottom", ha="left")


def shade_injection(ax, label=False):
    ax.axvspan(*INJECTION_H, color="#f4f1ea", zorder=0, label="ZnBr₂ injection" if label else None)


def save(fig, name):
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight")
    plt.close(fig)
    print("wrote", OUT / f"{name}.png")
