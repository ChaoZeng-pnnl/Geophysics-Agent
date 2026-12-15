# Inverse modelling on the digitized column data

Input: `sip_digitized.csv` (3 column pairs x 5 stages of sigma''(f), plus a bulk
sigma' level per stage) and `effluent_digitized.csv` (phosphate recovery and
solution conductivity against pore volumes). Both are digitized from figures;
the files carry the digitization method per point, and the lower-confidence
points are marked `manual_center_occluded` / `manual_merged_or_occluded`.

Reproduce with:

    python3 report/digitized/run_inverse.py \
        report/digitized/sip_digitized.csv \
        report/digitized/effluent_digitized.csv

## What the loop now does

`evolving chemical state -> prediction -> comparison -> updated estimate`, with
the chemical state taken from the measured effluent record rather than from a
reactive-transport model. The effluent conductivity is the quantity such a model
would have been built to predict, and it is also the confounder that otherwise
competes with precipitation for every temporal change in chargeability, so using
it directly is both cheaper and more honest than simulating it.

## 1. tau is recoverable from 8 of the 15 spectra

Fitting a Cole-Cole relaxation to each sigma''(f) curve succeeds everywhere. It
should not be believed everywhere. Nine of the fifteen spectra are still rising
at the highest measured frequency, so the relaxation sits at or above the top of
the band and only one flank was observed; several others return tau with a
standard error larger than tau itself (up to 1072% for pair 2 / day40).

Applying both tests -- the peak must lie inside the measured band, and its
relative standard error must be at most 50% -- leaves **8 of 15** spectra that
constrain tau. The rest contribute no tau residual to any fit.

A broad relaxation is *not* treated as disqualifying. Fitted c runs 0.05-0.23
here, and c of 0.1-0.5 is ordinary for natural sediment; a shallow peak can
still sit at a well-determined frequency.

## 2. The two records do not share a time axis

SIP stages are in days, effluent samples in pore volumes, and neither file
records the flow rate relating them. Rather than guess, the timeline builder
requires `pore_volumes_per_day` and attaches no fluid chemistry without it.

For this analysis the mapping was recovered by matching the bulk sigma' decay to
the effluent conductivity decay:

    PV = 1.385 + 0.0580 x day        implied formation factor F = 8.43
    rms log residual (about +/-22%), from 48 starting points

F = 8.43 is plausible for packed sand, which is a weak independent check. This
is an inference from the shape of two curves, not a recorded flow rate, and the
+/-22% scatter propagates into everything downstream.

The multiple starting points are not decoration. This objective has several
local minima -- a faster flush with a smaller offset fits nearly as well as a
slower one with a larger offset -- and single-start runs from two different
guesses returned PV = 1.911 + 0.0533 x day (F = 6.45, +/-34%) and
PV = 2.301 + 0.0808 x day (F = 3.82, +/-47%). Those are two answers, not a
tolerance, and the confounder verdicts downstream changed with them. The tool
now sweeps 48 starts and keeps the best.

## 3. The chargeability signal is mostly the pore fluid

This is the result the measured effluent record makes possible. Pore-fluid
conductivity falls from 0.68 to 0.052 S/m -- a factor of 13 -- across the run.
In the surface-conduction limit the chargeability goes as
`m ~ Sigma_s / (sigma_w * r / 3)`, so `m * sigma_w` depends on the surface
alone and should be flat if nothing about the surface changed.

| pair | m varies | m x sigma_w varies | verdict                  |
|------|----------|--------------------|--------------------------|
| 1    | 4.70x    | 1.12x              | mostly_fluid             |
| 2    | 2.39x    | 1.82x              | surface_change_survives  |
| 3    | 4.77x    | 1.14x              | mostly_fluid             |

Most of the apparent chargeability change is the water. For pair 1 the surface
term is constant within its scatter -- no detectable surface change at all. For
pairs 2 and 3 a residual decline near 2x survives, which *could* be a real
surface change, but it is comparable to the +/-34% carried by the time-axis
mapping alone and is not separable from it with these data.

Only the stages the effluent record actually covers are used -- two per pair
under the tighter alignment. `pre` and
`day7` map to 1.91 and 2.28 pore volumes, both before the record begins at 2.37,
so no measured fluid state applies to either. This matters most for `pre`: it is
the pre-amendment baseline, and its nearest effluent sample is the injection
peak -- the saltiest water of the entire run -- when the pre-amendment pore fluid
was the freshest. Attaching it would have inverted the confounder at exactly the
point the baseline is taken from, so the timeline refuses to extrapolate.

