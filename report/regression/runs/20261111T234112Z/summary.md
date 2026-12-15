# Live regression 20261111T234112Z

## follow_up_turn: 8/8 passed

| | check | detail |
|---|---|---|
| PASS | agent answered both turns | 17s, 1 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 1 calls failed |
| PASS | answer is not truncated | ends with ' overstate residuals by roughly 9 times.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls characterization__series_reproducibility | 1 successful call(s) |
| PASS | follow-up answer names the scatter | Yes. Run-to-run scatter in chargeability is about 8.7 times the single-fit error |

## col32_calibration: 16/16 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 50s, 7 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 7 calls failed |
| PASS | answer is not truncated | ends with 'd values and a band of ±1 between-run σ.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls modeling_column_calibration | 1 successful call(s) |
| PASS | calls modeling_compare_sip_prediction_to_observation | 1 successful call(s) |
| PASS | finds the col32 calibration |  |
| PASS | passes the calibration block unchanged | 1 of 1 forward calls carry all 5 inputs |
| PASS | compares the spectrum tau (tau_peak_s), not tau_mean_s | predicted_tau_s = 0.0024463459 |
| PASS | tau_s within 1 sigma | -0.4612 sigma |
| PASS | tau_s weighted by between-run scatter | between_run |
| PASS | chargeability within 1 sigma | -0.343 sigma |
| PASS | chargeability weighted by between-run scatter | between_run |
| PASS | verdict consistent | consistent |

## apatite_time_series: 17/22 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 249s, 30 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 1x (modeling_stage_fluid_robustness) |
| **FAIL** | at most 2 tool errors | 3 of 30 calls failed |
| PASS | answer is not truncated | ends with 'lid-phase XRD or SEM for phase identity.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls characterization__fit_sigma_imag_series | 1 successful call(s) |
| PASS | calls characterization__get_digitized_series | 1 successful call(s) |
| PASS | calls modeling_confounder_budget | 1 successful call(s) |
| PASS | calls modeling_fit_forward_to_stages | 3 successful call(s) |
| **FAIL** | calls modeling_fit_surface_salinity_exponent | 0 successful call(s) |
| PASS | no constant-flow time axis for a column with a static period | reconcile calls 0, mapped fits 0 |
| PASS | fluid supplied per stage from the protocol or bulk sigma' | 3 of 3 fits |
| PASS | the pre-injection and static stages get a fluid state | up to 5 stages with fluid |
| **FAIL** | exponent calibrated across the injection step | 0 of 0 fits use pre and day7 |
| **FAIL** | well-determined exponents lie in the double-layer range 0-0.5 | b = [] |
| **FAIL** | fluid-only verdict uses the fitted exponent | 0 call(s) |
| PASS | budget uses Seigel chargeability, not the peak ratio | 2 values passed |
| PASS | calls modeling_fluid_only_chargeability | 3 successful call(s) |
| PASS | forward fit holds D_eff | 3 of 3 |
| PASS | held D_eff never reported as recovered | 0 fit(s) |
| PASS | no nested timeline re-sent to the estimator | 0 call(s) |
