**The data indicate that the surface changed, and the pore fluid alone cannot explain it. The first stage that clearly departs from the fluid-only prediction is day 30. Day 20 is borderline.** Two things limit how far this can be trusted: σ′ is a single level the figure gave for every stage, and the forward model fits poorly. Both are covered below.

## What I ran
- **Fluid at each stage:** `col82_fluid` was measured on the same days as the SIP stages, so no flow mapping was needed. I converted each conductivity to a NaCl-equivalent ionic strength (0.0026–0.0030 mol/L) with PHREEQC.
- **Spectra:** each stage is a one-term Cole-Cole fit of σ″, and all seven have resolved τ.
- **Fluid-error assumption:** I assumed a 5% fluid-conductivity error. The file gives no error, so this is my assumption.
- **Calibration:** `col82` has no stored calibration. I fitted the pore radius with D_eff held at 1.3e-9 m²/s, which gave r ≈ 10.1 µm. That radius barely affects the fluid-only prediction.
- **Tests applied:** the confounder budget, the fluid-only chargeability prediction anchored at day 0, the fluid robustness check, and the chargeability error tolerance.

## Results
| Test | Result |
|---|---|
| Confounder budget (m·σ_w) | m rises 1.58×. The surface term m·σ_w still rises 1.65× after removing the fluid. Verdict: `surface_change_survives`. |
| Fluid-only prediction | `surface_change_indicated` under both Σs readings (constant, and ∝√I). |
| Fluid robustness (fluid ±1σ, 2 exponents, reference day 0 or day 5) | 12 of 12 runs give `surface_change_indicated`. The fluid-only verdict is robust. |
| Error tolerance | Day 45 and day 60 stay outside the prediction even with errors 10× larger. |

**Residuals from the fluid-only prediction (in σ):**

| Stage | Σs constant | Σs ∝ √I | Reading |
|---|---|---|---|
| day5 | −1.5 | −0.7 | consistent with fluid |
| day10 | −1.3 | −0.7 | consistent with fluid |
| day20 | +1.3 | +1.7 | within 2σ in this tool, but borderline |
| day30 | +3.8 | +3.9 | outside |
| day45 | +6.8 | +6.4 | outside |
| day60 | +6.4 | +7.0 | outside |

## When did the surface change?
- **Day 0 to day 10:** m stays flat at about 0.040–0.041. The fluid explains the small differences, since day 5 and day 10 sit within 2σ of the prediction. Near-repeat scatter is small: day 0 vs day 5 is 0.12σ, and day 5 vs day 10 is 0.47σ. No surface change is indicated.
- **Day 20:** this stage is unsettled.
  - The fluid-only tool puts it within 2σ under both readings.
  - The error-tolerance tool, run separately, puts it at +3.2σ with Σs ∝ √I and +1.3σ with Σs constant. For Σs ∝ √I the two tools disagree (1.7σ against 3.2σ). I could not resolve that disagreement.
  - If day 20 is outside, it only just is. Its outside-status disappears if m repeats worse than about 3%.
- **Day 30 onward:** every reading puts these stages outside the fluid-only prediction. Day 30 is the first stage that is outside under all of them. The finding holds while m repeats better than about 7–8% at day 30. For day 45 and day 60 it holds at any repeatability within the 10× range I scanned.

The surface change is therefore detectable from day 30 at the latest, and possibly from day 20. The onset lies somewhere between day 10 and day 30, and the data cannot place it more precisely.

## Limits on this conclusion
1. **σ′ is a single level, 60, for all seven stages.** This is the figure's label, and it has no error. The fitted σ″ gives the relaxation strength Δσ, and m = Δσ/(σ′+Δσ) depends on that σ′. If the true bulk σ′ moved with the pore fluid (±8%), the m trend would shift, and I cannot quantify by how much. This is the most important weakness, because the whole verdict rests on m. A per-stage σ′ would settle it.
2. **The salinity exponent could not be fitted.** Ionic strength varies by less than 2× across the series, so the tool refused. I used the two bounding readings (b = 0 and b = 0.5), and both give a surface change from day 30.
3. **The forward model does not fit these data.** Reduced χ² = 288 for the joint τ and m fit, so the fitted radius (10.1 ± 1.1 µm) and Σs (4.4e-9 S) are not properties of the column. Only the fluid-only comparison is used here.
4. **Uncertainties are optimistic.** The fit errors exclude digitizing error. There is one run per stage, so there is no between-run scatter. Near-repeat stages (day 0, 5 and 10) suggest the stated errors are about right, but that rests on only three stages.
5. **τ stays flat at 30–31 ms across all stages.** The fluid-only model does not predict τ changes, so τ neither supports nor contradicts a surface change. A flat τ alongside a rising m is a pattern I would not read as a simple pore-size change.
6. **The data identify no mechanism or mineral.** m rising faster than the fluid explains means the surface term changed. That could be surface area, surface charge, pore geometry or mineralogy, and only solid-phase data could attribute it.

**Figure:** observed m against day, with the fluid-only prediction for both Σs readings and its ±1σ/±2σ bands. The reference stage (day 0) is marked, and the points from day 30 on sit clearly above both bands. The plot code ran without error, but I did not see the rendered image. I have not confirmed that it displays correctly.