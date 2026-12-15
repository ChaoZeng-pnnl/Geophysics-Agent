# Why measured chargeability is ~0.4, and why the misfit said 91 sigma

Investigated 2026-11-05 against the real processed zone, through the deployed
services. The short answer: the 91 sigma was mostly an artefact of the
uncertainty I divided by, and of the single run I happened to pick. A real
discrepancy remains, but it is about a factor of 10, not a factor of 30.

## What was ruled out

**Not an instrument or band artefact.** The Kramers-Kronig check passes on the
full 0.1 Hz - 10 kHz band: 31 of 31 points valid, no outliers, rms residual
5e-06 %. Refitting with KK trimming on and off gives identical parameters. The
response is causal and self-consistent.

**Not a model-order error.** I first fitted one Cole-Cole element; BIC prefers
four. The four-element fit describes the spectrum far better (BIC 50.8 vs
131.8, rss/point 0.95 vs 6.42) but returns essentially the same total
chargeability, 0.410 against 0.456. The polarisation is genuinely spread over
four relaxations from 7e-05 s to 0.14 s.

**Not a geometric-factor error.** Chargeability is a ratio of impedances, so
the cell constant cancels. A wrong k would move sigma' and the formation
factor, but not m.

## What it actually was

### 1. The stated uncertainties are not reproducibility

This is the main cause and it is a flaw in how I built the comparison. The
fitting tools return a standard error from the Jacobian, which says how well a
Cole-Cole curve matches one spectrum. It does not say how reproducible the
measurement is. Across clean runs of one series:

| series         | runs | between-run sd of m | stated error | ratio |
|----------------|------|---------------------|--------------|-------|
| col32_1mMNaCl  | 3    | 0.0161              | 0.0023       | 7.1x  |
| col11_10mMNaCl | 6    | 0.1081              | 0.0049       | 22.1x |

tau is better but still 2.3x and 2.8x. So a residual expressed in units of the
within-fit standard error is inflated by roughly an order of magnitude whenever
the quantity it is compared against is a property of the series rather than of
that one spectrum. Every "inconsistent" verdict computed that way needs reading
with that in mind, including the reduced chi2 of 455 and 898 reported earlier.

### 2. I picked the outlier run

The 91 sigma came from 20240104T174751, the first run of col11. Its m is 0.456
and tau 0.0112 s. The other five clean runs in that series sit at m = 0.139 to
0.213 and tau = 0.045 to 0.066 s. The first measurement differs from everything
after it by more than the rest differ among themselves -- plausibly a freshly
packed column still equilibrating, which is a real effect worth its own look,
but not the series' typical state.

### 3. The salinity scaling is roughly right, which I got wrong first time

I reported that m barely moves between the 1 mM and 10 mM columns while the
fluid changes tenfold, and concluded the surface-conduction mechanism was
contradicted. That came from means over unfiltered fits, which included
unconverged runs (one returned tau = 1.6e-07 s with a standard error ten times
its value). Restricted to runs whose tau is resolved and whose fit is physical:

    median m:  1 mM 0.379  ->  10 mM 0.182     = 0.48x
    EDL model requires                           0.34x

Those agree within the scatter. The mechanism is not contradicted by the
salinity dependence.

### 4. A genuine magnitude gap remains

Measured m is 0.18 to 0.38. The EDL forward model gives 0.015 at 10 mM and
0.045 at 1 mM for a 10 um pore radius, with a Dukhin number of 0.005 -- its own
"weak IP response" regime. That is a factor of 8 to 10, in the direction of the
material being more polarisable than the default calibration assumes.

Fitting the calibration per column still leaves reduced chi2 at 63 (col32) and
455 (col11), but by cause 1 above those numbers are inflated; and the fit
cannot absorb between-run variation at all, because one parameter set predicts
one (tau, m) for every run in the series.

