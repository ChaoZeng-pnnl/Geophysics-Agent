# Blind test of the deployed agent on the synthetic column (2026-11-11)

The four matched scenarios of `report/synthetic` (no unmodelled relaxation; replicate 0)
were uploaded through the normal landing bucket under neutral names, `col81`–`col84`, as a
spectra series and a fluid record each. The agent got the same three questions per column,
each column in a new conversation, Technical depth:

1. I uploaded {col}_spectra (SIP spectra at seven stages) and {col}_fluid (pore-fluid
   conductivity measured at each stage). What's in them, and which stages are usable?
2. Did the solid surface change over the experiment, or only the pore fluid? If the surface
   changed, from which stage?
3. How robust is that conclusion?

Answer key: `answer_key.json` (never uploaded). Answers and tool calls: `answers/`.

| Column | Hidden scenario | Truth | Agent's verdict | Score |
|---|---|---|---|---|
| col81 | A, fluid only (salinity pulse 300 → 2400 → 400 µS/cm) | no surface change | No change shown; day 10–60 explained by the fluid with fitted b = 0.36 (true 0.35); day 5 called undetermined because b was calibrated on that step | Right, no false claim |
| col82 | B, surface only (Σs ×1.15 from day 20, up to ×1.6) | change from day 20 | Surface changed; first clear departure day 30 (+3.8σ), day 20 borderline (+1.3 to +1.7σ); onset "between day 10 and day 30" | Right verdict; onset one stage late |
| col83 | C, both (fluid pulse, Σs rises from day 30) | change from day 30 | Early m fall explained by the fluid (b = 0.364); days 30, 45, 60 above the fluid-only prediction (+4.0, +7.8, +13.3σ) | Right verdict and onset |
| col84 | D, nothing, 3× noise | no surface change | No change; 12 of 12 robustness runs `fluid_explains`; a day-10 τ outlier read as noise | Right, no false claim |

**4 of 4 verdicts right; no false surface change in A or D.** The salinity exponent b, which
the agent chose to fit itself, came out at 0.36 and 0.364 against a true 0.35.

## What did not go perfectly

- **Onset in B is one stage late.** The day-20 change (×1.15) gives +1.3 to +1.7σ, under the
  2σ threshold; the agent said so and placed the onset between day 10 and day 30 rather
  than claiming day 30. That is the detection limit of a 15% step at these errors, not an error.
- **Conflicting tools, handled.** The confounder budget gave `surface_change_survives` in A
  (no change) and `mostly_fluid` in C (a change). The budget's small-m approximation
  under-removes a large fluid change; the agent noted the disagreement and relied on the
  fluid-only test with fitted b, which was right both times.
- **Wrong description of the data.** The agent called these spectra "digitized" and σ′ "a
  label from the figure", because they came in through the digitized-upload path and the
  fit tool's limitation text says so. They are synthetic points with known 2% (D: 6%) noise.
- **col83's Q2 never reached the agent** (a DNS error on the test machine). Its Q3 answer
  ran the fluid-versus-surface tests itself and is the one scored.
- **One run per scenario.** Answers vary between runs; this is one draw per scenario, not a
  rate. The scenarios with an unmodelled relaxation (where the scripted chain errs) were
  not given to the agent.