## 4. The parameters are not recovered, and that is the finding

Fitting pore radius, surface diffusivity and surface conductance to each
timeline converges and reduces chi2 by nearly two orders of magnitude. With
physical bounds the values land in plausible ranges (pore radius 17-22 um,
D_eff ~1e-9 m^2/s). None of them is recovered:

- every parameter carries a relative standard error well above 100%
- pair 3 ends with 2 residuals against 3 free parameters, so chi2 of 0.0 is
  arithmetic rather than agreement, and the tool says so
- reduced chi2 stays far above 1, so the model does not reproduce these
  observations within their stated uncertainties at any calibration

With no identifiable tau on a timeline, the surface diffusivity has no gradient
at all -- chargeability does not depend on it -- and it comes back exactly as it
went in, reported as unrecovered rather than as a fitted value.

The physical bounds are load-bearing rather than cosmetic. Removed, and started
from a deliberately poor guess, the optimiser walks a degenerate direction out to
a pore radius of 1e22 m, because nothing in the data opposes it.

The structural reason is visible in the model rather than the data: tau depends
on pore radius and diffusivity only through `r^2/D_eff`, and chargeability
depends on surface conductance and radius only through `Sigma_s/r`. Three
unknowns are seen through two combinations, so a one-parameter family of
calibrations fits equally well and no optimiser can choose among them. The
estimator reports this instead of presenting one member of the family.

## What would change the answer

1. **The flow rate**, so days and pore volumes join without inference. This is
   the single cheapest improvement and it removes the +/-34% that currently
   limits the pair 2 / pair 3 residual trend.
2. **An independent pore radius** (XCT, or mercury intrusion) breaks the
   `r^2/D_eff` and `Sigma_s/r` degeneracies at once and makes all three
   parameters identifiable.
3. **Spectra extending above 100 Hz**, which would bring the missing seven
   relaxation peaks into band.
4. **A no-amendment control column**, without which "the signal changed" has no
   baseline.

## Limitations

- Effluent conductivity is the water that has left the column, taken as the pore
  fluid. It cannot represent the gradient an injected amendment creates.
- Ionic strength is the NaCl-equivalent PHREEQC computes for the measured
  conductance, not an analysis. A real effluent carrying calcium and phosphate
  has a higher ionic strength at the same conductance.
- Residuals use each observation's own standard error only. Digitization error,
  the pore-volume mapping and the ionic-strength equivalence are not propagated,
  so every interval quoted here is optimistic.
- Nothing here identifies a mineral. A calibration that reproduces the
  observations does not establish that anything precipitated, and solid-phase
  work remains necessary for that.


## Running it

Deployed 2026-11-05 (commit 9e83f3b). The tools are live on
https://geophysics.pnnl.gov behind `/sip-model/` and `/sip-char/`; 29 are
reachable and `report/verify_deployed_inverse.py` checks the eight new ones
plus six behaviours against the running services.

`report/digitized/agent_path.py` runs the whole analysis through registered
tools only, as two processes passing JSON, which is how the services talk over
MCP. If that script ever needs to compute something itself, the tool set has a
hole in it.

What has NOT been verified is that the agent *chooses* these tools when asked a
question in words. Every tool works when called and the handoff between services
works; the prompt routing is untested against a live model.


## Revisions, 2026-11-06 — like-for-like comparisons, and what is not robust

Four corrections change numbers above. Each was a comparison between two
quantities that only looked alike.

