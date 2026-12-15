# Re-score, 2026-11-12

The live run reported 45/46: "budget uses Seigel chargeability, not the peak ratio" failed.
All 15 budget inputs were the series fit's Seigel m; the agent wrote day 30's 0.004404 as
0.0044 (0.10% off), and the check's fixed 0.1% tolerance rejected it. The check now compares
each value at the precision the agent wrote it (`_same_at_precision` in live_regression.py).

Re-scored from this folder's saved reply with the corrected check: apatite_time_series 22/22,
so 46/46 overall. Run 20261111T234112Z, re-scored the same way, is unchanged (its five
failures are the agent's route and the robustness-tool fault fixed before this run).
