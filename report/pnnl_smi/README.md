# SMI + apatite layered column (PNNL-30440 Rev 1, Sec. 3.4.4)

A second application case for the paper, chosen because its flow schedule is
documented and its effluent is recorded in **days**, so no time axis has to be
inferred.

## Protocol (from the report)

| Period | Days | Fluid | Source |
|---|---|---|---|
| Continuous AGW flow, 0.025 mL/min | 0-58 | artificial groundwater | Fig 3.52 caption, App. A.1.5 |
| Polyphosphate injection (88 mM total P) | 59-62 | injectate | Fig 3.52 (grey lines) |
| No flow | 67-100 | equilibrating | Fig 3.52 caption |
| AGW flush | 102-150 | AGW | Fig 3.52 (black line) |

Layers, inlet to outlet (Fig 3.37): sediment, 0.1% SMI, sediment, 1% SMI,
sediment, 10% SMI, sediment, 100% SMI, sediment.

## Done

`out/fig3_52_effluent.csv` -- effluent conductivity and pH against days, digitized
with `digitize.py` (57 points; method per point: 33 colour centroid, 22 split from
overlapping markers, 2 clipped by the injection lines). Parses through the ETL as a
`digitized_series` with x = `days`. Before injection (days 41-58) the effluent reads
285, 300, 270 and 352 uS/cm: the measured pore fluid for the SIP stages then.

## Wanted from the external digitizer: Figure 3.48 (and 3.49)

Fig 3.48 is the Hanford sediment layer directly after the 100% SMI layer, imaged at
days 3, 15, 26, 27, 33, 46, 55 under constant AGW flow. It is the positive control:
the fluid stays at AGW from day 15 (about 300 uS/cm, measured from day 41) while
sigma'' rises about 25%, which the report attributes to iron released from the SMI.
Fig 3.49 is the second sediment layer after it (days 3, 4, 10, 13, 31, 33, 40).

Same format as `report/digitized/sip_digitized.csv`, one row per point:

| column | content |
|---|---|
| `pair` | layer key, e.g. `sed_after_100SMI` (Fig 3.48), `sed2_after_100SMI` (Fig 3.49) |
| `stage` | `day3`, `day15`, ... -- `day` + the day number, which the analysis reads |
| `frequency_Hz` | from panel (c) |
| `sigma_imag_uScm` | panel (c) |
| `sigma_real_level_uScm` | panel (b) level for that stage (flat across frequency) |
| `x_pixel`, `y_pixel`, `marker_pixels` | as before |
| `method` | e.g. `color_centroid`, `manual_merged_or_occluded` -- flag the >10 Hz overlap |

Above about 10 Hz five series (days 26-55) overlap within a marker; points there
should carry the occluded / merged method, or be omitted. The fit needs the peak
(about 0.1-0.3 Hz) and the low-frequency side more than the >10 Hz tail.

Ingest with a sidecar giving `"series": "smi_layered_column"` (spectra) and
`"series": "smi_layered_effluent"` (the effluent CSV here).

## Fig 3.48 spectra (from the external digitizer, `data/fig3_48ab_digitized_raw.csv`)

Panels (a) phase and (b) sigma' per day, at differing frequencies. `build_spectra.py`
fits each robustly as a polynomial in log10 f, evaluates both on one grid where
both cover, and forms sigma'' = sigma' tan(phi). The digitized sigma' is 4.9-5.0x
below the figure's axis (0-50 calibrated for 0-250) and is scaled x5
(`SIGMA_REAL_SCALE`, in every row); the derived sigma'' then reproduces panel (c),
which was not used. `series_fit.py` runs the registered series tool on the
0.01-100 Hz file and writes `out/fig3_48_series_fit.json`.

## Positive control (`evaluate.py` -> `out/evaluation.json`, `out/summary.md`)

Expected: a surface change the fluid cannot explain (the report: iron released
from the 100% SMI layer upstream).

- **Fluid.** AGW window (effluent days 40-58.5) 292 +/- 36 uS/cm. Bulk sigma'
  with F anchored on day 46 gives F_app 5.48 +/- 0.67 (lab 3.75 for an 8-cm cell:
  +2.5 sigma, a different geometry) and fluid 334-340 for days 15-33, 292 for
  days 46-55, and 1082 at day 3 (the initial fill). The first effluent sample
  (day 37, 1149) is 3.4-3.9x the bulk-derived fluid on either side, so it is a
  transient or a bottle artefact, not the pore water at any SIP time.