**1. Chargeability was the wrong quantity.** The series fit reported
sigma''_peak / sigma' as "chargeability" and described it as the forward model's
m. For a Cole-Cole it is about m/(1-m) * tan(c*pi/4)/2: 10-41x smaller here, by
a factor that tracks the spectral width c. It now reports the Seigel
m = d_sigma / (sigma' + d_sigma), which is what the model predicts; the old value
survives as `peak_loss_ratio`. Fold changes from day 30/40 to 70 become
pair 1 x4.54, pair 2 x1.14, pair 3 x8.27 (were x4.70, x2.39, x4.77). Pair 2's
chargeability is nearly flat while the fluid freshens 4.3x.

**2. The model's tau was the wrong quantity.** `tau_mean_s` is the average of
r^2/(2 D_eff) over the pore population; a fit to a measured spectrum returns the
spectrum's Cole-Cole centre. The large-pore tail makes the mean 31% long at a
spread of 0.3 and 3-170x long for wider populations. The model now reports
`tau_peak_s`, read off its own predicted spectrum, and every comparison uses it.
Both column calibrations were refitted: col32 2.42 -> 2.77 um, col11 11.85 ->
13.7 um, Sigma_s up 14-16%, reduced chi2 unchanged (0.98, 0.63).

**3. The model cannot make spectra this broad.** A single lognormal pore
population in this model gives Cole-Cole c no lower than about 0.4-0.5 however
wide it is. The apatite spectra have c = 0.05-0.23, col11 0.39, col32 0.56. The
calibrations reproduce tau and m but predict c = 0.92 on both columns; fitting the
spread reaches c = 0.64 on col32 only by giving up tau and m while D_eff is held.
More than one polarization mechanism, or one not set by pore size, is indicated.

**4. The degeneracy was being hidden by numerical noise.** In this model m
depends only on Sigma_s/r and tau only on r^2/D_eff -- exactly, not
approximately. The optimiser's default finite-difference step matched the
8-significant-digit rounding of the model outputs, so derivatives along the flat
direction were noise, and the SVD reported sub-percent errors on parameters the
data cannot separate. With an explicit step the exact degeneracy is reported.

### Fluid versus surface, redone

The m x sigma_w budget assumes small m and a surface conductance that ignores
salinity. `modeling_fluid_only_chargeability` predicts each stage's m from the
fluid with the surface unchanged, under Sigma_s constant and Sigma_s ~ sqrt(I):

| pair | budget | fluid-only, Sigma_s constant | fluid-only, Sigma_s ~ sqrt(I) |
|------|--------|------------------------------|-------------------------------|
| 1    | mostly_fluid | explains (+1.5 sigma) | surface change, m higher (+6.2 sigma) |
| 2    | surface_change_survives | explains (-1.1 sigma) | explains (-0.3 sigma) |
| 3    | mostly_fluid | explains | explains |

Pair 2's apparent surface change does not survive carrying the day-40
reference's 77% uncertainty forward. Pair 1, the best-constrained, turns on how
Sigma_s scales with salinity -- which these data cannot decide.

### None of it is robust to the time axis

`modeling_timeline_sensitivity` bootstraps the reconciliation (40 samples, 5%
effluent error, both matching rules). The inferred flow rate spans
0.020-0.070 PV/day (5-95%) and F 4.4-9.6. No pair's verdict holds in 90% of
samples: pair 1 mostly_fluid in 64-72%, pair 3 in 72-75%, pair 2's budget
verdict is stable (95-98%) but its fluid-only verdict splits. **The fluid-versus-
surface question on this column is limited by the unrecorded flow rate, not by
the SIP data.**

### What to measure next

`modeling_rank_next_measurements` on pairs 1 and 2: an independent pore radius at
+/-20% makes all three parameters identifiable (D_eff to about +/-45%); a measured
Sigma_s makes two. Replicates, a wider frequency band and fluid at every stage add
information but do not break the degeneracy. The flow rate is not scored there --
it does not inform pore parameters -- but the sensitivity result above says it
is what settles the fluid question.


## Re-evaluation against the documented protocol (PNNL-30440 Rev 1), 2026-11-06

The source report (Emerson et al. 2021, PNNL-30440 / DVZ-RPT-0049) documents what
the digitized figures could not: about 3 pore volumes of polyphosphate at
0.025 mL/min, then **about six weeks with no flow**, then an AGW flush
(Sec. 3.2.1.3, App. A.1.5). SIP stages at days 7, 12 and 30/40 fall in the static
period; day 70 is after the flush. Reproduce with
`report/apatite_protocol/evaluate.py` (run from Modeling-tool/).

**The inferred time axis was wrong; the inferred formation factor was not.**
No constant-flow mapping exists for this column, so the reconciled
PV = 1.385 + 0.058 day assigned the wrong water to most stages. But the
pre-injection stage, whose pore water is the artificial groundwater
(< 300 uS/cm; taken as 300 +/- 100), fixes the column's apparent formation factor
at 8.6-10.7 (+/- 33%), and the reconciliation's F = 8.43 agrees. The lab value for
Hanford sediment, 3.75 +/- 0.14 (Table B.3, 8-cm columns with calibrated cell
constants), does not transfer: 2.3-2.9x lower, 1.7-1.9 sigma at this precision.
The 24-in column's cell constant was estimated from geometry (App. B).

**A database defect surfaced.** Phosphate and bicarbonate species carried no
diffusion coefficients, because the donor database writes the same reactions
with the terms in another order and the port matched text literally. A 10 mM
Na2HPO4 solution read 888 uS/cm (about 1.8-1.9 mS/cm measured); after matching
reactions as order-independent sets it reads 1695. The polyphosphate injectate
now computes at about 5200 uS/cm against > 6000 reported. NaCl, and therefore every
calibration, is unchanged (1 mM: 123.19 uS/cm).

**With the protocol, every stage has a fluid state** (5 per pair, against 2
under the inferred mapping), including the pre-injection baseline:

| pair | inferred: budget / fluid-only | protocol: budget / fluid-only | protocol robustness (27 input sets) |
|------|------------------------------|-------------------------------|-------------------------------------|
| 1 | mostly_fluid / depends_on_surface_scaling | mostly_fluid / surface_change_indicated | 27/27, 27/27 |
| 2 | surface_change_survives / fluid_explains | surface_change_survives / surface_change_indicated | 27/27, 24/27 |
| 3 | mostly_fluid / fluid_explains | mostly_fluid / surface_change_indicated | 27/27, 18/27 |

Under the inferred mapping no verdict held in 90% of bootstrap samples. Under the
protocol the budget verdicts hold in all 27 combinations of AGW +/- 100 and each
effluent window +/- 1 sigma. **The time axis was the dominant uncertainty, and the
protocol removes it.**

What the stages say:

- **Injection (pre -> day 7)** measures how the surface conductance responds to
  salinity. The pore water gets about 20x saltier and m falls about 7x. Sigma_s held
  constant predicts too low an m (observed +1.8 to +2.9 sigma above); Sigma_s ~ sqrt(I)
  too high (about -2 sigma). The truth lies between: this sediment's surface
  conduction rises with salinity, but more weakly than sqrt(I). This is a material
  property, not precipitation -- and it is much of what "surface_change_indicated"
  is reporting, because the fluid-only test knows only those two scalings.
- **End of static period (day 30/40):** consistent with the fluid alone under the
  sqrt(I) reading, in every pair.
- **Post-flush (day 70):** pair 1's m is higher than the fluid explains (+3.2 sigma;
  +4.6 sigma bulk-derived), pair 2's lower (-2.5 to -3.1 sigma), pair 3 undetermined.
  The phosphorus extracts (Table 3.1) do not track this -- pair 1 has the least P --
  so the difference should not be attributed to apatite loading.