Supporting but weaker: the formation factor implied by the measurement is 1.98
at low frequency and 1.18 at high, where Archie at porosity 0.35 gives about
4.8. That is consistent with extra conduction beyond the pore fluid -- but it
depends on the cell constant, so unlike m it is not independent evidence.

## What to do about it

1. **Use between-run scatter as the uncertainty when comparing a model to a
   series.** The misfit tool should take it, and should say so when it has only
   a within-fit standard error to work with. This is the fix that matters.
2. **Compare against the series, not one run.** A median over clean runs, with
   the spread as the error bar.
3. **Raise the default surface conductance, or make it per-material.** A factor
   of 8 to 10 is a calibration statement, and the knob now exists.
4. **Look at col11's first run separately.** Something changed in that column
   over the first days that is larger than its later variation.

## What this says about the tooling

The identifiability gate did its job: it removed the unconverged fits, and once
it had, a conclusion I had drawn from unfiltered means reversed. The misfit
tool also did its job in the narrow sense -- it reported a large disagreement
rather than averaging it away -- but it was fed the wrong uncertainty, and
nothing in it noticed. That is the gap worth closing next.


---

# Resolution (same day)

The fix is in: `characterization__series_reproducibility` measures the
between-run scatter, and the misfit, timeline and estimator now prefer it over
the within-fit standard error, flagging any comparison that had to fall back.

Measured on the real series:

| series         | runs used | median m | between-run sd | within-fit sd | inflation |
|----------------|-----------|----------|----------------|---------------|-----------|
| col32_1mMNaCl  | 3 of 3    | 0.3795   | 0.0197         | 0.0023        | 8.7x      |
| col11_10mMNaCl | 6 of 11   | 0.1820   | 0.1184         | 0.0049        | 24.2x     |

tau inflates less, 2.8x and 3.1x.

## Redoing the comparison with the right denominator

| series         | uncertainty used | tau residual | m residual | verdict      |
|----------------|------------------|--------------|------------|--------------|
| col32_1mMNaCl  | within-fit       | +679.7       | -147.1     | inconsistent |
| col32_1mMNaCl  | **between-run**  | **+239.4**   | **-16.9**  | inconsistent |
| col11_10mMNaCl | within-fit       | -2.6         | -34.0      | inconsistent |
| col11_10mMNaCl | **between-run**  | **-0.9**     | **-1.4**   | **consistent** |

Two different answers, and both are useful.

**col11 cannot tell the model apart from the data.** Its chargeability varies by
65% between runs, which is wider than the gap to the prediction. The earlier
"inconsistent" on this series was an artefact of the denominator, and the right
reading is that this series constrains almost nothing. Six runs spread over
eighteen days in a column whose m moves by a factor of three are not six
measurements of one quantity.

**col32 still disagrees, and now the disagreement means something.** Three runs
agreeing to 5% put the prediction 17 sigma away on chargeability and 239 sigma
away on tau. Looking at the numbers rather than the sigmas:

    tau   predicted 0.0417 s   observed 0.00252 s    16x too slow
    m     predicted 0.0449     observed 0.3795       8.5x too small

Both are calibration-scale, and both point the same way as the default
parameters being wrong for this material rather than the mechanism being wrong.
tau = r^2/(2 D_eff), so a 16x overestimate corresponds to a pore radius about
four times smaller than the 10 um default -- around 2.5 um, which is an ordinary
value for a fine sand. The chargeability gap is a surface conductance roughly an
order of magnitude above the default.

## What changed in the conclusion

The investigation's original finding stands: the stated uncertainties were the
wrong ones, and most of the 91 sigma was that. What it got wrong was implying
the remaining gap might be the forward operator. With the right denominator and
the better-reproduced series, the residual is the size you would expect from two
uncalibrated constants, not from a missing mechanism.

The honest summary is now: the model is uncalibrated for these columns, one of
the two series is too variable to say anything either way, and the system now
reports which of those two situations it is in.
