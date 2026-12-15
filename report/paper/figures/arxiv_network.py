"""arXiv paper, modeling figure panels g-i: a 2D pore network (deployed build_pore_network, OpenPNM conduction
solve). Throat size is tuned so the network formation factor matches the column's apparent F, taken from
out_arxiv/modeling.json (fluid_from_bulk_conductivity on the ZnBr2 OM01 data). Run in the Modeling-tool venv:
  cd Modeling-tool && .venv/bin/python ../report/paper/figures/arxiv_network.py
Writes out_arxiv/network.json; arxiv_modeling.py --replot draws it.
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "Modeling-tool"))
from tools.openpnm_tools import build_pore_network  # noqa: E402

STD = HERE.parents[2] / "rawdata/strobel2025_zenodo_12788754/standard"
FIT = json.loads((STD / "electrical_model/v10_meter/sip_coupled_zn_joint_v7_all.json").read_text())


NET = dict(n_side=16, n_layers=1, mean_pore_diam_um=44.0, std_pore_diam_um=4.0, spacing_um=60.0,
           throat_diam_std_fraction=0.1, random_seed=7)   # illustrative pore scale; the throat size is tuned to F


def network(res):
    """(g-i) 2D pore network: throat size tuned so the network's formation factor matches the column's
    apparent F (from fluid_from_bulk_conductivity); then compare its relaxation times with the calibrated ones."""
    def F(frac, geom=False):
        return build_pore_network(**NET, throat_diam_fraction=frac, solve_conduction=True, return_geometry=geom)
    scan = np.linspace(0.3, 0.9, 13)
    f_scan = [F(x).formation_factor for x in scan]
    tuned = {}
    for lab, target in (("top/mid", 0.5 * (res["fluid"]["top"]["F"] + res["fluid"]["mid"]["F"])),
                        ("bot", res["fluid"]["bot"]["F"])):
        lo, hi = 0.3, 0.95                               # bisection, F decreases with throat size; hard maximum 30
        for _ in range(30):
            m = 0.5 * (lo + hi)
            lo, hi = (m, hi) if F(m).formation_factor > target else (lo, m)
        tuned[lab] = {"target_F": target, "throat_fraction": 0.5 * (lo + hi),
                      "F": F(0.5 * (lo + hi)).formation_factor}
        print("network", lab, tuned[lab], flush=True)
    g = F(tuned["top/mid"]["throat_fraction"], geom=True)
    cal = FIT["calibration"]["mid"]
    return {"settings": NET, "scan_fraction": scan.tolist(), "scan_F": f_scan, "tuned": tuned,
                      "geometry": g.geometry, "porosity_2d": g.porosity,
                      "d_eff": cal["surface_diffusivity_m2_s"], "cal_median_r": cal["median_pore_radius_m"],
                      "cal_ln_width": cal["ln_width"],
                      "F_measured": {p: [res["fluid"][p]["F"], res["fluid"][p]["F_std"]] for p in res["fluid"]}}


if __name__ == "__main__":
    res = json.loads((HERE / "out_arxiv/modeling.json").read_text())
    out = network(res)
    (HERE / "out_arxiv/network.json").write_text(json.dumps(out, indent=1, default=float))
    print("wrote network.json; 2D porosity %.3f" % out["porosity_2d"])
