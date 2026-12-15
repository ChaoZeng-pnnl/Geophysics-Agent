**The data do not show a change in the solid surface, so I can't name a stage where it started. Chargeability stays within the range the measured pore-fluid change predicts at every stage. That is not proof the surface didn't change.**

**Observations** (from the σ″ fits and `col84_fluid`)
- Chargeability m stays between 0.0394 and 0.0421 across days 0–60. That is a 1.07-fold range, with single-fit errors of about 0.001.
- Pore-fluid conductivity moves from 326.9 µS/cm (day 5) down to 273.4 µS/cm (day 60). That is a 1.2-fold range. The NaCl-equivalent ionic strength drops from 2.9 to 2.5 mM.
- τ is 23.5–33.5 ms. It is resolved at all stages, and the fluid change does not predict it.

**Model results**
- **Confounder budget:** the verdict is `mostly_fluid`. m·σw, the surface term, spreads 7.5%, from 0.00112 to 0.00130. It is lowest at day 60 and highest at day 5, and no stage was excluded from the fold-change.
- **Fluid-only chargeability:**
  - I anchored the surface conductance at day 0 and predicted every other stage from its measured fluid, with the surface unchanged.
  - I tried two readings of "unchanged": Σs constant, and Σs ∝ √I.
  - Every stage lands within 2σ of both predictions. Both readings give `fluid_explains`.
  - The largest residual is −1.2σ (day 60, Σs constant). Under Σs ∝ √I the largest is 0.43σ (day 10).
  - The prediction used a pore radius of 10.1 µm (r = 1.01e-5 m) from a forward fit with D_eff held at 1.3e-9 m²/s. No calibration exists for col84. The prediction barely depends on r.
- **Robustness:** the verdict was `fluid_explains` in 12 of 12 runs (100%). The runs shifted all stages' fluid by −1, 0 and +1σ, used Σs exponents of 0 and 0.5, and used day 0 or day 5 as reference.
- **Surface exponent:** I did not fit it. The ionic strength changes only about 20% and there is no salinity step. The two fixed readings bracket it, and they agree.
- **Chargeability error tolerance:** I did not run it. It tests how far a surface-change verdict can be pushed, and there is no such verdict here.

**Interpretation**
- Nothing here needs a change in the solid surface, so there is no onset stage to report.
- **Day 10:** τ falls to 23.5 ms, about 2.4–2.7σ below days 0, 5 and 30, while m is normal. A fluid change cannot move τ in this model. It also reverses: τ is back to about 32 ms at day 20, with no matching fluid shift. The 2.4–2.7σ figure uses single-fit errors that exclude digitizing error and are optimistic. I read it as a single odd spectrum, not as a surface change. I can't separate a real transient from digitizing or fit noise.
- **Slow τ drift:** τ drifts from about 33 ms to 29 ms over days 30–60, within 1σ per step. That also does not support a surface change.

**Limitations**
- **Sensitivity:** with σ(m) of about 3%, only a surface change larger than roughly 6–8% in Σs/r would be detectable. A smaller change, or one that keeps Σs/r constant, such as coating that alters r and Σs together, would be invisible.
- **Assumed fluid error:** I assumed a 5% error on each fluid value, because the digitized record has none. If the true error is much smaller, the verdict could change.
- **Bulk conductivity:** the bulk σ′ is a single 60 µS/cm label at every stage, not a measurement. The chargeability uses it and its error is not propagated. I did not use it to infer the fluid.
- **Fluid and axis:** the fluid is a NaCl equivalent, which understates ionic strength if Ca or phosphate is present. The fluid stage days match the SIP stage days, so no time-axis mapping was needed. Whether the column was flowing or static is not in the files.
- **Not chemistry:** the forward-fit χ²ᵣ of 2.5 means the model does not match within the stated errors, so the radius and Σs are calibration constants, not properties. Nothing here identifies a mineral.
- **No Kramers-Kronig check:** only σ″ was digitized, so there is no complex spectrum to test.

**What would decide it:** independent Σs or pore-size measurements (BET/CEC, XCT/MICP), replicate spectra, and a salinity step to fit the exponent b.

**Figure:** observed m against time with the day-0-anchored fluid-only prediction. It shows the 1σ and 2σ bands for the Σs-constant case and the Σs ∝ √I curve, with the day-0 reference marked.