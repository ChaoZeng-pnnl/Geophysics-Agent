"""Compare the surface state read off each spectrum (spectral_state_inversion.py) with v5's state and laws.
Usage: compare_state.py <diagnosis_dir>  (needs spectral_state_inversion.json and sip_coupled_zn_joint_v5_spectral.json there)"""
import sys, json
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
DD = sys.argv[1]
inv = json.load(open(f"{DD}/spectral_state_inversion.json"))
v5 = json.load(open(f"{DD}/sip_coupled_zn_joint_v5_spectral.json"))
fig, ax = plt.subplots(3, 3, figsize=(17, 11), sharex=True)
summary = {}
for i, pair in enumerate(("top", "mid", "bot")):
    a = inv[pair]; st = v5["pairs"][pair]["state"]; th_m = np.array(v5["pairs"][pair]["series"]["t_h"])
    t = np.array(a["t_h"]); post = t >= 0
    swr_model = np.array(st["fluid_s_m"]) / v5["calibration"][pair]["reference_fluid_conductivity_s_m"]
    ax[i, 0].plot(t, a["sigma_w_ratio"], ".", ms=3, color="k", label="from measured σ0 (σw = F σ0)")
    ax[i, 0].plot(th_m, swr_model, color="#F58518", lw=2, label="v5 transport model")
    ax[i, 0].set_ylabel(f"{pair}: σw / σw,ref")
    ax[i, 1].semilogy(t, a["sigma_s_ratio"], ".", ms=3, color="k", label="read off each spectrum")
    ax[i, 1].semilogy(th_m, st["sigma_s_ratio"], color="#F58518", lw=2, label="v5 law: (I/I0)^b (1+κθ)")
    ax[i, 1].set_ylabel("Σs / Σs,ref")
    ax[i, 2].semilogy(t, a["tau_shift"], ".", ms=3, color="k", label="read off each spectrum")
    ax[i, 2].semilogy(th_m, st["tau_factor"], color="#F58518", lw=2, label=f"v5 law: (σw/σw,ref)^-q, q = {v5['params']['tau_q']:.2f}")
    ax[i, 2].set_ylabel("τ shift")
    tw = ax[i, 1].twinx(); tw.plot(th_m, st["theta_zn"], color="0.6", lw=1, ls="--"); tw.set_ylabel("Zn share of sites (dashed)", color="0.5")
    # regressions on the measured fluid and v5's Zn share, sweeps after injection
    theta = np.interp(t[post], th_m, st["theta_zn"])
    lsw = np.log(np.array(a["sigma_w_ratio"])[post])
    for name, y in (("log_sigma_s_ratio", np.log(np.array(a["sigma_s_ratio"])[post])), ("log_tau_shift", np.log(np.array(a["tau_shift"])[post]))):
        A = np.column_stack([lsw, theta])
        c, *_ = np.linalg.lstsq(A, y, rcond=None)
        r = y - A @ c
        summary.setdefault(pair, {})[name] = {"per_log_sigma_w": float(c[0]), "per_unit_theta": float(c[1]),
                                              "rms_residual": float(np.sqrt(np.mean(r ** 2)))}
    for a_ in ax[i]:
        a_.grid(alpha=.3)
    if i == 0:
        for a_ in ax[i]:
            a_.legend(fontsize=7)
for a_ in ax[2]:
    a_.set_xlabel("Time since injection start (h)")
fig.suptitle("ZnBr2 on OM01: surface state read off each measured spectrum (dots) vs v5's state and laws (lines)", fontsize=12)
fig.tight_layout(rect=(0, 0, 1, 0.96)); fig.savefig(f"{DD}/state_vs_v5.png", dpi=110)
json.dump(summary, open(f"{DD}/state_regression.json", "w"), indent=1)
print(json.dumps(summary, indent=1))
print("v5 laws: b_top %.2f b_mid %.2f kappa %.2f q %.2f" % (v5["params"]["b_top"], v5["params"]["b_mid"], v5["params"]["kappa_Zn"], v5["params"]["tau_q"]))
