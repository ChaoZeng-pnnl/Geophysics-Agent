"""arXiv paper, Fig. 9: the web frontend.

Composes existing captures of the deployed frontend (no new screenshots are taken here):
  a  welcome page        report/presentation/05_user_interface/ui_a_welcome.png       (2880 px, retina capture)
  b  upload form         report/presentation/05_user_interface/ui_c_confirm_form.png  (2880 px, modal cropped)
  a  welcome page        ui_f_welcome_2026-12-15.png (fresh, 2880 px)
  c, d one live answer   ui_i_answer_col32_2026-12-15.png, ui_j_answer_col32_figure_2026-12-15.png
     (headless Chromium at 2x, 2026-12-15, capture_answer_2026-12-15_q.py; question: KK-check col32, fit sigma''
     per run, plot tau and chargeability through time; sidebar cropped)
Writes report/paper/arxiv_figures/fig9_user_interface.png.
"""
import numpy as np
from PIL import Image

import arxiv_style as S

REPORT = S.HERE.parent.parent
UI = REPORT / "presentation" / "05_user_interface"

PANELS = [  # (file, crop box in source pixels or None, title)
    (UI / "ui_f_welcome_2026-12-15.png", None, "Welcome page: response depth, upload, the three services"),
    (UI / "ui_c_confirm_form.png", (150, 90, 2730, 2200), "Upload: naming rule, cell constant, provenance"),
    (UI / "ui_i_answer_col32_2026-12-15.png", (600, 80, 2880, 1640), "Answer: summary, data and methods (series col32)"),
    (UI / "ui_j_answer_col32_figure_2026-12-15.png", (600, 0, 2880, 1640), "Answer: the agent's figure, 12 tool calls folded"),
]


def load(path, box):
    if not path.exists():
        raise FileNotFoundError(f"UI capture not found: {path}")
    im = Image.open(path).convert("RGB")
    return np.asarray(im.crop(box) if box else im)


def main():
    plt = S.plt
    ims = [load(p, b) for p, b, _ in PANELS]
    r1 = [im.shape[1] / im.shape[0] for im in ims[:2]]
    r2 = [im.shape[1] / im.shape[0] for im in ims[2:]]
    w = S.FULL_W
    h1, h2 = w / sum(r1), w / sum(r2)
    fig = plt.figure(figsize=(w, (h1 + h2) * 1.08))
    gs = fig.add_gridspec(2, 1, height_ratios=[h1, h2], hspace=0.07)
    rows = [gs[0].subgridspec(1, 2, width_ratios=r1, wspace=0.04), gs[1].subgridspec(1, 2, width_ratios=r2, wspace=0.04)]
    for k, (im, (_, _, title)) in enumerate(zip(ims, PANELS)):
        a = fig.add_subplot(rows[k // 2][k % 2])
        a.imshow(im, interpolation="lanczos")
        a.set_xticks([]); a.set_yticks([]); a.grid(False)
        for sp in a.spines.values():
            sp.set_visible(True); sp.set_color(S.MUTED); sp.set_linewidth(0.6)
        a.set_title(title, loc="left", fontsize=7, pad=3)
        a.text(-0.01, 1.015, "abcd"[k], transform=a.transAxes, fontsize=9, fontweight="bold", ha="right", va="bottom")
    S.save(fig, "fig9_user_interface")


if __name__ == "__main__":
    main()
