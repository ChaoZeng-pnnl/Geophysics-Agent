# Live regression 20261112T005515Z

## follow_up_turn: 8/8 passed

| | check | detail |
|---|---|---|
| PASS | agent answered both turns | 17s, 1 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 1 calls failed |
| PASS | answer is not truncated | ends with 'pper bound on measurement repeatability.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls characterization__series_reproducibility | 1 successful call(s) |
| PASS | follow-up answer names the scatter | Yes. In `col32_1mMNaCl` the run-to-run scatter in chargeability is about **8.7 t |

## col32_calibration: 16/16 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 40s, 6 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 6 calls failed |
| PASS | answer is not truncated | ends with '. The numbers above are the full result.' |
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

## apatite_time_series: 21/22 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 270s, 31 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 31 calls failed |
| PASS | answer is not truncated | ends with 'rked as the exponent-calibration stages.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls characterization__fit_sigma_imag_series | 1 successful call(s) |
| PASS | calls characterization__get_digitized_series | 1 successful call(s) |
| PASS | calls modeling_confounder_budget | 3 successful call(s) |
| PASS | calls modeling_fit_forward_to_stages | 2 successful call(s) |
| PASS | calls modeling_fit_surface_salinity_exponent | 1 successful call(s) |
| PASS | no constant-flow time axis for a column with a static period | reconcile calls 0, mapped fits 0 |
| PASS | fluid supplied per stage from the protocol or bulk sigma' | 2 of 2 fits |
| PASS | the pre-injection and static stages get a fluid state | up to 5 stages with fluid |
| PASS | exponent calibrated across the injection step | 1 of 1 fits use pre and day7 |
| PASS | well-determined exponents lie in the double-layer range 0-0.5 | b = [0.26] |
| PASS | fluid-only verdict uses the fitted exponent | 1 call(s) |
| **FAIL** | budget uses Seigel chargeability, not the peak ratio | 15 values passed |
| PASS | calls modeling_fluid_only_chargeability | 4 successful call(s) |
| PASS | forward fit holds D_eff | 2 of 2 |
| PASS | held D_eff never reported as recovered | 0 fit(s) |
| PASS | no nested timeline re-sent to the estimator | 0 call(s) |
