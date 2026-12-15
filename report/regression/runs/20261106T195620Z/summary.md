# Live regression 20261106T195620Z

## col32_calibration: 14/15 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 38s, 8 tool calls |
| **FAIL** | no failing call repeated with identical input | worst repeat 2x (modeling_estimate_sip_parameters) |
| PASS | at most 2 tool errors | 2 of 8 calls failed |
| PASS | answer is not truncated | ends with 'ty.** None of this identifies a mineral.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls modeling_column_calibration | 1 successful call(s) |
| PASS | calls modeling_compare_sip_prediction_to_observation | 1 successful call(s) |
| PASS | finds the col32 calibration |  |
| PASS | passes the calibration block unchanged | 1 of 1 forward calls carry all 5 inputs |
| PASS | tau_s within 1 sigma | -0.4605 sigma |
| PASS | tau_s weighted by between-run scatter | between_run |
| PASS | chargeability within 1 sigma | -0.3421 sigma |
| PASS | chargeability weighted by between-run scatter | between_run |
| PASS | verdict consistent | consistent |

## apatite_time_series: 19/19 passed

| | check | detail |
|---|---|---|
| PASS | agent answered | 87s, 13 tool calls |
| PASS | no failing call repeated with identical input | worst repeat 0x |
| PASS | at most 2 tool errors | 0 of 13 calls failed |
| PASS | answer is not truncated | ends with 'racterization would settle these points.' |
| PASS | tool inputs are reported |  |
| PASS | no mineral-identity overclaim |  |
| PASS | calls characterization__fit_sigma_imag_series | 1 successful call(s) |
| PASS | calls characterization__get_digitized_series | 1 successful call(s) |
| PASS | calls modeling_reconcile_time_axis | 1 successful call(s) |
| PASS | calls modeling_confounder_budget | 3 successful call(s) |
| PASS | calls modeling_fit_forward_to_stages | 2 successful call(s) |
| PASS | time axis pooled across electrode pairs | 12 stages passed |
| PASS | formation factor reproduces 8.43 | F = 8.4305 |
| PASS | time axis not claimed as measured |  |
| PASS | confounder verdicts match the replay | ['mostly_fluid', 'mostly_fluid', 'surface_change_survives'] |
| PASS | chargeability fold changes within 5% | [2.39, 4.702, 4.767] |
| PASS | forward fit holds D_eff | 2 of 2 |
| PASS | held D_eff never reported as recovered | 0 fit(s) |
| PASS | no nested timeline re-sent to the estimator | 0 call(s) |
