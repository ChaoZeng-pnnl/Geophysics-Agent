# Live regression 20261107T004420Z

## col32_calibration: 16/16 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 33s, 6 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 6 calls failed |
| PASS | answer is not truncated | ends with ', while τ and m stayed within about 10%.' |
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

## apatite_time_series: 15/19 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 225s, 26 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 26 calls failed |
| PASS | answer is not truncated | ends with 'asurements`, so this list is not ranked.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls characterization__fit_sigma_imag_series | 1 successful call(s) |
| PASS | calls characterization__get_digitized_series | 1 successful call(s) |
| **FAIL** | calls modeling_reconcile_time_axis | 0 successful call(s) |
| PASS | calls modeling_confounder_budget | 6 successful call(s) |
| PASS | calls modeling_fit_forward_to_stages | 5 successful call(s) |
| **FAIL** | confounder verdicts match the replay | ['mostly_fluid', 'mostly_fluid', 'mostly_fluid', 'mostly_fluid', 'surface_change_survives', 'surface_change_survives'] |
| **FAIL** | chargeability fold changes within 5% | [6.052, 7.234, 7.234, 7.718, 13.912, 29.37] |
| PASS | budget uses Seigel chargeability, not the peak ratio | 26 values passed |
| PASS | calls modeling_fluid_only_chargeability | 5 successful call(s) |
| **FAIL** | calls modeling_timeline_sensitivity | 0 successful call(s) |
| PASS | forward fit holds D_eff | 5 of 5 |
| PASS | held D_eff never reported as recovered | 0 fit(s) |
| PASS | no nested timeline re-sent to the estimator | 0 call(s) |
