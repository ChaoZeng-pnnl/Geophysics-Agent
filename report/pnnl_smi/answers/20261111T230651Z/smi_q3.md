*Did the solid surface change between day 15 and day 55, or only the pore fluid?*

**This data can't say whether the solid surface changed between day 15 and day 55. The question is undetermined over the interval where m changes.** The only comparison that can be made is day 46 → day 55, and it shows nothing.

## Day 15 can't anchor a comparison
Day 15 has an ambiguous main term (both relaxation terms peak in the band), and its m of 0.016 ± 0.009 is not distinguishable from zero. A change "from day 15" would start at an unusable stage. The first usable stage is day 26 (m = 0.062 ± 0.005), so the real question is day 26 → day 55.

## What each stage's fluid is based on

| Stage | m ± 1σ | Pore water (µS/cm) | Basis |
|---|---|---|---|
| day 26 | 0.062 ± 0.005 | 350 ± 42 | derived from bulk σ′, not measured |
| day 27 | 0.070 ± 0.006 | 344 ± 41 | derived |
| day 33 | 0.080 ± 0.008 | 344 ± 41 | derived (nearest effluent sample is day 37) |
| day 46 | 0.113 ± 0.007 | 285 ± 15 | measured effluent, 3 points, days 41–51 |
| day 55 | 0.111 ± 0.011 | 311 ± 58 | measured effluent, 2 points, days 51–58 |

## Results
**Day 26 → 46 (m rises from 0.062 to 0.113).**
- Fluid was measured at neither day 26 nor day 27, and not at day 33.
- The derived values come from `modeling_fluid_from_bulk_conductivity`. That method assigns every change in σ′ to the fluid and fixes F at its day-55 value. Using it for a fluid-versus-surface verdict would be circular, so I did not run the verdict tools on it.
- The effluent record starts at day 37 with a single point at 1,149 µS/cm. That is about 3× the bulk-implied water for day 33, and the next sample is 285 µS/cm at day 41. I can't tell whether this is a real transient or a digitizing or time-alignment problem.
- **Undetermined.** Deciding it needs effluent conductivity (and ionic strength) at or just before the day 26–33 SIP sessions. Measuring fluid directly in the sediment layer, or the cell's formation factor on its own, would also help.

**Day 46 → 55 (the only interval with measured fluid at both ends).**
- `modeling_confounder_budget` gives a chargeability fold change of 1.018 and a surface-term fold change of 1.072 (m·σ_w spread 3.5%). Its verdict is `mostly_fluid`, with no points excluded.
- This is a null result, not support for "only the fluid changed". m is flat within error (0.113 vs 0.111), and the fluid moved only about 9% (285 → 311 µS/cm, which is well inside the 58 µS/cm spread of the day 55 window). Neither the fluid nor the surface shows a detectable change over this interval.
- The tool flags that two points can't carry a fold change.
- I did not run `modeling_fluid_only_chargeability`, the stage-fluid robustness check or the error-tolerance scan. The first needs a pore radius, and none exists for this column. `modeling_column_calibration` returns nothing for `smi100`, only `col11_10mMNaCl` and `col32_1mMNaCl`. The two-stage pair also couldn't support them.

## Limits
- I assume the effluent and the SIP stages share one clock. This is unchecked.
- The effluent was digitized from a figure. The window means (285.0 ± 15.2 and 310.9 ± 57.8) are from the digitized points. The day 41 and 44 points are `merged_split`, so day 46's window is partly hand-split.
- Ionic strength comes from NaCl equivalents: 2.64 mmol/L at 285 µS/cm and 2.89 mmol/L at 311 µS/cm. The real water could differ.
- The budget assumes the surface-conduction limit and a salinity-independent surface conductance. It doesn't identify a mineral.
- A fall in σ′ from day 33 to day 46 does fit the sediment layer being freshened. That is suggestive of a fluid contribution, but it doesn't give a verdict.
- The m values come from the main term of a two-term fit, and their errors are fit-only lower bounds. `series_reproducibility` can't be applied to digitized spectra here, so there is no between-run scatter.

**Figure:** chargeability against day (usable stages filled, day 3 and day 15 open and labelled excluded), with conductivity below it. The lower panel shows the digitized effluent, the bulk-derived values (flagged circular) and the days 41–58 window where fluid was measured. There is no fluid-only prediction band, because no valid prediction exists before day 37. I haven't viewed the rendered image, so check it.
