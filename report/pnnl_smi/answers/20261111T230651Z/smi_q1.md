*I uploaded smi_layered_column (SIP spectra of the sediment layer after the 100% SMI layer, PNNL-30440 Fig. 3.48) and smi_layered_effluent (effluent conductivity against days, Fig. 3.52). What did I upload, and which stages give a usable τ and chargeability?*

I couldn't find datasets named `smi_layered_column` or `smi_layered_effluent`. I used two series that match your description and figure numbers, so please confirm they're the ones you meant:

- **`smi100_digitizedFig348`** is the σ″ spectra. Its file is `fig3_48_spectra.csv`, and the comment says "Hanford layer after the 100% SMI layer, constant AGW flow… PNNL-30440 Rev 1 Fig 3.48".
- **`smi100_effluentFig352`** is the effluent record. Its file is `fig3_52_effluent.csv`, and the comment says "Effluent conductivity and pH of the SMI layered column… Fig 3.52, against days. Constant AGW flow to day 58."

Each series has two runs (9 and 10 Nov 2026) with identical SHA-256 hashes, so they are the same file uploaded twice. I used the later run.

## What the uploads contain
**Spectra (Fig 3.48).**
- These are digitized σ″(f) curves, not an instrument sweep.
- There are 7 stages (day 3, 15, 26, 27, 33, 46, 55) on one electrode series (`sed_after_100SMI`), covering 0.01–100 Hz.
- All 225 points are `polyfit_interpolated`, meaning they were resampled from a smoothing fit. Each stage therefore carries only about 10 independent values, and I scaled the standard errors up by about 1.8.
- σ′ is a single level per stage, taken from the figure label.
- The cell constant is 2.85 cm.

**Effluent (Fig 3.52).**
- There are two curves against days: pH (28 points) and solution conductivity (29 points).
- The record covers days 37–149, so it overlaps only the day 46 and day 55 SIP stages. No fluid was measured for day 3–33.
- Conductivity is about 225–420 µS/cm over days 41–88. It then rises to about 3,760 µS/cm around day 102–103 and falls back to about 270–600 µS/cm by day 115–149. The first point (day 37) is about 1,150 µS/cm. pH rises from about 6–7 to about 12.3 at day 99.9 and settles near 10.
- The comment says flow was constant to day 58, so the later excursion happened outside that constant-flow window. I haven't looked at that part of the record.
- Two conductivity points (about 2,590 µS/cm at day 99, and about 277 µS/cm at day 63) were hand-placed over occluded markers, and 22 points are `merged_split`.

## Methods
I fitted a Cole-Cole to each stage's σ″, with one or two terms chosen by BIC. All 7 stages chose two terms. Chargeability is Seigel m = Δσ/(σ′+Δσ), taken from the main (lower-frequency) term.

No Kramers-Kronig check is possible, because only σ″ was digitized and there is no complex spectrum to test. The second term is a fitting device, because the resampled points inflate ΔBIC by about 3×. I don't attribute it to a mechanism. All intervals are lower bounds, since digitizing error isn't included.

## Which stages are usable

| Stage | τ (s), 1σ | m, 1σ | c | Verdict |
|---|---|---|---|---|
| day 3 | 1.7e-6 ± 3.8e-5 | 0.038 ± 0.262 | 0.39 | **Not usable.** The peak lies far above the band (about 96 kHz) and τ is extrapolated. m is not distinguishable from zero. |
| day 15 | 1.57 ± 0.08 | 0.016 ± 0.009 | 0.61 | **Not usable.** Both terms peak in the band (0.10 and 21.7 Hz), so the main term is ambiguous. m is not distinguishable from zero. Keep it off any trend. |
| day 26 | 1.02 ± 0.21 | 0.062 ± 0.005 | 0.34 | Usable |
| day 27 | 1.66 ± 0.37 | 0.070 ± 0.006 | 0.31 | Usable |
| day 33 | 2.92 ± 0.57 | 0.080 ± 0.008 | 0.29 | Usable |
| day 46 | 1.80 ± 0.21 | 0.113 ± 0.007 | 0.24 | Usable |
| day 55 | 1.08 ± 0.19 | 0.111 ± 0.011 | 0.23 | Usable |

Five stages give a usable τ and m: day 26, 27, 33, 46 and 55.

**Caveats on the usable stages**
- τ has 12–22% relative error in the usable stages, and the errors are lower bounds. Day 27 vs day 33 (1.66 vs 2.92 s) and day 46 vs day 55 (1.80 vs 1.08 s, about 2.5σ) are the changes that look largest.
- c falls from 0.34 to 0.23 across the usable stages. Days 33, 46 and 55 are broad (c < 0.3), so the peak is shallow.
- At every usable stage a single term would have given a much larger Δσ than the main term (for example 9.9 vs 4.6 at day 27). So m depends on the two-term split, and it is only comparable across stages that were fitted the same way.
- Day 26 and 27 are one day apart. Their τ values (1.02 ± 0.21 vs 1.66 ± 0.37 s) differ by about 1.5σ. That gives a rough idea of how much of a τ change is noise.

**The change in m is undetermined as to cause.** Between usable stages, m rises from 0.062 (day 26) to 0.113 (day 46), then stays flat to day 55 (0.111). Effluent exists only from day 37, so no fluid conductivity was measured over day 26–33. Whether that rise reflects the pore fluid or the surface is therefore undetermined. Days 46 and 55 do have effluent at about 270–350 µS/cm. Settling the question needs effluent at each SIP stage, or a recorded flow rate, so the two axes can be joined without guessing.

**Figure:** σ″ against frequency for each stage, with the digitized points and fitted curves. Excluded stages (day 3 and day 15) are grey with open markers and their reasons labelled.

I haven't run the fluid-versus-surface chain (confounder budget, fluid-only prediction) or the pore-volume reconciliation. Say if you want them for day 46 and 55.
