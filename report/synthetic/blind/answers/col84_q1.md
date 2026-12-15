All seven stages in `col84_spectra` are usable. Every τ is resolved, and no stage was excluded. The data contain no sign of a surface change, but I haven't tested that yet.

**What the files contain**

`col84_spectra` is a digitized σ″(f) series from a published figure. It has one electrode-pair key (`p1`) and seven stages: day 0, 5, 10, 20, 30, 45 and 60. Each stage has 33 points between 0.01 and 100 Hz, and all points were read directly (none manual or occluded). The cell constant is recorded as 2.85 cm. Each stage carries a single σ′ level, which the figure labelled 60 µS/cm for every stage.

`col84_fluid` is a digitized pore-fluid conductivity record, with one value per stage on the same day axis: 315.5, 326.9, 294.2, 294.6, 315.0, 291.5 and 273.4 µS/cm for days 0, 5, 10, 20, 30, 45 and 60. Because both files use days and the stage days match, no pore-volume mapping is needed. The record has no uncertainties. It is roughly flat, between 273 and 327 µS/cm, with no monotonic trend.

**Method**

I fitted each σ″ spectrum with a Cole-Cole model of one or two terms, chosen by BIC. Every stage selected one term. Chargeability is the Seigel m = Δσ/(σ′ + Δσ), using the labelled σ′ = 60 µS/cm. No Kramers-Kronig check is possible, because only σ″ was digitized and there is no complex spectrum to test. Complex Cole-Cole and Pelton fits likewise need an instrument sweep.

**Per-stage results (1σ fit errors)**

| Stage | τ (ms) | c | m | Peak (Hz) | Fluid (µS/cm) |
|---|---|---|---|---|---|
| day 0 | 33.5 ± 3.3 | 0.362 ± 0.012 | 0.0394 ± 0.0011 | 4.75 | 315.5 |
| day 5 | 32.0 ± 2.4 | 0.360 ± 0.009 | 0.0398 ± 0.0008 | 4.97 | 326.9 |
| day 10 | 23.5 ± 2.4 | 0.336 ± 0.010 | 0.0421 ± 0.0011 | 6.77 | 294.2 |
| day 20 | 31.6 ± 3.2 | 0.362 ± 0.012 | 0.0402 ± 0.0011 | 5.03 | 294.6 |
| day 30 | 33.2 ± 2.6 | 0.358 ± 0.009 | 0.0396 ± 0.0021 | 4.80 | 315.0 |
| day 45 | 29.6 ± 3.3 | 0.351 ± 0.012 | 0.0406 ± 0.0012 | 5.38 | 291.5 |
| day 60 | 28.7 ± 3.2 | 0.341 ± 0.012 | 0.0409 ± 0.0012 | 5.54 | 273.4 |

**Usability**

- **τ:** it is identifiable at all seven stages. Each peak lies inside the measured band, and the relative τ error is 7–11%.
- **Day 30:** it is usable, but treat it with some caution. Its error on m (and on Δσ) is about twice that of the other stages. A weak second-term improvement (ΔBIC = +1.3) also widened its Δσ error, but the fit stayed one-term. Because it is not flagged as ambiguous, it can stay in a trend.
- **Day 10:** it has the shortest τ (23.5 ms) and the highest m (0.0421). It differs from day 0 in τ by about 2.4σ if you combine the fit errors. These are single-spectrum errors that exclude digitizing error, so I would not read a trend or a surface change into it.
- **No change shown:** apart from day 10, τ and m are close to constant across the series. I did not test for a trend.

**Limitations**

- **Optimistic errors:** all intervals exclude point-reading error from the figure. No replicates exist, so I could not compute between-run reproducibility.
- **σ′ constant:** σ′ is the same 60 µS/cm label at every stage. It is not a measured time series, so it says nothing about bulk conductivity changes. It also sets the scale of m, and it carries no error.
- **Fluid error unknown:** the fluid values have no error estimate. Their stage-to-stage scatter is about ±9%.

**Next step**

Next I would run the confounder budget and the fluid-only chargeability prediction, with the fluid conductivities and ionic strengths from the effluent values. That would show whether the near-constant m is consistent with the near-constant fluid, or whether the surface could have changed.

**Figure:** σ″ against frequency for each stage, with the digitized points, the one-term Cole-Cole fit and the fitted peak frequency marked.