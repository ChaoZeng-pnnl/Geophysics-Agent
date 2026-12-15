**The conclusion is only partly robust.** It holds if the fluid conductivities are good to about 5%. If they are good to about 1%, the fluid-only verdict becomes unsettled, and with a different reference stage it can lean toward a surface change. Which of those errors applies is the main open question. The digitized fluid record gives no error, so I assumed 5%.

| Check | Result |
|---|---|
| Confounder budget (m·σw) | `mostly_fluid` in every test, since it does not depend on the reference or the exponent. The surface term varies 7.5% while m varies 1.07-fold. |
| Fluid error 5%, six reference stages (days 0, 5, 10, 20, 45, 60), Σs exponent b = 0, 0.25, 0.5, fluid shifted by −1, 0, +1σ (54 runs) | `fluid_explains` in 98% of runs. Robust by the 90% criterion. |
| Fluid error 1%, same 54 runs | `fluid_explains` in 50% and `surface_change_indicated` in 50%. Unsettled. |
| Fluid error 1%, day 0 as reference | `fluid_explains` in 67% (surface change indicated in 33%). |
| Fluid error 1%, day 10 or day 60 as reference | `surface_change_indicated` in 67% (`fluid_explains` in 33%). |
| Chargeability error tolerance at stated errors | All stages within 1σ of the prediction (largest residual −0.85σ at day 60). The verdict is `fluid_explains` and no error multiple can flip it. |
| Near-repeat pair (day 10 vs day 20) | This implies errors about 1.22× those stated. The verdict is still `fluid_explains` there. |

**What the results mean**
- **Budget:** the m·σw flatness holds regardless of the reference stage or the Σs exponent. It rests only on the measured fluid trend and the fitted m. It is the sturdier part of the conclusion.
- **Fluid error:** the fluid-only prediction carries each stage's fluid error. At 5% the prediction band is wide enough (about ±0.003 in m) to cover every stage. At 1% it narrows, and the 2.4σ-scale differences between stages start to count. The cause is the assumed fluid error, not new evidence of a surface change.
- **Reference stage:** when day 10 or day 60 anchors the surface, the departures are in the direction of the 1% case. Day 10 is the stage with the odd τ. With a tight fluid error, the answer depends on which stage you call "unchanged", and nothing in the data picks one. I therefore would not name a stage where the surface changed. The flips are not consistent enough to show onset at any stage.
- **Chargeability error:** the tolerance test is uninformative in one direction. Larger errors cannot create a departure, so it only confirms that nothing sits outside the band at the stated errors. It cannot tell you how small the errors would need to be to produce one. The 1% fluid runs answer that.

**What this does not cover**
- **Single-fit errors:** m errors are single-fit errors on digitized points, so they are probably too small. The tool notes that between-run scatter on the NaCl control columns ran 8.7× and 24× the single-fit error. Larger m errors would push the verdict toward `fluid_explains`. Smaller ones would not be justified.
- **Constant σ′:** the 60 µS/cm σ′ is a label with no error, and it sets the scale of m. If σ′ really varied between stages, m would shift with it.
- **NaCl-equivalent ionic strength:** it is a biased estimate if Ca or phosphate is present, and that bias is not propagated.
- **Radius:** the 10.1 µm radius is a fit with D_eff held, and the model fit poorly (χ²ᵣ 2.5). The prediction depends on it only weakly.
- **Detectability:** the check only has power for changes of roughly 6–8% in Σs/r or more. A smaller change, or one that leaves Σs/r constant, would not show.

**To settle it**
1. Get the fluid conductivity error: the original measurement's precision, or replicate effluent values.
2. Get replicate spectra, or the underlying σ′ values per stage.
3. Add an independent Σs or pore-size measurement.

**Bottom line**
- **What the data support:** they do not require a surface change. The fluid change accounts for the chargeability behaviour, with no stage standing out.
- **What they do not support:** they do not prove the surface was constant. A small or Σs/r-neutral change would be invisible.