- **Bulk sigma' carries a surface signal of its own.** Fluid derived from sigma'
  with F fixed at the pre-injection stage exceeds the measured effluent at all six
  checks (1.5-2.6x; each < 2 sigma; all six the same sign, p = 0.016). After
  injection sigma' holds more surface conduction than before, consistent with the
  report's note that post-flush sigma' stays about 3x the initial value.
- **The forward model fits no version** (reduced chi2 8.6-18), consistent with its
  spectral-width limit.

Next refinement: fit the surface conductance's salinity exponent from the
injection step instead of testing only Sigma_s constant and Sigma_s ~ sqrt(I).

Figures 5-6 of the paper draft use the inferred mapping and need redrawing with
the protocol version, which becomes the primary result; the inferred version is
the comparison that shows what the protocol changes.

### The surface conductance's salinity exponent, measured

The fluid-only test knew two fixed scalings, Sigma_s constant (b = 0) and
Sigma_s ~ sqrt(I) (b = 0.5), and the injection showed the data sit between them.
`modeling_fit_surface_salinity_exponent` fits b in Sigma_s ~ I^b across a salinity
step where the surface should not yet have changed -- here the pre-injection stage
and day 7, a 20x salinity rise before the report's slow apatite precipitation.
On synthetic stages it recovers b = 0.00, 0.25 and 0.50 to within 0.01 and flags
only a stage whose surface was changed.

| pair | b (pre + day 7) | vs b = 0 | vs b = 0.5 | b with day 12 added |
|------|-----------------|----------|------------|---------------------|
| 2 | 0.32 +/- 0.08 | +4.2 sigma | -2.3 sigma | 0.29 +/- 0.07 |
| 3 | 0.37 +/- 0.07 | +5.8 sigma | -1.9 sigma | 0.36 +/- 0.05 |
| 1 | -0.23 +/- 0.49 | baseline m +/- 97%: cannot calibrate | | runs to bound |

