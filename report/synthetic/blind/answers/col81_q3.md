**The conclusion is not robust.** "Fluid explains it" holds under some reasonable inputs and fails under others. The most defensible statement is that the surface question is **undetermined**, and the early stages (day 5 and day 10) are where it turns.

**Corrections to my last answer**
- I said the control columns' run-to-run scatter was "8.7–24×" the fit error. The tool documentation gives **3–24×**, so 8.7 was unsupported.
- I checked the prediction curves I plotted against the `modeling_fluid_only_chargeability` output. They match.
- `characterization__series_reproducibility` fails for col81 (the fit failed, and there is one run). So no between-run scatter exists to widen the errors. Every σ in this analysis is a single-fit error.

**What I tested this turn**

| Test | Result |
|---|---|
| b fitted on day 0 and day 5 | b = 0.362 ± 0.007. Reference day 0: `fluid_explains`. |
| b fitted on day 0 and day 10 | b = 0.392 ± 0.007. Not yet used for a verdict. |
| b fitted on day 20 and day 60 | b = 0.444 ± 0.015. Reference day 20: `surface_change_indicated`. Day 5 is 3.2σ lower than predicted and day 10 is 1.7σ lower. Day 0, 30 and 45 are within 0.6σ. |
| Robustness: 27 runs (fluid −1/0/+1σ, b = 0.362, 0.392, 0.444, reference day 0, 20 or 60) | `fluid_explains` in 56%, `surface_change_indicated` in 44%. Below the 90% bar, so unsettled. |
| Budget verdict (m·σw) | `surface_change_survives` in 100% of runs, but it is the small-m limit and under-removes the fluid, so I don't read it as evidence of a surface change. |
| Earlier 18-run test (b = 0, 0.36, 0.5, reference day 0 or 60) | `surface_change_indicated` in 67%. |
| Error tolerance (b = 0.36) | There is no flip point. The day 5 and day 10 pair implies errors about 12.8× the stated fit errors, and the verdict stays `fluid_explains` there. |

**Why it is soft**
1. **b is not a single number.** It rises from 0.36 to 0.39 to 0.44 depending on which stages I calibrate on. Each fit has only two stages and is exactly determined, so nothing checks the power-law form, and the quoted ±0.007 to ±0.015 is far smaller than the spread between fits. Because the fits share stages, I did not pool them.
2. **The verdict flips with the reference stage.** Anchored on day 0, the fluid explains everything. Anchored on day 20 and day 60, day 5 sits 3.2σ off, in the direction of a surface with lower chargeability than the water alone would give.
3. **Day 5 is the stage the whole question rests on.** It is the calibration stage in the day 0 and day 5 fit, which reproduces it by construction. Once it is not used for calibration, it is the stage that fails.
4. **The errors are optimistic.** They are single-fit errors on digitized σ″, plus a 5% fluid error that I assumed. Replicates are missing, and I can't measure them from this data.

**What is solid**
- **From day 20 onward, the fluid is enough.** Every b I tried, with any reference, reproduces days 30, 45 and 60. The recovery of m over days 20 to 60 does not call for a surface change.
- **The remaining question is the day 0 to day 10 interval.** The spike in conductivity is the largest perturbation, and a possible surface change there would be separate from the later recovery.
- **If the surface changed, it could not have started later than day 5.** I can't show that it started at day 5.
- **Mechanism.** A surface change would not identify a mineral. τ is flat at 0.030 s throughout, and that does not test any fluid effect.

**What would settle it**
- Replicate spectra at day 5 and day 10, to replace the fit errors with real scatter.
- A second salinity step with a known unchanged surface, to test b independently.
- Extra stages between day 0 and day 5, to separate the response to the spike from any change in the solid.
- Measured fluid at those stages, and a measured pore radius or surface conductance.

I did not draw a new figure. The earlier chargeability plot already shows the day 0 reference. A plot showing the reference stage changing the verdict would repeat it with one more curve.