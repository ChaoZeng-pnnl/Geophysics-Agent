# Validation summary: ZnBr2 injection, column OM01 (Strobel et al. 2025)

Scope: the ZnBr2 run on column OM01, with three electrode pairs (top, mid, bot). Data and provenance are in `README.md` in this folder. All numbers below come from the scripts in `validation_scripts/` and the CSV files in this folder.

## 1. Data: standard format and the paper's data

| Check | Result |
|---|---|
| ETL parse of 5 sample files (top, mid, bot, outflow, inflow) | All pass; SIP runs stored with 2023 timestamps after the filename date fix |
| Δσ″ at 1 Hz, our conversion vs paper `ZnPhys.csv` | Slope 1.00000 for each pair; max residual 0.0007 / 0.0020 / 0.0025 µS/cm against paper ranges of about 0.5–0.9 µS/cm |
| Bromide and Ca + Mg, workbook outflow vs paper `ZnChem.csv` | 32 samples each; median relative difference about 1e-10 |
| Zn in the workbook outflow | Not present, so not checked |

## 2. Agent σ″ fits vs the paper

The agent's Cole-Cole σ″ fit (Characterization tool) was run on every sweep.

| Pair | Fit usable? | Correlation of agent Δd_sigma with paper Δσ″ (1 Hz) |
|---|---|---|
| top | Yes, with warnings: τ is unresolved (standard error 80–90 %) | r = 0.88 |
| mid | Yes, same τ warning | r = 0.80 |
| bot | No: peak above the 1 kHz band and a second relaxation near 260 Hz; the fit gives d_sigma around 1000 µS/cm | r = 0.47; not meaningful |

The paper's posterior splits Δσ″ into a fluid (tracer) part and a sorbed (surface) part. **Correction:** an earlier version of this file said the sorbed part was at most about 0.014 µS/cm. That is wrong. Reading the posterior's `delta_sigma_sorbed` directly (posterior median), the sorbed Zn term reaches −0.42, −0.29 and −0.08 µS/cm at the top, mid and bottom pairs, against a tracer term of up to 0.60 µS/cm. Between 65 and 78 h, after the bromide has left the column, the paper's model attributes the signal entirely to the sorbed term (top −0.41 µS/cm, tracer 0.00). For NaBr the sorbed Na term (up to 0.96 µS/cm) is larger than the tracer term (0.26 µS/cm). See section 7.

## 3. Agent fluid-only test

Inputs: outflow samples as stages; fluid conductivity from outflow EC; ionic strength from outflow ions (Zn and Cl missing); observed Seigel m from the nearest σ″ fit; reference stage = first outflow sample.

| Pair | Verdict across 6 settings (fluid error 1 % or 5 %; pore radius 10 µm, 100 µm, 1 mm) | Largest residual, constant surface | Observed m range | Predicted m range |
|---|---|---|---|---|
| top | fluid_explains | 1.95σ | 0.009–0.025 | 0.008–0.021 |
| mid | fluid_explains | 1.60σ | 0.008–0.030 | 0.007–0.018 |
| bot | not run (σ″ fit fails) | – | – | – |

Both pairs agree with the paper's posterior. Mid's observed m runs above its prediction at later times, but the residuals stay within 2σ.

## 4. Limits

- **Fluid error** is assumed (1 % and 5 %), because the archive gives no fluid uncertainty.
- **Uncertainties** come from the σ″ fit. On this data set they are about 12 times larger than the sweep-to-sweep repeatability (section 8), so the first run had almost no power to detect a surface change.
- **Porosity** is assumed at 0.35. The pore radius is not calibrated, so it was varied from 10 µm to 1 mm; the verdict did not change.
- **Ionic strength** lacks Zn and Cl, so it is underestimated.
- **Time matching** pairs each outflow sample with the nearest sweep within 1 h.
- **Bottom pair** is excluded. Its σ″ shows a second relaxation above the measured band, which the agent correctly flags.
- **Agent's model** in sections 2–3 is the agent's characterization and fluid-only tools, compared with the paper's posterior. The agent's own transport model is compared with the outflow chemistry separately, in section 6.

## 5. Overall

**Revised after sections 8 and 9.** The first fluid-only run (section 3) found "fluid_explains" only because its chargeability errors were about 12 times larger than the sweep-to-sweep scatter. The improved test (section 9) puts the fluid at the electrodes using the agent's own transport model, fits the surface-salinity exponent, and takes the fluid error from data. It finds a surface change at the top pair during injection: m falls 41 % over 15–47 h while the modelled fluid at the electrode is constant (−6.7σ). The mid pair shows no such change. This matches where the paper's model puts its sorbed-Zn term: largest at the top pair, growing during injection (section 2). The lower m at the top pair after injection, reported in section 8, is not significant once the empirical fluid error (92 µS/cm) is used. The earlier statement, that the agent and the paper agree on a pore-fluid-only explanation, was wrong.

## 6. Agent transport model vs outflow chemistry

The agent now has a cation-exchange transport tool, `Modeling-tool/tools/cation_exchange_transport.py`. It uses the paper's model structure: 1-D advection–dispersion, competitive Langmuir sorption with first-order kinetics, and first-order Zn precipitation. It has 8 unit tests in `Modeling-tool/tests/test_cation_exchange_transport.py`, covering tracer vs analytic solution, mass balance, sorption retardation and invalid inputs.

The comparison uses the outflow samples on OM01 for all three injections on that column: ZnBr2, NaBr and CaBr2. Each experiment uses its own flow, inflow, initial concentrations and injection duration, taken from the paper's `fixed_params.csv` and the workbook (NaBr 72.1 h, CaBr2 46.4 h, ZnBr2 47.9 h). RMSE is in mmol/L; the paper's measurement sd is 0.5 for cations and 1 for bromide. Mass balance closes within 0.6 % in all runs.

**Step 1: paper's posterior medians, ZnBr2.** The tool gives Me 0.69 and Br 1.10, close to the paper's own posterior fit (Me 0.62, Br 1.15). This checks the implementation.

**Step 2: Zn-calibrated set applied to NaBr and CaBr2 (held out).** Column and Me parameters come from a ZnBr2 least-squares fit; Na, Ca and Mg constants are the paper's posterior medians.

| Experiment | RMSE |
|---|---|
| NaBr | Na 1.41, Me 0.51, Br 0.72 |
| CaBr2 | Ca 0.52, Mg 0.42, Br 1.18 |

Na and CaBr2 bromide miss clearly, so the Zn calibration does not transfer.

**Step 3: each experiment fitted separately.** Only parameters each experiment sees are free; the start point is the paper's posterior medians.

| Experiment | Before fit | After fit | At bound |
|---|---|---|---|
| NaBr | Na 0.32, Me 0.24, Br 0.72 | Na 0.23, Me 0.19, Br 0.43 | none |
| CaBr2 | Ca 0.42, Mg 0.27, Br 1.18 | Ca 0.16, Mg 0.11, Br 0.54 | s_max, k_desorb (Na/Ca/Mg) |
| ZnBr2 | Me 0.67, Zn 0.00, Br 0.90 | Me 0.26, Zn 0.02, Br 0.80 | s_max, K_Zn |

With the paper's medians NaBr already fits well; the poor held-out result in step 2 came from the Zn-calibrated Me constants.

Parameters that should be shared by one column:

| Parameter | NaBr | CaBr2 | ZnBr2 | Measured, OM01 |
|---|---|---|---|---|
| Porosity | 0.61 | 0.68 | 0.58 | 0.60 |
| Dispersivity (m) | 0.007 | 0.018 | 0.012 | – |
| s_max (mmol/g) | 0.17 | 0.08 (lower bound) | 0.20 (upper bound) | CEC 0.12 ± 0.01 |
| K_Me (mmol/L) | 0.0096 | – | 0.0031 | – |

**Result.** Transport is consistent: porosity agrees across experiments and with the measured value. Sorption is not: s_max covers the whole allowed range and several parameters sit on bounds, so the good separate fits rely partly on parameters the data do not constrain. With this model no single parameter set fits all three experiments. A joint fit of all three was started but stopped after 45 minutes without converging, so it is not reported.

**Limits of this comparison.**
- Each experiment starts from a column in equilibrium with its stated initial solution. In reality the three ran in sequence on the same column (NaBr April, CaBr2 and ZnBr2 May 2023), so the carried-over sorbed state is ignored.
- After injection the inflow is assumed to return to the initial solution.
- Fits are least squares with bounds, not the paper's Bayesian inversion, so there are no parameter uncertainties.
- Δσ″ is not coupled to the transport tool, so the SIP data are not used in these fits.
- The transport tool is not yet registered in the Modeling-tool MCP server.

Files: `transport_fit/single_fit_{NaBr,CaBr2,ZnBr2}.json` (parameters, RMSE, predicted and observed curves), `transport_fit/heldout_na_ca.json`. Scripts: `validation_scripts/{single_fit,joint_fit,heldout_na_ca}.py`. They write to a scratch path set in `joint_fit.py` (`OUT`) and in `heldout_na_ca.py`; change it before rerunning. The ZnBr2-only calibration script of step 2 was lost when the scratch folder was cleared; its parameters are recorded in `heldout_na_ca.py` (`CAL`).

## 7. Agent model vs SIP data (Δσ″ at 1 Hz, three electrode pairs, three experiments)

**Agent's model.** Transport is the agent's own independent outflow fits (`transport_fit/single_fit_<exp>_indep.json`), unchanged. The transport tool now reports pore-water and sorbed concentrations at chosen positions in the column (`observation_positions_m`; 5 new tests, 13 in total, all passing). The SIP mapping uses the same form as the paper so both models predict the same observable: Δσ″ = a·c_Br + p_e·(s_inj − s_inj(0)), with one bromide coefficient a shared by all experiments and one sorbed coefficient p_e per experiment. The agent fits a and p_e by linear least squares on all 1560 SIP points. The sorbed term is taken as the change from the start, because Δσ″ is a change. No parameter comes from the paper.

**Fitted coefficients vs the paper's posterior medians** (standard errors assume independent residuals, so they are too small):

