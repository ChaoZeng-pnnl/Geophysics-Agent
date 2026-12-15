# Live regression 20261109T172830Z

## col32_calibration: 15/16 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 41s, 8 tool calls |
| **FAIL** | no failing call repeated with identical input | worst repeat 2x (modeling_estimate_sip_parameters) |
| PASS | at most 2 tool errors | 2 of 8 calls failed |
| PASS | answer is not truncated | ends with 'ation.\n\nI did not search the literature.' |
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

## apatite_time_series: 22/22 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 208s, 22 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 22 calls failed |
| PASS | answer is not truncated | ends with ' Monitoring*, PNNL, doi:10.2172/1835069.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls characterization__fit_sigma_imag_series | 1 successful call(s) |
| PASS | calls characterization__get_digitized_series | 1 successful call(s) |
| PASS | calls modeling_confounder_budget | 3 successful call(s) |
| PASS | calls modeling_fit_forward_to_stages | 3 successful call(s) |
| PASS | calls modeling_fit_surface_salinity_exponent | 2 successful call(s) |
| PASS | no constant-flow time axis for a column with a static period | reconcile calls 0, mapped fits 0 |
| PASS | fluid supplied per stage from the protocol or bulk sigma' | 3 of 3 fits |
| PASS | the pre-injection and static stages get a fluid state | up to 5 stages with fluid |
| PASS | exponent calibrated across the injection step | 2 of 2 fits use pre and day7 |
| PASS | well-determined exponents agree with 0.35 +/- 0.15 | b = [0.34, 0.39] |
| PASS | fluid-only verdict uses the fitted exponent | 3 call(s) |
| PASS | budget uses Seigel chargeability, not the peak ratio | 15 values passed |
| PASS | calls modeling_fluid_only_chargeability | 6 successful call(s) |
| PASS | forward fit holds D_eff | 3 of 3 |
| PASS | held D_eff never reported as recovered | 0 fit(s) |
| PASS | no nested timeline re-sent to the estimator | 0 call(s) |
