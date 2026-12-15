All seven col83 stages are usable for τ, and I found no reason to exclude any of them. One thing to check before using chargeability: the σ′ level that sets it comes from the figure labels, not from a measurement. The comparison figure did not come back as an image, so I can't confirm it rendered. The numbers below come from the tool outputs.

## What's in the data

**col83_spectra** (kind `sip_spectrum`, one run)
- It holds σ″(f) at 7 stages: day 0, 5, 10, 20, 30, 45 and 60.
- Each stage has 33 points from 0.01 to 100 Hz, 231 points in total. All were read directly from the figure, with none placed by hand or interpolated.
- Each stage carries a single σ′ level taken from the figure label. The metadata lists a cell constant of 2.85 cm.

**col83_fluid** (kind `digitized_series`)
- It holds one curve, `solution_conductivity_uScm`, at the same 7 days. All points were read directly.
- Pore-fluid conductivity (µS/cm) by day:

| Day | Fluid σw (µS/cm) |
|---|---|
| 0 | 299.3 |
| 5 | 2523.8 |
| 10 | 1800 |
| 20 | 872.3 |
| 30 | 604.7 |
| 45 | 446.6 |
| 60 | 435.4 |

- The fluid rises about 8-fold by day 5, then declines to about 1.5 times the day-0 value by day 60.
- Fluid and spectra share the same day axis, so no pore-volume mapping or flow-rate inference is needed.

## Spectral fits

**Method:** one-term Cole-Cole fit of σ″ for each stage. The two-term alternative was assessed by BIC, and every stage came out as a single term. `error_scale` is 1.0 and there are 33 independent points per stage. No stage is flagged `main_term_ambiguous`.

| Stage | τ (ms) ± 1σ | c | Peak (Hz) | σ′ level | Seigel m ± 1σ |
|---|---|---|---|---|---|
| day0 | 28.9 ± 0.9 | 0.347 | 5.51 | 60 | 0.0407 ± 0.0003 |
| day5 | 28.0 ± 1.0 | 0.348 | 5.69 | 480 | 0.0111 ± 0.0001 |
| day10 | 29.8 ± 1.0 | 0.349 | 5.33 | 360 | 0.0133 ± 0.0001 |
| day20 | 28.2 ± 1.2 | 0.345 | 5.65 | 180 | 0.0207 ± 0.0002 |
| day30 | 30.8 ± 1.0 | 0.352 | 5.16 | 120 | 0.0314 ± 0.0003 |
| day45 | 30.0 ± 1.1 | 0.351 | 5.31 | 90 | 0.0434 ± 0.0004 |
| day60 | 30.7 ± 1.1 | 0.353 | 5.18 | 80 | 0.0528 ± 0.0005 |

## Which stages are usable

- **τ is usable at all 7 stages.**
  - The relaxation peak sits at about 5.2–5.7 Hz, well inside the 0.01–100 Hz band.
  - The relative τ error is 3–4% everywhere, far below the 50% cutoff. `tau_is_identifiable` is true for all seven.
- **m is distinguishable from zero at all 7 stages.** It is not an optimizer-bound artifact, and c (about 0.35) is well off its bounds.
- **The fluid record is complete at every stage.** That makes a fluid-versus-surface test possible, which the confounder budget and fluid-only chargeability tools can run directly on the fluid values.

## Observations

- **τ is nearly constant.** It stays between 28.0 and 30.8 ms, with c at 0.345–0.353. The τ values overlap within about 2σ of their fit errors, though fit-only errors are optimistic.
- **m moves strongly and opposite to the fluid.** It is lowest (0.011) at the day-5 fluid peak and highest (0.053) at day 60. The same fluid-versus-m relationship is the basis of the confounder test.
- **The σ′ level tracks the fluid closely.** Dividing the labelled σ′ by the fluid σw gives 0.18–0.21 at every stage (0.200, 0.190, 0.200, 0.206, 0.198, 0.202, 0.184). That is consistent with a roughly constant formation factor and a pore fluid that follows the bulk conductivity. It also means the σ′ labels and the fluid record agree with each other.

## Limitations

- **Digitized data.** Point-reading error is not in any standard error, so every interval is optimistic.
- **m depends on a label.** Seigel m uses the single σ′ level from the figure label as σ₀, and that level carries no error. The m values, and the 5-fold swing in m, are only as good as those labels. The `chargeability_std` values reflect the fit only.
- **No Kramers-Kronig check.** Only σ″ was digitized and σ′ is a single level, so there is no complex spectrum to test. No KK-valid window was applied, and the fits cover the full 0.01–100 Hz.
- **No mechanism is established.** The m swing alone does not say whether the surface changed or only the water did, and it does not identify a mineral. I have not yet run the confounder budget (m·σw) or the fluid-only chargeability prediction, and either would be the next step. Fluid and surface effects should not be separated by eye.

**Figure:** the left panel plots σ″ points and fitted curves for each stage on a log frequency axis. The right panel plots pore-fluid σw and bulk σ′ against day.