- **Fluid-only prediction** (reference day 15): days 26-55 sit +4.9 to +9.5 sigma
  above it, at b = 0, 0.5 and the Hanford b = 0.352 from the apatite column, in
  both fluid versions. Robust in 18/18 variations (AGW +/-1 sd, three b, reference
  day 15 or 26) for each version. Day 3 is consistent with the fluid (+0.0 / -0.6 sigma).
- **Budget.** Surface term x2.33, `surface_change_survives`, in both versions and
  in 18/18 variations each. (Before the budget fix the bulk version read
  `mostly_fluid`: the fold-change took day 3's m = 0.024 +/- 0.029 as the minimum,
  so m appeared to vary 6.7x. The tool now lists a stage whose m is within 2 sigma
  of zero but leaves it out of the fold-changes.)
- tau (resolved stages): 0.15 s (day 15) -> 0.45 s (day 26) -> 3.9 / 1.4 s (days
  46 / 55). c = 0.13-0.26, below the forward model's floor (~0.45), so no forward
  fit is attempted. No mineral is identified from SIP; the report's attribution to
  iron needs its solid-phase work.

## How large can the m errors be before the verdict goes? (`evaluate.py`, `error_inflation`)

Every SMI m error is from a single fit (4.6-10.7% of m for days 15-55); the layer
has no replicates. Multiplying every error by k (pooled b, both fluid versions):

| k | stages > 2 sigma above the fluid-only prediction | fluid-only verdict |
|---|---|---|
| 1 | days 26, 27, 33, 46, 55 | surface change |
| 1.65 (this layer's near-repeat stages) | days 26, 27, 33, 46, 55 | surface change |
| 2 | days 26, 27, 33, 46, 55 | surface change |
| 3 | days 46, 55 | surface change |
| 5 | none | fluid explains |

Flips: days 26-33 fall within 2 sigma at k = 2.45-2.65; days 46-55 at k = 4.1-4.75,
where the verdict turns to "fluid explains" (bulk version 4.35, AGW version 4.75).
The budget does not flip: it is a fold-change, not a significance test, and only
loses day 33 as undetermined at k = 5.

In terms of repeatability relative to m, the verdict holds while m repeats to
better than about **20%** (days 46-55; about 16-28% for days 26-33). The evidence
on which side this layer sits is mixed:

- its own near-repeat stages (days 26/27 2.1 sigma apart, 46/55 1.1 sigma) give
  k = 1.65, about 8-16% relative -- an upper reading, as both pairs may hold real
  change;
- NaCl col32 between-run scatter in m is 5.2% of m (k = 8.7 over its very small
  single-fit error);
- NaCl col11 is 65% of m (k = 24), which would erase the result.

So the positive control is conditional on m repeating to ~20%. The second layer
after the SMI (Fig 3.49) is the independent replicate that would settle it.

These three checks are now tools the agent can call
(`modeling_pool_surface_salinity_exponent`, `modeling_stage_fluid_robustness`,
`modeling_chargeability_error_tolerance`); `evaluate.py` uses them and
reproduces the numbers above (flip at k = 4.74 constant-AGW, 4.31 bulk-derived;
m repeatability 23% and 21%; empirical k = 1.65).

## Revision: two-term σ″ fits and fluid errors carried (synthetic-column findings)

The synthetic column with known truth (`report/synthetic`) showed two defects that also
act here: a single Cole-Cole fit absorbs a second relaxation and inflates m, and the
fluid-only test took the fluid as exact. With both fixed, every stage of this layer is
fitted with two terms (ΔBIC 53-132) and b is the pooled Hanford value 0.14 ± 0.13.

- m from day 15 to 46: 0.049 → 0.062 → 0.070 → 0.080 → 0.113 (was 0.070 → 0.154);
  day 55 is undetermined (0.30 ± 0.17, τ unresolved); τ resolved at days 15-46.
- Against the fluid alone: days 33 and 46 are +2.7σ and +4.7-5.6σ high; days 26-27 are
  within 2σ. Surface change in 18/18 robustness runs in both fluid versions; budget 2.0-2.3×.
- The verdict holds while m repeats to better than **11% (AGW) / 9% (bulk)** (flip at
  3.46× / 2.86×), stricter than the earlier ~20%; near-repeat stages imply 1.60×, where it
  holds. The defensible claim is "a surface change by day 46, conditional on m repeating
  to ~10%". The second layer (Fig 3.49) remains the test that would settle it.
- The day-15 fit takes the faster relaxation as the main one (τ 0.007 s against 1-3 s at
  the other stages); m at day 15 therefore describes a different relaxation, a limit to
  state alongside the result.