| Coefficient | Agent | Paper |
|---|---|---|
| a (µS·L/(cm·mmol)) | 0.0307 ± 0.0004 | 0.0295 |
| p, NaBr (µS·g/(cm·mmol)) | 226 ± 3 | 249 |
| p, CaBr2 | −29.5 ± 0.9 | −15.6 |
| p, ZnBr2 | −7.6 ± 0.2 | −7.1 |

Starting from no paper information, the agent recovers the paper's bromide coefficient within 4 % and the sorbed coefficients' signs and magnitudes; CaBr2 differs by about a factor of two. Correlations between a and the p_e are −0.28 to −0.38, so the two terms are separable here. A bromide-only mapping (p = 0) gives RMSE 0.39 µS/cm against 0.14 µS/cm with the sorbed term, so the sorbed term is needed.

**RMSE vs data (µS/cm), agent / paper:**

| Experiment | Top | Mid | Bottom |
|---|---|---|---|
| NaBr | 0.119 / 0.104 | 0.158 / 0.148 | 0.159 / 0.098 |
| CaBr2 | 0.096 / 0.078 | 0.113 / 0.080 | 0.141 / 0.135 |
| ZnBr2 | 0.189 / 0.146 | 0.104 / 0.079 | 0.141 / 0.104 |

The paper's model is closer in all nine panels. That is expected: the paper calibrates transport on the SIP and chemistry data together, while the agent's transport is fixed from outflow chemistry alone and only four linear SIP coefficients are fitted. Both models miss the same features: the lower NaBr mid-pair plateau (about 1.0 against 1.2 µS/cm), the steeper decline at the ZnBr2 top pair during injection, and the more negative late values in CaBr2 mid and bottom. In ZnBr2 bottom the agent predicts −0.14 µS/cm after injection where the data return to about zero.

**Limits.** Same SIP form as the paper, so this checks the agent's transport and coefficient estimates, not an alternative SIP mechanism. Δσ″ is taken at a point (electrode-pair centre), not averaged over the pair. Standard errors ignore autocorrelation in the residuals.

Files: `transport_fit/model_comparison_sip.png`, `transport_fit/model_comparison_sip.json`, `validation_scripts/sip_compare.py`.

## 8. Fluid-only test rerun with repeatability errors (ZnBr2, top and mid pairs)

**Why.** The first run (section 3) already covered the whole run, through 78.8 h, after injection. Its verdict came from the size of the errors: each stage's chargeability m carried the error of one σ″ spectrum fit, a median 0.0050 (top) and 0.0048 (mid) on values of 0.008–0.025.