Two independent electrode pairs agree, with either fluid version and either
calibration set: **surface conduction in this Hanford sediment scales as about
I^0.35** (pooled 0.352 +/- 0.050). Both fixed readings are rejected.

With b measured (pooled b for pair 1, which shares the sediment), the fluid-only
test asks a sharper question, and most of the earlier "surface_change_indicated"
disappears:

| pair | protocol fluid | bulk-derived fluid |
|------|----------------|--------------------|
| 1 | fluid_explains (day 70 +1.6 sigma) | day 70 +3.4 sigma |
| 2 | day 70 -3.0 sigma | fluid_explains (day 70 -0.8 sigma) |
| 3 | fluid_explains (all within 0.3 sigma) | fluid_explains |

**Through the end of the static period, the pore fluid explains every stage in all
three pairs.** The only remaining candidate surface changes are after the flush,
at day 70, in opposite directions in pairs 1 and 2, and each holds under one
fluid version and not the other. They hinge on a single unmeasured quantity: the
pore water at day 70, which the effluent tail (390 uS/cm) and the bulk-derived
value (730-1000 uS/cm) disagree about. An effluent or pore-water sample taken at
the day-70 SIP measurement would settle it.

The earlier verdicts over-called surface change because b fell between the two
fixed readings; pair 3's apparent change at days 7-12 was entirely this.

## Revision: the budget ignored chargeability errors (found on the SMI column)

`modeling_confounder_budget` formed max/min fold-changes from every m at face
value, so one stage indistinguishable from zero could set the range and decide
the verdict. It now lists such a stage (m < 2 sigma) with `determined: false`,
leaves it out of the fold-changes (`excluded_from_fold_change`), and returns
`undetermined` when fewer than two stages remain. Effect on the apatite column:

| route | pair | before | after | stage that had set it |
|---|---|---|---|---|
| old inferred mapping | 1 | mostly_fluid 4.54x | unchanged | - |
| old inferred mapping | 2 | surface_change_survives (m 1.14x) | undetermined | day40 0.040 +/- 0.030 |
| old inferred mapping | 3 | mostly_fluid (m 8.27x) | undetermined | day70 0.19 +/- 0.46 |
| protocol | 1 | mostly_fluid 27/27 | unchanged (pre left out) | pre 0.35 +/- 0.34 |
| protocol | 2 | surface_change_survives 27/27 | unchanged | - |
| protocol | 3 | mostly_fluid 27/27 | survives 18/27, mostly_fluid 9/27 | day70 0.19 +/- 0.46 |
| bulk | 2 | surface_change_survives | mostly_fluid | day40 |
| bulk | 3 | mostly_fluid | surface_change_survives | day70 |

Pair 3's earlier "mostly fluid" was right for the wrong reason: its m range came
from day 70 alone. With the determined stages, the budget (which assumes Sigma_s
ignores salinity, b = 0) sees the injection's salinity step as a surface change;
the fluid-only test with the measured b = 0.35 explains pair 3 in 27/27. The
budget is the cruder screen; the fluid-only test with fitted b is the verdict.

## Revision: two-term σ″ fits and fluid errors carried (synthetic-column findings)

`report/synthetic` (a column with known truth) showed that a single Cole-Cole fit absorbs a
second relaxation and inflates Seigel m by a salinity-dependent factor, and that the
fluid-only test read ordinary fluid scatter as a surface change because it took the fluid
as exact. Both are fixed in the tools. On this column:

- 14 of 15 spectra carry a second relaxation (BIC); τ is resolved in 12 of 15 (was 8).
  The pre-injection m values are now well determined (pair 1: 0.35 ± 0.34 → 0.088 ± 0.001).
- b across the injection: 0.13 ± 0.22, 0.58 ± 1.81, 0.14 ± 0.13 for pairs 1-3, all within
  the double-layer range 0-0.5; pooled over pair 3 alone (the others too uncertain),
  0.14 ± 0.13. The earlier 0.32-0.37 came from inflated m.
- With it, and each stage's fluid error carried, the fluid explains every stage of every
  pair, day 70 included: 27/27 input variations for pairs 1 and 3, 18/27 for pair 2.
  The day-70 "candidate surface changes" of the single-term analysis are withdrawn.
