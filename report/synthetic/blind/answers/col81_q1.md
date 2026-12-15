**What the two datasets contain**

- **col81_spectra** is a digitized σ″ series (kind `sip_spectrum`), not an instrument sweep. It has 7 stages (day 0, 5, 10, 20, 30, 45, 60), one electrode-pair key (`p1`) and 33 points per stage. Frequencies run from 0.01 to 100 Hz, and all 231 points were read directly, with none marked manual or occluded. The cell constant is 2.85 cm. Each stage carries a single σ′ level taken from the figure label: 60, 480, 360, 180, 120, 90 and 80 for days 0, 5, 10, 20, 30, 45 and 60.
- **col81_fluid** is a digitized pore-fluid conductivity record on a days axis, with 7 points at days 0, 5, 10, 20, 30, 45 and 60. These are the same days as the SIP stages, so no pore-volume and flow-rate mapping is needed. All points were read directly.

| Day | Fluid conductivity (µS/cm) |
|---|---|
| 0 | 299.8 |
| 5 | 2428.8 |
| 10 | 1985.8 |
| 20 | 992.1 |
| 30 | 611.4 |
| 45 | 447.1 |
| 60 | 387.5 |

The record shows an eightfold jump between day 0 and day 5, then a steady decay. This looks like a salinity injection followed by a flush.

**Method.** I fitted a Cole-Cole model to σ″ for each stage, with the number of terms chosen by BIC. All seven stages kept a single term. Chargeability is the Seigel m = Δσ/(σ′ + Δσ), using the labelled σ′ level.

| Stage | τ (s, ±1σ) | c | m (±1σ, fit only) |
|---|---|---|---|
| day 0 | 0.0327 ± 0.0012 | 0.355 | 0.0399 ± 0.0004 |
| day 5 | 0.0304 ± 0.0012 | 0.348 | 0.0111 ± 0.0001 |
| day 10 | 0.0295 ± 0.0010 | 0.349 | 0.0133 ± 0.0001 |
| day 20 | 0.0300 ± 0.0012 | 0.345 | 0.0207 ± 0.0002 |
| day 30 | 0.0308 ± 0.0011 | 0.351 | 0.0263 ± 0.0002 |
| day 45 | 0.0307 ± 0.0011 | 0.351 | 0.0315 ± 0.0003 |
| day 60 | 0.0297 ± 0.0011 | 0.350 | 0.0340 ± 0.0003 |

**Which stages are usable**

All seven stages are usable on the criteria I can test:
- **τ is resolved in every stage.** The peaks sit at about 4.9–5.4 Hz, well inside the band, and each τ has a relative error of about 3.5–3.9%.
- **No stage is main-term ambiguous.** Every stage has 33 independent points, with an error scale of 1.0 (not resampled from a smoothing fit).
- **m is clearly nonzero everywhere.** The smallest value, 0.011 at day 5, is about 95 times its fit standard error.
- **Fluid is available at every stage.**

**Observations**
- τ is essentially flat at about 0.030–0.033 s across the series, within roughly 10%. The day 0 value is the highest, and its interval overlaps those of days 5, 30 and 45.
- m is not flat. It drops from 0.040 at day 0 to 0.011 at day 5, when the fluid conductivity peaks. It then climbs back to 0.034 by day 60 as the fluid conductivity falls. This runs opposite to the fluid conductivity.

**Limitations**
- **No Kramers-Kronig check was possible.** Only σ″ was digitized, and σ′ is a single labelled level per stage, so there is no complex spectrum to test. Complex Cole-Cole, Pelton and KK analyses need an instrument sweep.
- **The reported errors are optimistic.** They are fit-only. They exclude digitizing error and run-to-run scatter, which has been 3–24 times larger than the within-fit error on the other columns here. No replicates exist for col81, so I couldn't measure that scatter.
- **The σ′ level has no error.** Because m depends on it, `chargeability_std` understates the true uncertainty.
- **The tool also reported a delta-BIC for adding a second term.** It was between −6.7 and −10.3 at every stage, while the selected model stayed at one term. I did not treat this as evidence of a second relaxation.
- **Chargeability changes are not yet attributed to anything.** The m dip coincides with the fluid-conductivity spike, and chargeability falls when pore water gets saltier regardless of any surface change. I have not yet run the fluid-versus-surface tests, such as the confounder budget and the fluid-only prediction. Those are the next step if you want to know whether the surface changed or only the water.

**Figure:** σ″ against frequency for each stage, with the measured points and the fitted curve. It was drawn from the fit arrays. The plot call returned no error, but I can't confirm the image rendered.