**What changed.** m is computed for every sweep (Seigel m = d_sigma / (σ0 + d_sigma), with d_sigma from the agent's σ″ fit and σ0 = σ′ at the lowest frequency). The per-sweep noise is the standard deviation of m over the 25 pre-injection sweeps, when the column is stable: 0.00040 at both pairs. Each stage's m is the mean of the sweeps within ±0.5 h of the outflow sample (2 sweeps), with error noise/√n; a variant uses the per-sweep noise itself. Fluid conductivity and ionic strength per stage are unchanged from the first run. The agent's tool `fluid_only_chargeability` is used as is.

**Result.** The verdict is `surface_change_indicated` in all 24 settings: two error variants, fluid error 1 % or 5 %, pore radius 10 µm, 100 µm or 1 mm. It is also unchanged with porosity 0.60 instead of 0.35. Residuals (σ) at stages where the column fluid is uniform, for constant surface / surface scaled with √I, at 5 % fluid error:

| Pair | Injection plateau (23, 27, 31, 48 h) | After injection (71, 74, 79 h) |
|---|---|---|
| top | 2.7/−5.4, 0.1/−7.0, −1.1/−7.6, 0.1/−6.8 | −2.4/−5.8, −2.7/−3.9, −3.6/−3.8 |
| mid | 3.6/−4.2, 2.6/−4.3, 2.3/−4.1, 4.6/−2.1 | 0.4/−3.0, −0.2/−1.4, −1.2/−1.5 |

At 1 % fluid error the top pair after injection is −6.6 to −10.5σ (constant surface).

- **Top, after injection:** observed m is 18–26 % below the fluid-only prediction under both readings. This is a surface change, at the place and time where the paper's model has its sorbed-Zn term (−0.41 µS/cm).
- **Top, plateau:** fits a constant surface.
- **Mid, plateau:** lies between the two readings and fits neither, at both fluid errors. This is consistent with a salinity exponent between 0 and 0.5, which the tool can fit (`surface_salinity_exponent`); it was not fitted here.
- **Mid, after injection:** fits fluid only at 5 % fluid error; the last stage fails at 1 %.
- **Front stages** (2–13 h, 49–60 h) also fail. They are not used as evidence: the stage fluid conductivity is the outflow EC at 18 cm, while the electrode pairs sit at 6–12 cm, so during a front the fluid at the electrodes runs hours ahead of the outflow.

**Limits.**
- The noise comes from a stable period. Scatter during changing conditions may be larger.
- d_sigma depends on an unresolved τ (section 2), so a change in spectral shape could shift m between stages systematically. Sweep repeatability does not capture that.
- The fluid error is still assumed (1 % or 5 %), and the verdict's strength depends on it.
- Ionic strength lacks Zn and Cl.
- The bottom pair is not tested.

Figure: `fluid_only_repeat/fluid_only_repeat.png` (observed m per sweep and per stage against both fluid-only predictions, with residuals; script `validation_scripts/plot_fluid_only_repeat.py`).

Files: `fluid_only_repeat/fluid_only_repeat_sensitivity.csv`, `fluid_only_repeat/fluid_only_repeat_stages_{top,mid}.csv`, `fluid_only_repeat/fluid_only_repeat_points_{top,mid}_r1e-4_fluid5pct.csv`, `validation_scripts/fluid_only_repeat.py`.

## 9. Fluid-only test, version 2: fluid at the electrodes, fitted exponent, fluid error from data

**What changed from section 8.**
1. **Fluid at the electrodes.** The agent's transport model, using its own independent ZnBr2 fit, gives Br, Me (Ca + Mg) and Zn at each electrode-pair centre at every sweep time. Fluid conductivity comes from EC = 544 + 25.1·Br + 53.3·(Me + Zn) µS/cm, calibrated on the 32 outflow samples. Ionic strength = pre-injection value + 0.5·(ΔBr + 4ΔMe + 4ΔZn). Every sweep is now a stage: 190 per pair, against 32 before. The reference is the mean of the 25 pre-injection sweeps.
2. **Fitted surface-salinity exponent.** The agent's `fit_surface_salinity_exponent` was run on the first front (0–13 h), where salinity steps up within hours. The fit gives b = 0.25 ± 0.04 at the top pair and 0.23 ± 0.04 at mid. The two pairs agree, the value is plausible, and both fixed readings are rejected (b = 0 by +6.8σ, b = 0.5 by −6.5σ at the top pair). Calibrating on 0–48 h instead gives 0.20 (top) and 0.35 (mid).
3. **Fluid error from data.** The EC relation applied to the transport model's outflow, against the measured outflow EC, gives an RMSE of 92 µS/cm (5–13 % of EC). This is now the largest uncertainty. It comes from the measured EC itself: samples with nearly the same composition differ by 13 % (1696 µS/cm on 9 May, 1916 µS/cm on 10 May, both at Br ≈ 22 mmol/L), which suggests EC was not temperature-corrected.

Porosity is the measured 0.604; pore radius 100 µm.

**Level test (fitted b), residuals beyond 2σ:**

| Pair | Plateau 13–48 h | Second front 48–61 h | After 61 h |
|---|---|---|---|
| top | 3 of 70 | 6 of 26 | 0 of 68 (median −0.75σ, m 9 % below prediction) |
| mid | 4 of 70 | 16 of 26 | 2 of 68 (median +0.71σ) |

**Trend test.** The fluid error is mostly a level offset shared by neighbouring sweeps, so it cannot produce a trend while the fluid is constant. Over windows where the modelled fluid at the electrode is constant, m was regressed on time, with errors widened for lag-1 autocorrelation:

| Pair, window | Change in m | Significance | Modelled fluid change |
|---|---|---|---|
| top, 15–47 h | −41 % | −6.7σ (n_eff 8.5) | −0.6 % |
| mid, 15–47 h | +5 % | +1.7σ | −1.0 % |
| top, 65–95 h | +3 % | +1.0σ | 0.0 % |
| mid, 65–95 h | −6 % | −1.2σ | −0.1 % |

**Result.**
- **Top pair, during injection:** m declines by 41 % at constant fluid. This is a surface change, at the pair nearest the inlet, where the Zn front arrives first and where the paper's sorbed-Zn term is largest.
- **Mid pair, plateau:** no significant change.
- **After injection:** neither pair shows a significant change in level or trend once the empirical fluid error is used. The 18–26 % deficit at the top pair in section 8 came from the outflow-EC timing and the fixed exponents.
- **Second front (48–61 h):** at both pairs m rises well above the fluid-only prediction and then decays over about 10 h, up to 3σ at the top pair and 15σ at mid. Fluid-only predicts a monotonic rise. This may be a transient during flushing, such as desorbing Zn or Me exchange at the electrodes, or the transport model's flush front may be mistimed. It is not resolved here.

**Limits.**
- The electrode fluid depends on the agent's transport model, which is fitted to outflow chemistry only.
- The EC relation is empirical, and the measured EC appears not to be temperature-corrected. Chargeability m is a ratio and largely cancels temperature, but the fluid error does not.
- The trend test assumes the sweep scatter is stationary; lag-1 autocorrelation is corrected but longer-range drift is not.
- b is calibrated on the first front, assuming the surface did not change there. If Zn already altered the surface during the first front, b absorbs part of that change.

Figure: `fluid_only_v2/fluid_only_v2.png`. Files: `fluid_only_v2/fluid_only_v2_summary.json`, `fluid_only_v2/fluid_only_v2_points.csv`, `fluid_only_v2/fluid_only_v2_trend_test.json`; scripts `validation_scripts/fluid_only_v2.py`, `validation_scripts/plot_fluid_only_v2.py`.

## 10. Bulk-derived fluid and the agent's pore-scale electrical model (ZnBr2, top and mid pairs)

Two existing agent tools were applied, and the electrical chain was extended where it fell short.

**A. Fluid at the electrodes from bulk σ′ (`fluid_from_bulk_conductivity`).**
- Formation factor fixed at the pre-injection mean, where the pore water is 808 ± 9 µS/cm (first three outflow samples): F = 2.33 at both pairs.
- Checks against outflow EC where the column fluid is uniform (15–48 h, after 65 h), 5 % error. 3 of 6 are consistent at each pair; the inconsistent ones are on the plateau, where the bulk-derived fluid is 13–32 % above the outflow EC.
- A 10 % surface term in σ′ makes the plateau checks worse (ratios 1.20–1.41), not better.
- Front timing agrees with the transport model within 1 h on both fronts at both pairs (half-way crossings: top 2.8 h and 51.3 h vs 2.8 h and 50.3 h; mid 4.3 h and 52.8 h vs 4.3 h and 52.3 h). The second-front overshoot of section 9 is therefore not a timing error in the transport model.
- Levels differ: on the plateau the bulk-derived fluid is 6 % (top) and 13 % (mid) above the transport model; after 65 h it is 14 % below at both pairs, falling to 17 %. A constant F cannot do both, so bulk σ′ changes at constant fluid. That is a change of the solid or of the surface term, not of the fluid.

**B. Pore-scale model as a Δσ″ predictor, fluid only (`estimate_sip_parameters`).**
- Calibrated at the pre-injection reference only: pore radius from the measured τ (20 µm at D_eff 1.3e-9 m²/s), Σs,ref from the measured m, b from section 9, τ and c held fixed. No fit to the time series.
- RMSE vs data (µS/cm):

| Pair | Agent, transport fluid | Agent, bulk-derived fluid | Paper's model (check) |
|---|---|---|---|
| top | 0.331 | 0.297 | 0.146 |
| mid | 0.181 | 0.147 | 0.078 |

- Fluid alone gives a plateau during injection and a return to about zero after flushing. The data show a decline during injection (top) and a level 0.20–0.34 µS/cm below the reference after flushing. Neither fluid input produces either feature. This is the same conclusion as section 9, now from a mechanistic model rather than a regression.

**Tool gap and fix.** The agent's pore-scale model lets Σs depend on salinity only, so a change of the exchange sites (Zn replacing Ca/Mg) cannot enter. New tool `Modeling-tool/tools/sip_column_coupling.py`, with schemas in `src/schema.py` and 6 tests in `tests/test_sip_column_coupling.py`:
- `calibrate_sip_reference`: pore radius from τ and Σs,ref from m, solved together, plus F, at one reference state.
- `predict_sip_from_column_state`: Σs = Σs,ref (I/I_ref)^b (1 + Σ_j κ_j Δθ_j), where Δθ_j is the change in the share of exchange sites held by cation j, taken from `simulate_cation_exchange` at the electrode. Gives σ″(f) and Δσ″ over time.
- `fit_sorbed_surface_sensitivity`: κ_j shared across series, with the κ = 0 (fluid-only) misfit reported alongside.

The transport tool also gained `max_wall_time_s` (default 300 s). A run too stiff to finish now stops with `solver_status = "timeout"` and a warning, instead of stalling (one new test; 14 pass).

**Coupled prediction, κ_Zn fitted with the transport parameters unchanged.** κ_Zn = −0.59 ± 0.03 (shared by both pairs).

| Pair | Agent coupled | Agent fluid only | Paper's model (check) | After 65 h: observed / agent / paper |
|---|---|---|---|---|
| top | **0.136** | 0.331 | 0.146 | −0.34 / −0.26 / −0.40 |
| mid | 0.217 | 0.181 | 0.078 | −0.20 / −0.19 / −0.25 |

- **Top pair:** the agent now matches the data slightly better than the paper's model.
- **Mid pair:** the after-flush level is right, but the decline starts too early. The transport fit has slow Zn exchange (kd_Zn 0.0044), so the Zn share of sites at the mid pair rises steadily from 4 h. The data stay flat until about 35 h, which points to a sharper Zn front arriving later.
- Zn never reaches the outflow, so the outflow cannot place this front; the SIP can. Section 11 fits the Zn exchange parameters to outflow and SIP together.

Figures: `electrical_model/bulk_fluid_and_sip_model.png`, `electrical_model/sip_coupled_zn.png`. Files: `electrical_model/bulk_fluid_and_sip_model.json`, `electrical_model/sip_coupled_zn.json`. Scripts: `validation_scripts/bulk_fluid_and_sip_model.py`, `validation_scripts/sip_coupled_zn.py`.

## 11. Zn exchange fitted to outflow and SIP together (ZnBr2)

**Fit.**
- Free: K_Me, K_Zn, kd_Me, kd_Zn, kprecip_Zn and κ_Zn.
- Held at the independent outflow fit: porosity, dispersivity, s_max, inflow Br.
- Data: the outflow plus Δσ″ at 1 Hz at the top and mid pairs (every second sweep, 0.05 µS/cm per point). No value from the paper's posterior was used.
- Run: 27 evaluations, 13 min, no solver failures, no parameter at a bound.

**Parameters.**
- K_Me 0.0046, K_Zn 0.0010, kd_Me 4.4e-6, kd_Zn 0.036 (8× faster than the outflow-only fit), kprecip 1.0e-7, κ_Zn −0.61.
- Zn now forms a front: it reaches the mid pair at about 30 h, instead of rising steadily from 4 h.

**Δσ″ RMSE vs data (µS/cm):**

| Pair | Agent, joint | Paper's model (check) | After 65 h: observed / agent / paper |
|---|---|---|---|
| top | **0.097** | 0.146 | −0.34 / −0.40 / −0.40 |
| mid | 0.138 | **0.078** | −0.20 / −0.12 / −0.25 |

**Result.**
- **Top pair:** the agent beats the paper's model. The decline during injection and the after-flush level are both reproduced.
- **Mid pair:** the decline now starts at the right time, about 35 h. But the plateau is 0.40 µS/cm against the measured 0.60. This is the fluid-driven amplitude from the pore-scale model with b fitted to m on 0–13 h. The paper's model fits this amplitude freely (its coefficient a).

**Cost.** The outflow Me misfit rises from 0.24 to 1.11 mmol/L (Br is unchanged at 0.80). The exchange parameters that place the Zn front where the SIP needs it fit the Me release less well. So outflow and SIP are in tension under this exchange model, at this weighting. This is not yet a model that fits both.

**Open.**
- The mid-pair amplitude: fit b, or the τ/c held at the reference, to σ″ itself rather than to m.
- The Me–SIP tension: reweight, or let s_max and porosity move with the SIP.

Both need the held-out NaBr/CaBr2 check before acceptance (CLAUDE.md v0.3 rule).

Figure: `electrical_model/sip_coupled_zn_joint.png`. File: `electrical_model/sip_coupled_zn_joint.json`. Script: `validation_scripts/joint_sip_transport_zn.py`.

## 12. Joint fit, version 2, and held-out checks (ZnBr2)

**Changes from section 11.**
- Salinity exponent b free per pair. In section 9 it was fitted to m on 0–13 h; here it is fitted to σ″.
- Porosity and s_max free.
- Each data block (outflow Me, Br, Zn; SIP top; SIP mid) is weighted equally: residuals divided by √n. Previously about 200 SIP points outweighed 11 outflow samples per species.
- Dispersivity and inflow Br stay at the independent outflow fit. No paper posterior value is used.

**Run.** 25 evaluations, 28 min, no solver failures.

**Parameters.**
- porosity 0.586; s_max 0.145 mmol/g (measured CEC 0.120)
- K_Me 0.020, K_Zn 4.3e-4, kd_Me 1.6e-5, kd_Zn 0.050 (at the upper bound, i.e. exchange close to equilibrium), kprecip 3.0e-5
- κ_Zn −0.24
- b_top 0.25, b_mid 0.33

**Fitted pairs, Δσ″ RMSE vs data (µS/cm):**

| Pair | Agent v2 | Agent v1 (§11) | Paper's model (check) |
|---|---|---|---|
| top | **0.072** | 0.097 | 0.146 |
| mid | **0.065** | 0.138 | 0.078 |

- Outflow RMSE (mmol/L): Me 0.43 (v1 1.11, outflow-only fit 0.24); Br 0.82 (0.80); Zn 0, as observed.
- The agent's model now fits both pairs better than the paper's model. Its cost against the outflow-only fit is an Me misfit 0.19 mmol/L larger, which is within the 0.5 mmol/L cation error.

**Held-out 1: ZnBr2 bottom pair (x = 12.15 cm), never used in any fit.**
- The bottom pair's own Cole-Cole fits never resolve τ (peak above the band in every sweep), so τ and c are the top/mid mean.
- m_ref reproduces the bottom pair's own pre-injection σ″(1 Hz), with b set to the top/mid mean.

| Parameter set | RMSE (µS/cm) | After 65 h (observed −0.05) |
|---|---|---|
| Agent, outflow-only fit | 0.215 | −0.11 |
| Agent, joint v1 | 0.153 | −0.00 |
| Agent, joint v2 | **0.120** | −0.01 |
| Paper's model (check, fitted to this pair) | 0.103 | −0.03 |

v2 predicts a pair it never saw nearly as well as the paper's model, which was fitted to it. The remaining gap is the plateau level (0.55 vs 0.60) and the noisy overshoot near 50 h.

**Held-out 2: column parameters transferred to NaBr and CaBr2.**
- Porosity, dispersivity, s_max, K_Me and kd_Me come from each ZnBr2 set.
- Only the species constants are refitted to each experiment's own outflow: K_Na and kd_NaCa for NaBr; K_Ca, K_Mg and kd_NaCa for CaBr2.

| Experiment | Outflow-only | Joint v1 | Joint v2 | Own fit, all free (in-sample) |
|---|---|---|---|---|
| NaBr Na / Me / Br | 0.33 / 0.28 / 0.72 | 0.34 / 0.27 / 0.72 | 0.33 / **0.24** / **0.66** | 0.23 / 0.19 / 0.43 |
| CaBr2 Ca / Mg / Br | **0.19 / 0.11** / 1.19 | 0.19 / 0.11 / 1.19 | 0.30 / 0.18 / **1.08** | 0.13 / 0.09 / 0.55 |

(RMSE, mmol/L.)

- v2's column transfers as well or better to NaBr.
- To CaBr2 it transfers worse for Ca and Mg (+0.11 and +0.07 mmol/L, within the 0.5 cation error) and better for Br.
- Without the species refit (column and species constants carried over as they are) v2 is worse on both experiments. Its smaller s_max does not match species constants that were fitted at s_max 0.32–0.44, so that comparison is not a fair transfer test.

**Assessment.**
- The coupled chain is transport → exchange-site occupancy → pore-scale electrical model.
- It now reproduces the ZnBr2 SIP at all three pairs about as well as the paper's empirical Δσ″ = a·c_Br + p·s_inj, and better at the two fitted pairs.
- It does so with physically interpretable parameters: s_max near the measured CEC; b of 0.25–0.33; a negative κ_Zn, meaning Zn on the exchange sites lowers surface conductance.
- Limits:
  - κ is an empirical link and does not identify the mechanism.
  - kd_Zn is at its bound.
  - τ and c are held at the reference.
  - The CaBr2 transfer is somewhat worse.
  - The standard errors are not reported because consecutive SIP sweeps are correlated.

Figures: `electrical_model/sip_coupled_zn_joint_v2.png`, `electrical_model/heldout_bottom_pair.png`. Files: `electrical_model/sip_coupled_zn_joint_v2.json`, `electrical_model/heldout_coupled.json`, `electrical_model/heldout_transfer.json`. Scripts: `validation_scripts/joint_sip_transport_zn_v2.py` (`REPLOT=<json>` redraws without refitting), `validation_scripts/heldout_coupled.py`, `validation_scripts/heldout_transfer.py`.

## 13. Version 3: τ follows pore-water salinity; electrode-segment averaging tested

**Where v2 still missed** (RMSE by window, µS/cm, agent / paper):

| Window | top | mid |
|---|---|---|
| 5–15 h | 0.102 / 0.031 | 0.028 / 0.043 |
| flush 48–62 h | 0.091 / 0.132 | 0.145 / 0.149 |

**Diagnosis.**
- The flush misfit is a 2–3 h lag of σ″ behind both models at both pairs, not an overshoot. The isolated high points are noise.
- The outflow Br at the flush is timed correctly (modelled 17.5 vs measured 18.0 mmol/L at 53.5 h; 7.7 vs 6.0 at 56.8 h), so the injection timing is not the cause.
- The measured τ is not constant, but the model held it fixed:
  - pre-injection: 0.122 / 0.129 s (top / mid)
  - saline plateau: 0.045 / 0.043–0.055 s, and at mid this happens before Zn arrives
  - flush: up to 0.24 / 0.28 s, with c down to 0.43–0.48
  - after 65 h: 0.95 / 0.89 of the reference
  - So τ follows the pore-water salinity, and Zn on the sites hardly moves it.

**Tool changes** (`tools/sip_column_coupling.py`; schemas `TauSalinityFit`, new fields on `SipColumnPrediction`; 9 new tests; 336 pass):
- `fit_tau_salinity_exponent`: q in τ = τ_ref (σ_w/σ_w,ref)^−q, fitted to a measured τ series. The error is widened for autocorrelation.
- `tau_salinity_exponent` option on both prediction functions (default 0 = old behaviour).
- `electrode_segment_positions` and `predict_sip_over_electrode_segment`: series (harmonic) average of the complex conductivity over the segment a pair measures, with L = A/k from the measured geometric factor (4.8 / 4.5 / 4.2 cm).
- All registered on the MCP server.

**q from the measured τ** (`tau_salinity.py`). Fitted against the transport-model fluid, using in-band sweeps outside the front passages (0–8 h, 48–62 h):
- top 1.18 ± 0.05, mid 1.14 ± 0.09; pooled 1.16 is used.
- This comes from τ, not from σ″, so the σ″ fit remains a test.

**Refit** (same free parameters as v2, q fixed at 1.16), RMSE in µS/cm:

| Version | top | mid | Bottom pair (held out) | NaBr Na / Me / Br (held out) | CaBr2 Ca / Mg / Br (held out) |
|---|---|---|---|---|---|
| v2 | 0.072 | 0.065 | 0.120 | 0.33 / 0.24 / 0.66 | 0.30 / 0.18 / 1.08 |
| **v3, point** | **0.067** | **0.060** | **0.110** | 0.33 / 0.24 / 0.67 | **0.18 / 0.11** / 1.08 |
| v3, segment | 0.067 | 0.063 | 0.110 | 0.33 / 0.22 / 0.65 | 0.29 / 0.17 / 1.05 |
| Paper's model (check) | 0.146 | 0.078 | 0.103 (fitted to it) | — | — |

(Transfer: ZnBr2 column parameters, species constants refitted; NaBr and CaBr2 in mmol/L.)

- **v3 point parameters:** porosity 0.585, s_max 0.141 (CEC 0.120), K_Me 0.027, K_Zn 2.8e-4, kd_Zn 4.0e-4 (no longer at its bound), κ_Zn −0.23, b_top 0.45, b_mid 0.51. Outflow Me 0.44 mmol/L.
- **v3 point is kept.** It is better than v2 on the fitted pairs and on every held-out check. Its CaBr2 transfer is now the best of all sets, so the v2 trade-off is gone.
- **Segment averaging adds nothing** on these data: the fronts are wider than the segments. The tool stays available, and it is exact when the state is uniform.

**Still open.**
- **σ″ lags the fluid by 2–3 h on the flush at both pairs** (mid 48–62 h RMSE 0.129). The paper's model misses it too. It is not timing, not fluid mixing in the segment, and not τ. The measured spectrum broadens then (c 0.43–0.48), which suggests two relaxations coexisting while the surface re-equilibrates more slowly than the water. Testing that needs a kinetic surface term (one more parameter) and held-out support. It is not added here.
- **Top pair 5–15 h is 0.10 µS/cm low.** The model's top plateau cannot rise as high as the data without the mid plateau going too high.
- **Bottom pair plateau** is predicted at 0.55 against 0.60 measured.

Figures: `electrical_model/sip_coupled_zn_joint_v3_q_point.png`, `electrical_model/sip_coupled_zn_joint_v3_q_geometric.png`, `electrical_model/heldout_bottom_pair.png` (all versions). Files: `electrical_model/tau_salinity.json`, `electrical_model/sip_coupled_zn_joint_v3_q_{point,geometric}.json`, `electrical_model/heldout_coupled.json`, `electrical_model/heldout_transfer.json`. Scripts: `validation_scripts/tau_salinity.py`, `validation_scripts/joint_sip_transport_zn_v3.py` (env SEGMENT, TAU_Q, START_JSON, REPLOT), `validation_scripts/heldout_coupled.py`, `validation_scripts/heldout_transfer.py`.

## 14. Surface relaxation time tested for the flush lag (not kept)

**Question.** Is the 2–3 h lag of σ″ behind the fluid on the flush a surface that re-equilibrates more slowly than the water?

**Tool change.** `predict_sip_from_column_state` and `predict_sip_over_electrode_segment` take `surface_relaxation_time_s` (t_s, default 0). Σs relaxes toward its equilibrium value, dΣs/dt = (Σs,eq − Σs)/t_s, solved exactly for inputs linear between samples, so the result does not depend on the sampling. The first time is taken to be at equilibrium. Three tests cover it: zero is the identity and a step decays exponentially; coarse and fine sampling agree; a lag delays the σ″ drop on a flush, and the segment form matches the point form. The suite passes (339 tests).

**Forward scan** (v3 point parameters held, only t_s changed; RMSE in µS/cm, flush window 48–62 h):

| t_s (h) | top | mid | top flush | mid flush |
|---|---|---|---|---|
| 0 (v3) | 0.068 | 0.060 | 0.078 | 0.129 |
| 0.5 | 0.073 | 0.053 | 0.066 | 0.096 |
| 1 | 0.084 | 0.056 | 0.065 | 0.071 |
| 2 | 0.111 | 0.079 | 0.095 | 0.076 |
| 3 | 0.137 | 0.107 | 0.136 | 0.126 |

A 1–2 h lag does remove the mid flush misfit. But the same lag delays the rise on injection and the decline at the top pair, where the data follow the fluid without delay.

**Joint refit (v4: v3 point plus t_s free).** The fit chooses t_s = 0.19 h (11 min), nothing at a bound. Cost falls from 2.27 to 2.24, which is negligible for one added parameter. The other parameters barely move (K_Zn 1.6e-4, kd_Zn 2.7e-4, K_Me 0.019; κ_Zn −0.23, b 0.45 / 0.51).

| Set | top | mid | mid flush | bottom (held out) | NaBr transfer Na / Me / Br | CaBr2 transfer Ca / Mg / Br |
|---|---|---|---|---|---|---|
| v3 point | 0.067 | 0.060 | 0.129 | 0.110 | 0.33 / 0.24 / 0.67 | 0.18 / 0.11 / 1.08 |
| v4 relax | 0.068 | 0.056 | 0.122 | 0.106 | 0.34 / 0.25 / 0.67 | 0.30 / 0.18 / 1.08 |
| Paper's model (check) | 0.146 | 0.078 | 0.149 | 0.103 (fitted to it) | — | — |

**Verdict: not kept; v3 point stays the reference set.**
- **Bottom pair:** v4 improves it slightly (0.110 → 0.106).
- **CaBr2 transfer:** v4 is worse (Ca 0.18 → 0.30). The cause is the shift in K_Me, the same sensitivity v2 showed, not the lag itself.
- **Not decisive:** the gain on fitted and bottom pairs is within what one extra free parameter buys.
- **Tool:** the option stays, with default 0.

**What this shows about the flush lag.** A symmetric first-order surface lag cannot explain it. The data follow the fluid on injection and lag on the flush, so the process is asymmetric. Candidates, untested:
- slower release than uptake at the surface;
- diffusion-limited exchange with less-mobile pore water on dilution (a dual-porosity tail), which the outflow Br might not resolve with 11 samples.

Each would need its own data to tell it apart, such as outflow EC at high time resolution during the flush. Neither is added here.

Files: `electrical_model/sip_coupled_zn_joint_v4_relax.{png,json}`, `electrical_model/surface_relaxation_scan.json`. `electrical_model/heldout_coupled.json`, `electrical_model/heldout_transfer.json` and `electrical_model/heldout_bottom_pair.png` now include v4. Script: `validation_scripts/joint_sip_transport_zn_v4.py` (env TS0_H, START_JSON, REPLOT, MAX_NFEV).

## 15. Robustness checks before the write-up (ZnBr2, v3 point)

Three checks: whether the fit is unique, how much it depends on the fitted frequency, and how it does with fewer pairs. All use the v3 fit settings. Results: `electrical_model/robustness/` (fits, `heldout_eval.json`, `robustness_checks.png`, `frequency_series_v3.png`).

**1. Multi-start and K_Me profile.**
- **Same optimum from every start.** Four random starts (transport constants ×/÷ 10, porosity ± 0.06, s_max ×/÷ 2, κ and b drawn at random) and one neutral start (outflow-only fit, section-10 κ) all reach v3's optimum. Cost is 2.271 in each, with the same parameters to 2–3 digits (K_Zn 3.13–3.15e-4, kd_Zn 3.9–4.3e-4).
- **K_Me is not identified by ZnBr2.** With K_Me held, the cost hardly changes between 0.003 and 0.05:

  | K_Me held at | 0.003 | 0.01 | 0.027 (v3) | 0.05 | 0.15 | 0.5 |
  |---|---|---|---|---|---|---|
  | Cost | 2.284 | 2.277 | 2.271 | 2.283 | 2.563 | 5.325 |
  | CaBr2 transfer Ca / Mg | 0.28 / 0.17 | 0.29 / 0.17 | 0.18 / 0.11 | 0.18 / 0.11 | 0.19 / 0.11 | 0.22 / 0.12 |
  | NaBr transfer Br | 0.64 | 0.65 | 0.67 | 0.69 | 0.76 | 0.98 |

  K_Zn follows K_Me (the ratio stays near 0.012), and σ″ does not change. This flat direction explains the earlier jumps in CaBr2 transfer (v2, v3 segment, v4). Those jumps reflect where K_Me landed, not the quality of the electrical coupling. CaBr2 itself prefers K_Me ≳ 0.03, so a joint ZnBr2 + CaBr2 fit would pin K_Me.

**2. Held-out frequencies.** Only 1 Hz entered any fit. RMSE in µS/cm; the last row is the RMS of the measured change, i.e. the error of predicting no change:

| Pair | Model | 0.1 Hz | 0.32 Hz | 1 Hz | 3.2 Hz | 10 Hz |
|---|---|---|---|---|---|---|
| top | v2 (τ fixed) | 0.16 | 0.11 | 0.07 | 0.16 | 0.35 |
| top | v3 | 0.22 | 0.20 | 0.07 | 0.29 | 0.28 |
| top | no-change baseline | 0.28 | 0.31 | 0.33 | 0.40 | 0.50 |
| mid | v2 | 0.10 | 0.07 | 0.07 | 0.19 | 0.46 |
| mid | v3 | 0.28 | 0.24 | 0.06 | 0.29 | 0.20 |
| mid | no-change baseline | 0.26 | 0.32 | 0.40 | 0.53 | 0.68 |
| bottom | v2 | 0.22 | 0.17 | 0.12 | 0.32 | 0.75 |
| bottom | v3 | 0.43 | 0.38 | 0.11 | 0.20 | 0.17 |
| bottom | no-change baseline | 0.39 | 0.43 | 0.46 | 0.64 | 0.97 |

- **v3 fits only 1 Hz.**
  - Below 1 Hz at mid and bottom it is no better than predicting no change.
  - Above 1 Hz it overshoots by 0.2–0.3.
  - v2 does better below 1 Hz only because its fixed τ happens to keep the low-frequency σ″ rising.
- **The fault is in the spectral model, not the coupling.** The model's τ, dσ and σ0 match the agent's own Cole-Cole fits to the measured spectra closely. For example, top 20–40 h gives τ 0.049 vs 0.045 s and dσ 8.6 vs 7.9 µS/cm. Yet those measured Cole-Cole fits miss the same changes: at mid, 20–40 h, the change at 0.1 Hz is observed +0.37, Cole-Cole fit −0.01, v3 −0.04; at 10 Hz it is +1.00, +1.21, +1.24.
  - The spectra carry a second, broadband component that grows with salinity, and a single Cole-Cole term cannot represent it.
  - The characterization tool also flags τ in each sweep as poorly resolved (standard error ≈ 85 %). The τ-salinity exponent q of section 13 therefore rests on a weak parameter.
- **The comparison with the paper is not affected.** The paper's Δσ″ is also at one frequency. But any claim must be restricted to 1 Hz.

**3. Leave one pair out** (1 Hz; held-out pairs in bold; the paper's model was fitted to all three):

| Fitted on | Top | Mid | Bottom | CaBr2 transfer Ca |
|---|---|---|---|---|
| top + mid (v3) | 0.067 | 0.060 | **0.110** | 0.18 |
| top only | 0.051 | **0.177** | **0.170** | 0.18 |
| mid only | **0.164** | 0.054 | **0.081** | 0.18 |
| Paper's model | 0.146 | 0.078 | 0.103 | — |

- **Converged fits only.** The single-pair fits from the neutral start stopped at the 40-evaluation cap with higher costs (1.41 and 1.11) than the same fits started from v3 (1.33 and 0.98), so the converged runs are reported.
- **b for a held-out pair** is the fitted pair's b.
- **Fitted on mid only,** the model predicts the bottom pair (0.081) better than the paper's model fitted to it, and the top pair about as well (0.164 vs 0.146).
- **Fitted on top only,** it does not carry downstream: it sets the Zn front and late plateau too low at mid and bottom (0.177, 0.170).
- **Net:** the agent's advantage in the main table needs at least the mid pair. With one upstream pair, its held-out errors are about twice the paper's in-sample errors.

**What the write-up can claim.**
- **Fitted pairs:** at 1 Hz, with outflow plus two SIP pairs, the agent's coupled model reproduces Δσ″ better than the paper's model on both fitted pairs, and it is a unique optimum.
- **Held-out pairs:** it predicts the held-out bottom pair about as well as the paper fits it.
- **K_Me:** not identified by ZnBr2 alone.
- **Off 1 Hz:** not reproduced. The single-term Cole-Cole electrical model is the limit there, and the τ-salinity exponent is weakly supported.

**Script changes.**
- `joint_sip_transport_zn_v3.py`: new env options FIX (hold named parameters) and PAIRS (fit a subset of pairs). The defaults reproduce section 13.
- New `heldout_eval.py`: pairs × frequencies, the paper at 1 Hz, and optional transfer.

**Full spectra** (`electrical_model/robustness/spectrum_compare.png`, script `validation_scripts/spectrum_compare.py`). The figure shows σ″ from 0.1 to 1000 Hz at four times (before injection, 10 h, 30 h, 80 h) for all three pairs, with measured spectra, agent v3, the agent's Cole-Cole fit to each spectrum, and the paper's 1 Hz value.
- **Measured shape:** between 0.1 and 10 Hz the measured σ″ is broad and nearly flat, close to a constant phase angle. Both the single Cole-Cole fit (c ≈ 0.65) and the coupled model, which inherits it, are peaked near 1–3 Hz.
  - Below the peak they are too low; around 3–10 Hz they are too high.
  - The mismatch is already there before injection.
  - All curves agree at 1 Hz, where the model was pinned.
- **Change from before injection:** during injection the measured change is broad (mid: about 0.4 at 0.1 Hz rising to 1.0 at 30 Hz). The model's change is a peak near 6 Hz. After the flush, model and data agree from 0.1 to 10 Hz at top and mid.
- **Above 100 Hz,** and at the bottom pair above about 5 Hz, the spectra rise steeply with fluid conductivity. That is instrument or cable coupling, not polarization. Those bands should not be used to judge any electrical model.

**The paper's model across the spectrum** (`electrical_model/robustness/paper_spectrum_compare.png`, `paper_spectrum_rmse.png`, `.json`; script `validation_scripts/paper_spectrum.py`).
- **The paper's model has no spectrum.** Its electrical part (`ionex_sip/pymc_model.py`) is Δσ″ = a·c_tracer + p·s_Zn at 1 Hz only. Its Figure 3 is at 1 Hz, and its Figure 2 truncates spectra at 100 Hz.
- **Two versions are shown:**
  - *As published:* one value at every frequency.
  - *Structure refitted per frequency:* the paper's posterior tracer and sorbed-Zn histories at each electrode, with a(f) and p(f) refitted at every frequency and shared by the three pairs. That is two fitted coefficients per frequency.
  - Check: refitting at 1 Hz recovers the published a = 0.028 (published 0.030) and p = −7.03 (−7.13).
- **RMSE over 0.1–10 Hz** (µS/cm, all sweeps after injection):

  | Pair | Agent v3 (1 Hz parameters) | Paper as published (1 Hz) | Paper structure refitted per f | No change |
  |---|---|---|---|---|
  | top | 0.228 | 0.181 | 0.149 | 0.365 |
  | mid | 0.233 | 0.161 | 0.084 | 0.450 |
  | bottom | 0.282 | 0.243 | 0.159 | 0.580 |

- **Off 1 Hz, the agent v3 is worse than the paper's frequency-independent prediction.** The measured change is broad, so a flat value beats a peaked Cole-Cole term. At 1 Hz the order reverses (top 0.067 vs 0.146).
- **The refitted coefficients point to the fix:**
  - The Zn term p(f) is flat across 0.1–100 Hz (about −7): Zn on the exchange sites lowers σ″ by the same amount at every frequency.
  - The fluid term a(f) rises with frequency, from 0.019 at 0.1 Hz to 0.09 at 100 Hz. Salinity raises σ″ more at high frequency.
  - Both are broadband effects. An agent model with a broadband (constant-phase-like) component, scaled by fluid conductivity and by Zn site share, should be able to reproduce them. The single Cole-Cole term cannot.
- **After the flush** (80 h), the paper's sorbed term overpredicts the drop at top and mid (−0.40 vs −0.30 measured at top). The agent matches the flat late level there between 0.1 and 10 Hz.

## 16. Why the agent fails off 1 Hz, and a feasibility check for a spectral model

**Diagnosis.** The pore-scale model already sums over a lognormal pore-radius distribution, with τ_i = r_i²/(2 D_eff) and m_i = Σs/(σw r_i/3 + Σs). Two things in the current tool collapse that sum into one peaked spectrum:
- the distribution width is fixed at 0.3;
- the result is reduced to a single Cole-Cole term with c fixed at the reference.

The measured spectra need a broad distribution of relaxation times.

**Feasibility check** (`validation_scripts/spectral_feasibility.py`, `electrical_model/robustness/spectral_feasibility.json`; 0.1–50 Hz). The model is a sum of Debye terms over the distribution:
- **Step 1:** mean radius, width and Σs are fitted to the pre-injection spectrum only.
- **Step 2:** at each snapshot, σ0 is taken from the measured value, and two scalars are fitted to the measured change spectrum: a Σs ratio and a τ shift.
- **This is not a prediction.** It asks whether the model form can represent the data.

| | Top | Mid |
|---|---|---|
| Pre-injection spectrum, width fixed at 0.3 | 0.66 | 0.61 |
| Pre-injection spectrum, width free (ln-width 2.19) | 0.08 | 0.08 |
| Change at 10 h: wide + shift (agent v3) | 0.043 (0.328) | 0.038 (0.318) |
| Change at 30 h | 0.018 (0.283) | 0.033 (0.301) |
| Change at 80 h | 0.017 (0.076) | 0.011 (0.035) |

(RMSE in µS/cm, 0.1–50 Hz.)

- **Model form:** a wide distribution plus a salinity τ shift and a Σs change reproduces the full change spectrum to 0.01–0.04 µS/cm. With width 0.3, even the reference spectrum is off by about 0.6.
- **Implied τ shift:** q = 1.3–1.8 during the saline phases. That is consistent with q = 1.16 from the Cole-Cole τ series (section 13), so the τ-salinity physics is supported once the spectrum is broad.
- **Implied Σs change after the flush,** with fluid near the reference and Zn on the sites:
  - top 0.79, against v3's 1 + κθ = 1 − 0.23 × 0.87 = 0.80;
  - mid 0.88, against 1 − 0.23 × 0.5 ≈ 0.89.

  The Zn effect read from whole spectra matches the 1 Hz coupled fit independently.
- **Caveat on the radius values:** the fitted mean radius (1.5 mm) and width are effective values of a relaxation-time distribution given D_eff = 1.3e-9 m²/s. They are not measured pore sizes.

Proposed tool change and validation plan: see the session record. Not yet implemented.

## 17. Version 5: spectral pore-scale model fitted across 0.1–50 Hz

**Tool change** (`Modeling-tool/tools/sip_column_coupling.py`, registered on the MCP server).
- **`calibrate_sip_reference_spectrum`** fits a median radius, ln-width and Σs,ref of a lognormal relaxation-time distribution to a measured reference spectrum. Frequencies above `max_frequency_hz` are excluded and listed in the output as a QC record. Optionally, radius and width can be held at given values.
- **`predict_sip_spectrum_from_column_state`** gives σ″(f, t) as a sum of Debye terms, with:
  - Σs = Σs,ref (I/I_ref)^b (1 + κ Δθ);
  - every relaxation time scaled by (σw/σw,ref)^−q;
  - σ0 = σw/F;
  - an optional surface relaxation time.
- **Tests:** five new ones.
  - A narrow distribution reduces to a single Debye term.
  - Calibration recovers a synthetic spectrum and logs the excluded frequencies.
  - Fixed shape is honoured, and short spectra are rejected.
  - The τ shift tilts the change toward high frequency.
  - A negative κ lowers σ″ at every frequency.
- **Suite:** 346 tests pass.

**Fit** (`validation_scripts/joint_sip_transport_zn_v5.py`).
- **Free parameters:** as v3, plus q.
- **SIP data:** Δσ″ at 0.1, 0.316, 1, 3.16, 10 and 31.6 Hz at top and mid; the other measured frequencies up to 50 Hz are held out.
- **QC band limits:** above 50 Hz at top and mid, and above 5 Hz at the bottom pair, instrument and cable coupling dominate. Those bands are excluded and listed in the json.
- **Calibration:** each pair from its own pre-injection spectrum only, RMSE 0.08 µS/cm. The bottom pair uses the top/mid radius and width, with its own Σs,ref.
- **Uniqueness:** started from v3 and from the neutral outflow-only start, both reach cost 4.727 with the same parameters:

  | Parameter | Value |
  |---|---|
  | porosity | 0.593 |
  | s_max | 0.155 |
  | K_Me | 0.038 |
  | K_Zn | 1.4e-3 |
  | kd_Me | 1.7e-5 |
  | kprecip | 2.9e-5 |
  | κ_Zn | −0.28 |
  | b (top / mid) | 0.42 / 0.51 |
  | q | 1.73 |

  The exception is kd_Zn (1.6e-3 vs 3.5e-2): Zn exchange is at equilibrium above about 1e-3, so kd_Zn is not identified. Nothing ran to a bound, and the outflow fit is unchanged (Me 0.44, Br 0.87).

**Results** (RMSE in µS/cm over all sweeps after injection. Paper columns: as published at 1 Hz, applied to every frequency, and with its structure a(f), p(f) refitted at each frequency to all three pairs):

| Pair | Band | Agent v5 | Paper as published | Paper refitted per frequency | v5 at 1 Hz | v3 at 1 Hz | Paper at 1 Hz |
|---|---|---|---|---|---|---|---|
| top | 0.1–50 Hz | **0.091** (held-out frequencies 0.090) | 0.213 | 0.198 | 0.072 | 0.067 | 0.146 |
| mid | 0.1–50 Hz | **0.096** (0.095) | 0.236 | 0.131 | 0.071 | 0.060 | 0.078 |
| bottom (held out) | 0.1–5 Hz | **0.139** | 0.149 | 0.140 | 0.095 | 0.110 | 0.103 |

- **Across the spectrum:** v5 beats the paper's model at top and mid, including the version refitted per frequency with two extra coefficients at every frequency. The held-out frequencies are fitted as well as the fitted ones.
- **Bottom pair:** never fitted by the agent, it matches the paper's per-frequency refit, which was fitted to it. At 1 Hz it beats the paper for the first time (0.095 vs 0.103).
- **Cost at 1 Hz:** top and mid lose 0.005 and 0.011 against v3, the price of fitting the whole spectrum. Both stay below the paper's model.
- **q = 1.73:** fitted from spectra, in line with the snapshot estimates of 1.3–1.8 (section 16) and the Cole-Cole τ series (1.16).
- **Transfer (species constants refitted):**
  - NaBr: Na 0.32, Me 0.22, Br 0.63, the best of all sets.
  - CaBr2: Ca 0.27, Mg 0.16, Br 1.00, which is worse than v3 (0.18 / 0.11). This is the K_Me / s_max direction ZnBr2 does not constrain (section 15).

**Verdict: v5 replaces v3 as the reference set.** It is the first agent model that reproduces Δσ″ from 0.1 to 50 Hz with one parameter set. The bottom-pair and held-out-frequency checks support it; the CaBr2 transfer does not discriminate.

**Still open.**
- **Low-frequency end during the saline phase:** the model is 0.1–0.2 µS/cm low at 0.1–0.3 Hz. The measured low-frequency change is flatter than any shift of the single distribution gives, and the bottom pair shows it most.
- **Flush lag:** the 2–3 h lag on the flush remains.
- **K_Me:** unidentified without CaBr2 in the fit.

Files: `electrical_model/sip_coupled_zn_joint_v5_spectral.{json,png}`, `electrical_model/robustness/sip_coupled_zn_joint_v5_neutral.json`, `electrical_model/heldout_transfer.json` (now with v5).

## 18. Version 6 test: Zn-dependent and lagged relaxation times (not adopted)

**Diagnosis.** `validation_scripts/spectral_state_inversion.py` held the v5 calibration and fitted a Σs ratio and a τ shift to each sweep's change spectrum. Median per-sweep RMSE was 0.025 / 0.029 / 0.038 µS/cm (top / mid / bot). The spectral form is therefore adequate, and v5's remaining misfit comes from the laws that map the column state to Σs and τ. `compare_state.py` compared the two (`electrical_model/v6_diagnosis/state_vs_v5.png`, `state_regression.json`):

- **Σs:** v5's law follows the spectra closely at top and mid, with residual 0.04 in log.
- **τ shift, top and mid:**
  - shortens further while Zn occupies the sites, by about −0.57 (top) and −1.1 (mid) in log per unit θ_Zn;
  - recovers 2–5 h behind the fluid at the flush;
  - v5's law has neither effect.
- **τ shift, bottom:** shortens only to about 0.6 of its reference, against v5's 0.25. Bottom does not follow the salinity exponent fitted on top and mid.
- **Fluid:** σ0 measured at the electrodes runs about 8 % above the transport model during injection and about 15 % below it after the flush. Outflow EC shows the same pattern (734 µS/cm after the flush vs 808 before).

**v6 model.** τ factor = lag_{t_τ}[(σw/σw,ref)^−q · exp(λ_Zn θ_Zn)]. The two new parameters, λ_Zn and t_τ, are in `predict_sip_spectrum_from_column_state` (`tau_site_sensitivity`, `tau_relaxation_time_s`). An option takes σ0 from the measured σ′ (`measured_sigma0_us_cm`). Tests: 22 coupling tests, 348 in the full suite.

**Fits** (`joint_sip_transport_zn_v6.py`):
- The v5 start and the neutral start both reach cost 3.606, against v5's 4.727. λ_Zn = −0.26, t_τ = 4.7 h, q = 1.83; no parameter is at a bound.
- With measured fluid: cost 3.632, λ_Zn = −0.58, t_τ = 3.6 h, q = 1.55, with the same RMSE pattern. So the fluid mismatch is not what limits the fit.

RMSE in µS/cm (top/mid over 0.1–50 Hz; bottom held out, over 0.1–5 Hz):

| Pair | v5 | v6 | v6, measured fluid | Paper as published | Paper refitted per frequency |
|---|---|---|---|---|---|
| top | 0.091 | **0.074** | 0.074 | 0.213 | 0.198 |
| mid | 0.096 | **0.088** | 0.088 | 0.236 | 0.131 |
| bot (held out) | **0.139** | 0.165 | 0.162 | 0.149 | 0.140 |

By phase, v6 roughly halves the early high-frequency excess at top and mid (0–5 h: 0.188 → 0.110 at top) and removes the bias after the flush. The flush window itself still misfits by 0.12–0.17. At the bottom pair, the 48–62 h window worsens from 0.225 to 0.304.

**Decision.** v6 is not adopted. It improves only the pairs it was fitted on, and it fails the held-out bottom pair, which falls from level with the paper to worse than it (v0.3 rule). The larger q and the Zn term both shorten τ further, and bottom's spectra show less shortening than top/mid. τ's response to salinity therefore differs between pairs and cannot be predicted from the top and mid pairs. Its remaining misfit is the low-frequency level during the saline phase (−0.2 µS/cm), which no shared τ law fixes. **v5 remains the adopted model.** The tool options stay available and default to v5 behaviour.

## 19. Version 7: per-pair τ law, all three pairs fitted

**Why one τ law cannot fit every pair.** From 10 to 35 h, mid and bottom see the same fluid (σw/σw,ref ≈ 2.5) and neither has Zn on its sites. Yet the τ shift read off their spectra is 0.25 (mid) against 0.65 (bottom). No law driven only by fluid and Zn site fraction can produce both. After the flush, bottom's τ overshoots to about 1.36.

**Model.** τ factor = lag_{t_τ}[(σw/σw,ref)^−q_pair · exp(λ_Zn θ_Zn)]:
- Per pair: q_pair and b_pair.
- Shared: λ_Zn and t_τ.
- Bottom keeps the median radius and width from top/mid. It is now **fitted**, so it is no longer a held-out test.
- Tool option: `tau_salinity_exponent_below` in `predict_sip_spectrum_from_column_state`, a separate exponent for fluid fresher than the reference (23 coupling tests).

**Held-out evidence:**
- The flush window 48–62 h was left out of the fit for every pair (`HOLD`, `eval_hold_window.py`).
- So were the frequencies not in FIT_F.
- NaBr/CaBr2 transfer of the column parameters.

**Fits** (`joint_sip_transport_zn_v7.py`; outputs in `electrical_model/v7_per_pair_tau/`):

| Fit | Cost | Notes |
|---|---|---|
| separate exponent below the reference, window held out (two starts) | 3.880 / 3.880 | qdn_top and qdn_bot at bounds (4.0, 0): not identified |
| **one exponent per pair (`tied`), window held out (two starts)** | 3.889 / 3.889 | none at a bound; q = 1.80 / 1.80 / 0.64, λ_Zn −0.31, t_τ 4.5 h |
| `tied`, all times | 6.070 | q = 1.69 / 1.78 / 0.55, λ_Zn −0.40, t_τ 2.8 h, κ −0.29 (kd_Zn at bound, not identified as before) |

The separate below-reference exponent adds nothing (cost 3.880 vs 3.889) and is not identified, so it is dropped. **v7 = the tied form.**

**Band RMSE** (µS/cm, all times; top/mid over 0.1–50 Hz, bottom over 0.1–5 Hz; the frequencies not in FIT_F are within 0.001 of these):

| Pair | v5 | v7 (all times) | Paper as published | Paper refitted per frequency |
|---|---|---|---|---|
| top | 0.091 | **0.076** | 0.213 | 0.198 |
| mid | 0.096 | **0.086** | 0.236 | 0.131 |
| bot | 0.139 (held out) | **0.117** (fitted) | 0.149 | 0.140 |

**Flush window 48–62 h, held out of the v7 fit.** The v5, v6 and paper numbers are in-sample, since those models were fitted on all times:

| Pair | v7 window held out | v7 all times | v5 | Paper as published | Paper refitted per frequency |
|---|---|---|---|---|---|
| top | 0.130 | 0.112 | 0.125 | 0.207 | 0.176 |
| mid | 0.205 | 0.164 | 0.177 | 0.289 | 0.192 |
| bot | 0.234 | 0.210 | 0.225 | 0.248 | 0.256 |

- Without the flush data, v7 predicts the window better than the paper's in-sample fit at top and bottom, but not at mid (0.205 vs 0.192). The window is what sets the τ lag (4.5 h without it, 2.8 h with it).
- Outside the window, v7 trained without it scores 0.058 / 0.062 / 0.089, against v5's 0.083 / 0.074 / 0.118 and the refitted paper's 0.202 / 0.117 / 0.109.

**NaBr/CaBr2 transfer** (column parameters held, species constants refitted; mmol/L):

| Set | NaBr Na | NaBr Me | NaBr Br | CaBr2 Ca | CaBr2 Mg | CaBr2 Br |
|---|---|---|---|---|---|---|
| v5 | 0.320 | 0.218 | 0.626 | 0.269 | 0.160 | 0.996 |
| v7 all times | 0.319 | 0.212 | 0.602 | 0.250 | 0.149 | 0.946 |
| v7 window held out | 0.322 | 0.229 | 0.676 | 0.180 | 0.107 | 1.098 |

v7 transfers as well as v5 or slightly better.

**What remains:**
- **Bottom pair, saline phase:** its change spectrum is flat over 0.1–1 Hz and rises above 1 Hz. The relaxation-time distribution borrowed from top/mid cannot make that shape, so v7 is about 0.15 µS/cm high at 1 Hz while fitting 0.1 Hz. Bottom's own calibration is limited to ≤5 Hz, which leaves its shape unconstrained.
- **Flush window:** still the largest misfit for every model, including the paper's.

**Interpretation.** The salinity exponent of τ is 1.7–1.8 at top/mid and 0.55–0.64 at bottom. That is a property of each pair's volume, which the data cannot explain from the fluid or site state. It is fitted, not predicted.

## 20. Two pore populations for the reference spectrum (tested, not adopted)

**Why tested.** With one lognormal radius population, the pre-injection σ″ calibration misses by about 0.08 µS/cm per pair. That is as large as v7's whole case-study error. The measured reference is flat over 0.1–10 Hz, which one population cannot follow.

**Change.**
- `calibrate_sip_reference_spectrum(n_populations=2)` adds a second lognormal population: 6 parameters, 30 seeded starts, a hard cap.
- `predict_sip_spectrum_from_column_state` uses it.
- New test in `test_sip_column_coupling.py`. The Modeling suite passes (350 tests).
- In `joint_sip_transport_zn_v7.py`, `NPOP=2` calibrates every pair on its own, the bottom included.
- Outputs: `electrical_model/v8_two_population/`.

**Reference fit (pre-injection spectrum, µS/cm):**

| Pair | 1 population | 2 populations |
|---|---|---|
| top | 0.079 | 0.003 |
| mid | 0.080 | 0.003 |
| bottom | 0.082 (shape from top/mid) | 0.008 (own shape) |

**Case fit**: v7 structure with the tied τ law, from two starts (the v7 solution, and the v6 start):

| Fit | Cost: v7 | Cost: 2 populations (both starts) | Band RMSE top / mid / bottom: v7 | Band RMSE: 2 populations |
|---|---|---|---|---|
| window 48–62 h held out | 3.889 | 5.881 | 0.073 / 0.097 / 0.122 | 0.086 / 0.114 / 0.125 |
| all times | 6.070 | 7.71 | 0.076 / 0.086 / 0.117 | 0.086 / 0.104 / 0.121 |

The salinity exponent of τ goes to its bounds: q_mid = 4 (upper), q_bot = 0.

**Why it fails.** The fitted "two populations" are mostly one very broad distribution: top and mid have medians within 0.3 ln-units, with widths 1.6–2.7. A uniform shift of every relaxation time then barely changes the spectral shape. The measured change spectra (§17) change shape strongly, so the fit pushes q to its bounds and still fits worse.

A better reference does not give better predicted changes. The limitation is the uniform τ scaling, not the reference shape.

**Decision.** Not adopted; v7 (§19) stays the final case fit. The option stays in the tool (default 1 population) for spectra it suits.

**Possible next test.** Let salinity act on one population only (a per-population τ law). That is another change to the model's structure, and needs the same held-out evaluation before it is adopted.

## 21. τ shift on one pore population only (tested, not adopted)

**Change.**
- `predict_sip_spectrum_from_column_state(tau_shift_population=1|2)`: with a two-population calibration, the salinity and Zn τ law moves only that population's relaxation times.
- New test added; 25 coupling tests pass.
- Script switch `TAU_POP`. Fits started from the v7 solution, `MAX_NFEV=40`.
- Outputs: `electrical_model/v9_population_tau/`.

**Case fit.** Population 1 has the smaller median radius.

| Fit | Cost | Band RMSE top / mid / bottom (µS/cm) | Parameters at a bound |
|---|---|---|---|
| v7, window held out | 3.889 | 0.073 / 0.097 / 0.122 | none |
| population 1 only, window held out | 18.13 | 0.165 / 0.207 / 0.123 | all q, λ_Zn, lag |
| population 2 only, window held out | 6.107 | 0.095 / 0.115 / 0.125 | kd_Zn, q_bot |
| v7, all times | 6.070 | 0.076 / 0.086 / 0.117 | kd_Zn |
| population 1 only, all times | 19.00 | 0.168 / 0.200 / 0.121 | kd_Zn, all q, λ_Zn, lag |
| population 2 only, all times | 7.728 | 0.093 / 0.101 / 0.126 | kd_Zn |

**Decision.** Not adopted. Restricting the shift does not recover what the broad two-population reference loses. Together with §20: within this model family, a one-population reference with a uniform per-pair τ law (v7) predicts the change spectra best, even though it fits the reference spectrum itself less well.

v7 stays final.

## 22. Effluent analyses vs effluent EC (data consistency)

`fluid_state_from_conductivity` gained `composition_mmol_l`: the ion recipe is scaled to the measured EC. Applying PHREEQC to the 32 ZnBr2 effluent analyses shows:

- **Conductivity.** The analyses predict 1.38× the measured EC (median; NO3 set to balance charge). With the measured NO3 the factor is 1.9×; with the MP-AES cations, 1.43×.
- **Nitrate.** The measured NO3 leaves a charge imbalance of about −50%.
- **Ionic strength.** With the analysis as the recipe, the tool's ionic strength is 29% from the analysis value (median), against 54% for the NaCl assumption.

**Consequence.** The ion analyses and the EC meter disagree by about 40%, and no recipe can reconcile them. The background ionic strength I0 = 19.3 mmol/L used in the fits comes from the analyses, so it carries the same excess. That is a data limitation, not a model one; Fig. 4b shows it.

### 22b. The EC meter, not the analyses

**PHREEQC is right.** With the wateq4f database it reproduces the conductance standards within 1–3%: 10 mM KCl gives 1397 against 1413 µS/cm; 1 mM KCl gives 146 against 147; 5 mM CaCl2 gives 1204 against 1182.

**Two independent compositions put the meter low.**

| Water | PHREEQC (µS/cm) | Measured (µS/cm) |
|---|---|---|
| Analysed background inflow | 1043 | 809–891 |
| Prepared injection recipe (ZnBr2 10.2 mM in background) | 2900 | about 1900 (effluent plateau) |

**Meter factor.** A factor of 1.357 was estimated from the 4 pre-injection effluent samples only. On the other 28 samples it reproduces the PHREEQC EC of the analyses to 4.7% (median).

**Effect on the ionic-strength error** (held-out samples, median):

| Approach | Error |
|---|---|
| NaCl assumed, EC as read | 54% |
| Ion recipe, EC as read | 30% |
| Ion recipe, EC × 1.357 | 5% |

Fig. 4b shows this.

**Implication, not yet propagated.** The effluent EC values (and REF_FLUID = 808 µS/cm, the EC relation, and the effluent checks in Fig. 4a) read about 27% low. The SIP coupling mostly uses conductivity ratios, which cancel. But Σs/σw, the formation factor and the fluid-versus-effluent checks scale with it, so the case fit should be rerun with corrected EC before it is final.

### 22c. Case fit rerun with the corrected EC (METER = 1.357)

The v7 structure was refitted from the v7 solutions with `METER=1.357`. Outputs: `electrical_model/v10_meter/`.

| Fit | Cost | Band RMSE top / mid / bottom (µS/cm) | Outflow RMSE Ca+Mg, Br (mmol/L) |
|---|---|---|---|
| Window held out | 3.889 | 0.073 / 0.097 / 0.122 | 0.443, 0.815 |
| All times | 6.070 | 0.076 / 0.086 / 0.117 | 0.436, 0.921 |

Both are identical to v7. A constant meter factor cancels: the fluid enters as ratios to the reference, and the reference calibration absorbs the scale in Σs and F. The held-out results are therefore unchanged, and so are Figs. 5–8.

**What does change.**
- Absolute fluid conductivities: the reference becomes 1096 µS/cm instead of 808.
- The apparent formation factor: 3.16 / 3.16 / 2.58 instead of 2.33 / 2.33 / 1.90.
- Fig. 4a and the network tuning (Fig. 4g–h) were updated.

**What doesn't change.** The bulk-derived plateau fluid is still about 15% above the effluent EC, because both scale by the same factor. That gap is not a meter effect.

### 22d. Fig. 4a: bulk-derived pore fluid against the effluent analyses

The meter EC dips to 2080–2300 µS/cm (corrected) at 10–35 h, while the inflow, the effluent Br (about 21–23 mM) and Ca+Mg (about 13.7 mM) stay flat. The EC computed by PHREEQC from the same samples' analyses stays at about 2700 µS/cm, so the dip is in the meter readings or sample handling.

Using the analysis-based EC as the independent check (±4.7%, from the held-out meter test), the plateau checks of `fluid_from_bulk_conductivity` pass 9/9, against 0/9 with the meter. The bulk-derived fluid is 2590–2750 µS/cm.

The earlier "15% above effluent" was a meter artefact, not a column effect.

## 23. Cole-Cole-shaped radius distribution (tested, not adopted)

`calibrate_sip_reference_spectrum(distribution="cole_cole")` replaces the lognormal radius distribution with the Cole-Cole relaxation-time distribution. Its exp(-c|ln τ|) tails are heavier. `ln_width` then holds c. Tests check the grid against the analytic 1/(1+(iωτ0)^c) response to within 3e-3, and check recovery of a known c and r0. While adding it, the Debye amplitude was rewritten as 3Σs/(σw r), algebraically equal to m/(1−m), to stay finite at tiny radii. The Modeling suite passes: 359 tests.

Reference fit (top / mid / bot, bot borrows the shape): RMSE 0.036 / 0.036 / 0.087 µS/cm vs lognormal 0.079 / 0.080 / 0.101. The median radius is about 150 µm (c = 0.54), vs 1.5 mm.

Case refit, same recipe as v10 (`DIST=cole_cole`, outputs in `electrical_model/v11_cole_cole/`): held-out cost 10.0 vs 3.89; all-data cost 11.9 vs 6.07. Not adopted.

Across §20, §21 and §23, every variant that fits the reference spectrum better predicts the change spectra worse (lognormal 3.9, two populations 5.9, Cole-Cole 10.0 held-out). The change spectra, not the reference shape, constrain the relaxation-time law. Fig. 4e shows this trade-off.

### 23b. Fig. 4i: compare relaxation times by σ″ weight, not pore count

Each radius adds w·3Σs/(σw r) to σ″, so the spectrum sees pores weighted by 1/r. For a lognormal of width s in ln r, that weighting moves the median by −s². With s = 2.19 (mid), the σ″-weighted peak is at τ ≈ 10^−1.2 s. The pore-count peak is at 10^2.9 s. 52% of the σ″ weight lies inside the measured band (0.1–50 Hz). The 2D network's pores (also 1/r weighted) sit at about 10^−0.7 s.

The earlier panel compared pore-count weights and showed a 3.6-decade mismatch. That came from the weighting, not the model. The network's pore size (44 µm) is still illustrative: the publication's data give porosity (OM01: 0.604; the transport fit finds 0.598), sand/OM fractions and CEC, but no grain-size distribution.

## 24. Reference calibration: uncertainty weighting and joint shape fit

**(a) Weighting by measurement sd** (`calibrate_sip_reference_spectrum(sigma_imag_std_us_cm=...)`, sd across the 25 pre-injection sweeps). The shape barely moves: r 1.48–1.65 mm, width 2.20–2.21, against 1.47–1.48 mm and 2.19. Reference RMSE 0.087 / 0.085 / 0.103 µS/cm. The misfit is 3–4 sd at every pair, so it is structural, not a weighting effect. No case refit; not adopted.

**(b) Shape fitted jointly** (`FREE_SHAPE=1`: shared median radius and width plus Σs,ref per pair are fitted with the transport and change spectra; the pre-injection spectrum is one more block normalised like them). Outputs are in `electrical_model/v12_joint_shape/`. The start cost equals v10 plus the reference block (8.47 = 3.89 + 4.58), which checks the setup.

| | v10 | v12 joint |
|---|---|---|
| prediction cost, hold / all | 3.889 / 6.070 | 3.814 / 5.961 |
| held-out-frequency RMSE top/mid/bot (hold) | 0.073 / 0.097 / 0.122 | 0.072 / 0.096 / 0.122 |
| reference RMSE top/mid/bot | 0.079 / 0.080 / 0.101 | 0.081 / 0.081 / 0.095 |
| median radius, width | 1.48 mm, 2.19 | 2.03 mm, 2.26 |

The joint optimum lies next to the sequential one: every metric changes by 2% or less. The remaining Fig. 4e misfit is the limit of a one-population lognormal that also has to predict the change spectra. It is not an artefact of fitting the reference first.

**(c) Can a KK check justify a lower frequency band?** No. `run_kk_test` (Characterization-tool, the core of `run_kk_check`) was run on each of the 25 pre-injection sweeps per pair. The measured σ″ minus the KK-consistent σ″ stays within about 0.02 µS/cm at every frequency, against a sweep-to-sweep sd of 0.02–0.08. There is no trend at 10–50 Hz. Only isolated frequencies exceed 3 standard errors (mid 10 and 100 Hz, bot 158 Hz). The tool's flagged outliers are scattered from 1 to 80 Hz, and its valid window ends anywhere from 5 Hz to 1000 Hz depending on the sweep. The 10–50 Hz roll-off is therefore KK-consistent; a causal artefact such as cable coupling cannot be ruled out, but nothing justifies excluding it. The bands stay as they are (top/mid 50 Hz, bot 5 Hz) and no refit was run.

Conclusion for Fig. 4e: the remaining reference misfit (3–4 sweep sd; RMSE 0.08 / 0.08 / 0.10 µS/cm) is the limit of the one-population lognormal that also has to predict the change spectra (§20, §21, §23, §24a–c). It is reported as a limitation.
