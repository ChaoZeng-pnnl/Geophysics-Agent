# Synthetic column with known truth

Scores the interpretation chain where the answer is known. Four scenarios, seven
stages each (days 0-60): **A** fluid only (salinity pulse 300 → 2400 → 400 µS/cm),
**B** surface only (Σs ×1.6 from day 20 at constant fluid), **C** both, **D** nothing
changes, noise ×3.

Truth uses the tools' own physics (`estimate_sip_parameters`, Σs = Σs,ref (I/I_ref)^b S(t),
b = 0.35). What is *not* the fitted model, so the test is not circular:

- the spectrum: main Cole-Cole (c = 0.35) plus an unmodelled relaxation above the
  band (300 Hz), swept 0, 0.25, 0.5, 1× the main amplitude at the reference stage;
- the band (0.01-100 Hz, 8 / decade) and noise (2%, D 6%), 3 replicates per stage;
- the fluid: each stage's measured value carries 5% error.

Run order: `make_synthetic.py` (Modeling venv) → `fit_spectra.py` (Characterization venv)
→ `evaluate.py` (Modeling venv). Outputs in `out/`.

## Result (`out/summary.md`, `out/evaluation.json`)

| unmodelled HF term | verdicts right | false changes (stages) | missed (stages) | pooled b (true 0.35) |
|---|---|---|---|---|
| none (matched) | 3 / 4 | 4 / 22 | 0 / 7 | 0.36 |
| 0.25× | 2 / 4 | 5 / 22 | 1 / 7 | 0.65 |
| 0.5× | 3 / 4 | 3 / 22 | 1 / 7 | 0.80 |
| 1× | 2 / 4 | 0 / 22 | 7 / 7 | 0.81 |

With matched spectra the chain is right where it matters: m is recovered within 1-2%,
τ is resolved, b = 0.36, and every planted surface change is found. Two defects
account for every wrong answer.

### 1. The fluid-only residual ignores the error in the measured fluid

Matched scenario A flags days 10 and 20 (+3.4σ, +4.6σ) although nothing changed: their
measured fluid is 10% high, inside its 5% error. `fluid_only_chargeability` takes the
fluid as exact, so once m is precise (~1%) an ordinary fluid error reads as a surface
change. All four matched false changes are this. `stage_fluid_robustness` does not
catch it: it shifts every stage's fluid together, which cannot reveal an error at one
stage, and called the false result robust (100%).

### 2. An unmodelled spectral term biases m, and the bias depends on salinity

A second relaxation above the band is absorbed by the single Cole-Cole fit: fitted m is
1.3-2.6× the truth, and the factor changes with the fluid, so it does not cancel
between stages. b fitted across the salinity step comes out 0.65-0.81, and the
fluid-only test then flags fluid-only stages (A, D) at 0.25-0.5×, and at 1× misses the
whole planted change in B and C. This is the misfit visible in figure 6a, quantified:
on the real spectra a two-term σ″ model is preferred by BIC in 20 of 22 cases.

## After the fixes (`out/summary.md`)

1. `modeling_fluid_only_chargeability` takes `fluid_conductivity_std_sm` and carries each
   stage's fluid error -- and the reference stage's, which moves every prediction -- into
   the prediction; `stage_fluid_robustness` and `chargeability_error_tolerance` pass it on.
2. `characterization__fit_sigma_imag_spectrum` fits one and two Cole-Cole terms and keeps
   two when BIC prefers them by > 10; m comes from the term with more in-band σ″. Between
   0 and 10 the two models' disagreement is added to d_sigma's error.
3. `modeling_fit_surface_salinity_exponent` flags a b outside 0-0.5 (the double-layer
   range) by more than 2σ as `physically_plausible: false`, and the agent is told not to
   base a verdict on it.

| unmodelled HF term | verdicts right (before → after) | false changes (before → after) | b | flagged |
|---|---|---|---|---|
| none | 3/4 → **4/4** | 4 → **0** | 0.36 | no |
| 0.25× | 2/4 → 2/4 | 5 → 3 | 0.65 | **yes** |
| 0.5× | 3/4 → 3/4 | 3 → 0 | 0.82 | **yes** |
| 1× | 2/4 → 3/4 | 0 → 1 | 0.92 | **yes** |

With matched spectra every verdict and every stage is right. With an unmodelled term
above the band the raw verdicts still err, because that term peaks outside 0.01-100 Hz:
only its low flank is in band, the two-term fit keeps it in about 12% of spectra at 2%
noise, and its salinity-dependent bias lands in b. But b then lies outside 0-0.5 in
every such case and is flagged, so an agent following its instructions reports
"undetermined" instead of a wrong verdict: no false claim, at the cost of no answer.

Where a second relaxation shows *inside* the band, as in the real spectra, the two-term
fit recovers the main amplitude within 3% (tests, `test_sigma_imag_two_terms.py`).

**Limit found on the way.** "Main" is the term with more in-band σ″, and which term that
is can switch between stages (SMI day 15, apatite pair 1 day 7): m then describes a
different relaxation at that stage. The fit reports both terms so this can be seen.

## The fixes, as first proposed

1. Carry each stage's fluid error into the fluid-only prediction (and let the
   robustness tool draw independent per-stage fluid errors, not one shared shift).
2. Fit σ″ with the model the data support: a second term (or BIC-selected order), so
   the chargeability of the main relaxation is not inflated by what lies above the
   band; report the model choice as part of the uncertainty.

Re-running this test after each fix gives the before/after that belongs in the paper.
