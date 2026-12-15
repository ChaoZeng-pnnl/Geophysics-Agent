**The conclusion is fairly robust from day 30 onward, but the data cannot say when the change began. The earlier day-20 call was too soft.**

## What I tested
My weakest point was the σ′ = 60 placeholder, which every m value depends on. I recomputed m in an alternative case where bulk σ′ follows the pore fluid, σ′ᵢ = 60·σ_w,ᵢ/σ_w,0. That is an extreme case, because it assumes no surface conduction. I then reran the same fluid tests. The relaxation strength Δσ comes straight from the σ″ fits and does not depend on σ′.

## Results

| Test | σ′ = 60 (original) | σ′ tracks fluid (alternative) |
|---|---|---|
| m fold-change, day 0 to day 60 | 1.58× | 1.70× |
| Surface term m·σ_w fold-change | 1.65× | 1.57× |
| Budget verdict | `surface_change_survives` | `surface_change_survives` |
| Fluid-only verdict | `surface_change_indicated` | `surface_change_indicated` |
| day 30 residual (Σs const / ∝√I) | +3.8 / +3.9σ | +4.1 / +4.3σ |
| day 45 | +6.8 / +6.4σ | +5.8 / +5.4σ |
| day 60 | +6.4 / +7.0σ | +8.2 / +8.8σ |
| day 20 | +1.3 / +1.7σ | +2.1 / +2.5σ |

- **Day 30 to 60 does not depend on the σ′ assumption.** The surface-change verdict holds in both cases and under both Σs readings. In the original case it also held in 12 of 12 fluid-robustness runs (fluid ±1σ, two exponents, two reference stages). Day 45 and day 60 stay outside the prediction even with errors 10× larger.
- **Day 20 depends on the σ′ assumption.** It sits at 1.3–1.7σ with σ′ constant (inside 2σ) and at 2.1–2.5σ with σ′ tracking the fluid (outside). In the tolerance runs it is outside under σ′ tracking fluid, but only if m repeats better than about 5%. Calling it "borderline" in the last answer was fair, and it should stay borderline.
- **The onset is poorly bounded.** The change began somewhere between day 10 and day 30. Day 10 is consistent with the fluid in every case, and day 30 is the first stage clearly outside in every case.
- **A real jump at day 5 is not supported.** With σ′ tracking fluid, day 5 and day 10 rise to 0.0454 and 0.0443, against 0.0406 at day 0. They are still consistent with the fluid-only prediction (0.03σ and −0.06σ with Σs constant, 0.8σ and 0.6σ with Σs ∝ √I). The near-repeat day 5 / day 10 scatter implies errors about 1.9 times those stated, which is useful as an empirical factor. The verdict is unchanged at that factor.

## What would break the conclusion
1. **Per-stage σ′ that moves more than ±8%, or against the fluid.** I only tested σ′ following the fluid. A σ′ that fell as σ_w rose, or that drifted for another reason, could change the result. I could not test that without the actual σ′ values.
2. **Error larger than ~9% at day 30.** The day-30 verdict holds while m repeats better than about 9% (σ′ tracking fluid) or about 7% (σ′ constant). There are no replicates in this dataset to say whether that holds. On the NaCl control columns here, run-to-run scatter in m was 8.7 and 24 times the single-fit error. That is the main untested risk. At 24 times the stated error (about 3–4% of m), the day-30 verdict would still hold, but I have not shown it for the dataset itself.
3. **A salinity-dependent surface term outside b = 0 to 0.5.** I bracketed the exponent but could not fit it, because the ionic strength changes by less than 2×. The fluid varies only about ±8%, so the exponent matters little here. That is a practical reason the two readings agree.
4. **Fluid conductivity error.** I assumed 5%, and the digitizing error is unknown. A fluid shift of ±1σ across all stages did not change the verdict. Independent errors at individual stages are covered only through the stated per-stage σ.
5. **The forward model does not fit these data** (reduced χ² = 288). That does not affect the fluid-only comparison, which anchors on day 0. It does mean the fitted pore radius and Σs are not properties of the column.
6. **τ stays flat at 30–31 ms.** The fluid-only model does not predict τ changes, so τ neither supports nor contradicts the conclusion.

## Bottom line
- **Robust:** the solid surface term changed by day 30–45 at the latest, and the pore fluid alone does not explain it, under both Σs readings and both σ′ assumptions.
- **Not established:** the onset (day 20 or between day 10 and day 30), the cause, and any mineral. Precipitation was not tested and is not implied.
- **Would settle it:** per-stage bulk σ′ values, and replicate SIP runs at days 20–30.