"""Score saved spectral fits (v5/v6/v7 json) and the paper's model inside and outside a time window.
Usage: eval_hold_window.py <standard_dir> <out_json> name=fit.json [name=fit.json ...]
Env: WINDOW (default "48,62").
Paper: as published (frequency-independent, the 1 Hz posterior median) and its structure with a(f), p(f) refitted per
frequency (paper_spectrum_compare.json), interpolated to each sweep time. RMSE over the bands each json reports."""
import sys, os, json
import numpy as np
STD_DIR, OUT = sys.argv[1], sys.argv[2]
sys.argv = [sys.argv[0], STD_DIR, "/tmp"] + sys.argv[3:]
import joint_fit as J
FITS = dict(a.split("=", 1) for a in sys.argv[3:])
W = [float(v) for v in os.environ.get("WINDOW", "48,62").split(",")]
po = J.po; tp = po["time"].values / 3600
stk = lambda v: po[v].sel(experiment=2).stack(s=("chain", "draw")).values
a_d = po["a"].stack(s=("chain", "draw")).values; p_d = po["p"].sel(experiment=2).stack(s=("chain", "draw")).values
TR = np.median(stk("delta_sigma_tracer") / a_d[None, None, :], axis=2)
SO = np.median(stk("delta_sigma_sorbed") / p_d[None, None, :], axis=2)
DS = np.median(stk("delta_sigma"), axis=2)
pj = json.load(open(f"{STD_DIR}/electrical_model/robustness/paper_spectrum_compare.json"))
pf = np.asarray(pj["frequency_hz"]); ra, rp = np.asarray(pj["paper_refit_a"]), np.asarray(pj["paper_refit_p"])
res = {"window_h": W, "fits": list(FITS), "pairs": {}}
fits = {k: json.load(open(v)) for k, v in FITS.items()}
for i, pair in enumerate(("top", "mid", "bot")):
    ref = fits[list(fits)[0]]["pairs"][pair]
    th = np.asarray(ref["series"]["t_h"]); fr = np.asarray(ref["frequency_hz"]); obs = np.asarray(ref["series"]["observed"])
    pidx = [int(np.argmin(np.abs(np.log(pf / x)))) for x in fr]
    preds = {k: np.asarray(j["pairs"][pair]["series"]["agent"]) for k, j in fits.items()}
    preds["paper_published"] = np.repeat(np.interp(th, tp, DS[:, i])[:, None], len(fr), axis=1)
    preds["paper_refit_per_f"] = np.interp(th, tp, TR[:, i])[:, None] * ra[pidx][None, :] + np.interp(th, tp, SO[:, i])[:, None] * rp[pidx][None, :]
    post = th >= 0; win = post & (th >= W[0]) & (th < W[1]); out_ = post & ~win
    r = lambda m, sel: float(np.sqrt(np.mean((preds[m][sel] - obs[sel]) ** 2)))
    res["pairs"][pair] = {m: {"window": r(m, win), "outside_window": r(m, out_), "all": r(m, post)} for m in preds}
    for k, j in fits.items():
        assert np.allclose(np.asarray(j["pairs"][pair]["series"]["observed"]), obs), f"{k}: different observations for {pair}"
json.dump(res, open(OUT, "w"), indent=1)
print(f"RMSE (uS/cm); window {W[0]:g}-{W[1]:g} h")
for pair, d in res["pairs"].items():
    print(pair, " | ".join(f"{m} win {v['window']:.3f} out {v['outside_window']:.3f}" for m, v in d.items()))
