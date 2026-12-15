**col82 is usable at all seven stages (day 0, 5, 10, 20, 30, 45, 60), but there are three caveats.**

## What the two datasets contain

**col82_spectra** (kind `sip_spectrum`, cell constant 2.85 cm)
- It holds seven digitized σ″(f) spectra, one per stage, with 33 points each (231 in total).
- The frequency band is 0.01–100 Hz. Every point was read directly, with none manual or occluded.
- The data are σ″ only. σ′ is a single level per stage, and the figure labelled every stage 60 (µS/cm, presumably).

**col82_fluid** (kind `digitized_series`)
- It holds one curve, `solution_conductivity_uScm`, at days 0, 5, 10, 20, 30, 45 and 60. All seven points were read directly.
- These are exactly the SIP stage days. The two records are already on one time axis, so no flow mapping or `modeling_reconcile_time_axis` call is needed.

| Day | Fluid σ_w (µS/cm) |
|---|---|
| 0 | 310.0 |
| 5 | 276.4 |
| 10 | 281.6 |
| 20 | 294.2 |
| 30 | 304.2 |
| 45 | 326.5 |
| 60 | 284.4 |

## Spectral fits

**Method:** each stage was fitted once, as a Cole-Cole fit of σ″ (`fit_sigma_imag_series`). The tool chose one or two terms by BIC, and every stage came out one-term. No Kramers-Kronig check is possible, because only σ″ was digitized and there is no complex spectrum to test.

| Stage | τ (ms) ± 1σ | c | m (Seigel) ± 1σ | Peak (Hz) |
|---|---|---|---|---|
| day0 | 30.3 ± 1.1 | 0.350 | 0.0406 ± 0.0004 | 5.26 |
| day5 | 29.8 ± 0.9 | 0.351 | 0.0407 ± 0.0003 | 5.35 |
| day10 | 30.1 ± 1.1 | 0.352 | 0.0404 ± 0.0004 | 5.28 |
| day20 | 30.3 ± 1.1 | 0.348 | 0.0466 ± 0.0004 | 5.26 |
| day30 | 30.3 ± 1.2 | 0.350 | 0.0522 ± 0.0005 | 5.26 |
| day45 | 31.4 ± 0.9 | 0.353 | 0.0569 ± 0.0004 | 5.06 |
| day60 | 30.7 ± 0.9 | 0.346 | 0.0637 ± 0.0005 | 5.19 |

## Which stages are usable

All seven stages pass every usability test I applied:
- **τ is identifiable at every stage.** The relaxation peak (about 5 Hz) lies well inside the 0.01–100 Hz band. Relative τ error is 3–4%, below the 50% cutoff.
- **m is clearly non-zero at every stage.** It is at least 100 times its standard error.
- **No stage is flagged `main_term_ambiguous`.** No second relaxation is resolved. `error_scale` is 1.0 and the points are independent, not resampled from a smoothing fit.
- **There are no tool warnings.** Nothing was excluded, trimmed or flagged for review.

Between usable stages, τ is flat at about 30–31 ms. m is flat from day 0 to day 10 (about 0.040–0.041), then rises to 0.0637 at day 60. That is about 1.57 times the day-0 value.

## Caveats

1. **The uncertainties are optimistic.** The digitizing error is not in any standard error. The fit-only errors are also not the run-to-run reproducibility. Only one run exists per series, so `series_reproducibility` cannot be applied.
2. **The chargeability scale rests on a placeholder-like σ′.** m = Δσ/(σ′+Δσ) uses the figure's single σ′ level, which is 60 for all seven stages. That level has no error, and it cannot be right if the bulk conductivity tracked a pore fluid that varied between 276 and 327 µS/cm. If the true σ′ changed between stages, the m trend would change with it. Check the σ′ values before reading anything into the m rise.
3. **The fluid-versus-surface question has not been tested yet.** Fluid σ_w was measured at every stage, so that test is possible. The fluid varies only about ±8% around 300 µS/cm, while m moves by about 1.6 times. I have not run the confounder budget, the fluid-only prediction or the error-tolerance check, so I draw no conclusion about the cause of the m rise. Nothing here identifies a mineral.

**Figure:** the digitized σ″ points for all seven stages with their fitted curves (log frequency axis). The plot code ran without error, but I did not see the rendered image, so I haven't confirmed it displays correctly. If it didn't render, say so and I'll redo it.

I can run the confounder budget and fluid-only chargeability test next, if you want.