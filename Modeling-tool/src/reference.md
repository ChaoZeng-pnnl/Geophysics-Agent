# Modeling-Tool Reference Sheet

Quick map of every parameter boundary, valid keyword, and unit for the six MCP
tools. All values are validated by the Pydantic schemas in `src/schema.py`.

---

## 1  PHREEQC Speciation — `modeling_run_phreeqc_speciation`

### Solution chemistry inputs

| Parameter | Type | Unit | Valid range | Notes |
|---|---|---|---|---|
| `pH` | float | — | 0 – 14 | Defaults to 7.0 |
| `temp_C` | float | °C | 0 – 100 | Defaults to 25.0 |
| `pe` | float | — | −20 – +20 | Electron activity; 4.0 is typical aerobic groundwater |
| `Fe2_mg_L` | float | mg/L | ≥ 0 | Fe(II); omit if absent |
| `Fe3_mg_L` | float | mg/L | ≥ 0 | Fe(III); omit if absent |
| `sulfate_mg_L` | float | mg/L | ≥ 0 | S(6) |
| `sulfide_mg_L` | float | mg/L | ≥ 0 | S(−2); use with low pe only |
| `Ca_mg_L` | float | mg/L | ≥ 0 | |
| `Mg_mg_L` | float | mg/L | ≥ 0 | |
| `Na_mg_L` | float | mg/L | ≥ 0 | |
| `K_mg_L` | float | mg/L | ≥ 0 | |
| `Cl_mg_L` | float | mg/L | ≥ 0 | |
| `alkalinity_mg_L_as_CaCO3` | float | mg/L as CaCO3 | ≥ 0 | Passed to PHREEQC as `"120 as CaCO3"` |
| `minerals` | list[str] | — | see §4 | Override the default target mineral list |
| `output_label` | str | — | — | Writes `speciation_{label}.json` to `MODELING_OUTPUT_DIR` |

### phreeqpython solution dict keywords (PHREEQC master species)

PHREEQC accepts element symbols (case-insensitive) or valence-specific forms:

```
pH, pe, temp, units
Fe, Fe(2), Fe(3)
S, S(6), S(-2)
Ca, Mg, Na, K, Cl
Alkalinity  (string suffix: "as CaCO3", "as HCO3")
C, C(4), C(-4)
N, N(5), N(-3)
Mn, Zn, Cu, Al, Si
```

> **`units`** is always set to `"mg/l"` internally. Do not pass raw mol/L values.

---

## 2  Equilibrium Precipitation — `modeling_simulate_equilibrium_precipitation`

Same chemistry inputs as §1 plus:

| Parameter | Type | Notes |
|---|---|---|
| `minerals_to_allow` | list[str] | Defaults to all `allow_fast_precipitation` + `allow_equilibrium_check` phases (see §4) |

### Output: `amounts_precipitated_mol_L`
Values > 0 mean the mineral precipitated; values ≤ 0 mean it dissolved.
Units: mol per litre of solution.

### Caveats
- This is a **thermodynamic equilibrium** calculation — kinetics and induction
  periods are not modelled.
- The sentinel value `−100` (PHREEQC internal) is filtered; only computable SIs
  are returned.

---

## 3  OpenPNM Pore Network — `modeling_build_pore_network`

| Parameter | Type | Unit | Valid range | Notes |
|---|---|---|---|---|
| `n_side` | int | — | 3 – 30 | Total pores = n_side³; ≥ 5 recommended |
| `mean_pore_diam_um` | float | µm | 0.1 – 1000 | Mean of lognormal pore diameter |
| `std_pore_diam_um` | float | µm | > 0 | σ of pore diameter; std/mean < 2 for stable fit |
| `throat_diam_fraction` | float | — | 0.1 – 0.95 | Mean throat/pore diameter ratio |
| `throat_diam_std_fraction` | float | — | 0.01 – 0.3 | Std of throat/pore ratio |
| `spacing_um` | float | µm | > mean_pore_diam_um | Lattice spacing (centre-to-centre) |
| `random_seed` | int | — | any | For reproducibility |

### Output units

| Field | Unit |
|---|---|
| `mean_pore_radius_m` | m |
| `std_pore_radius_m` | m |
| `mean_throat_radius_m` | m |
| `specific_surface_area_m2_m3` | m² m⁻³ |
| `pore_radius_percentiles_m` | m (keys: "10","25","50","75","90") |

---

## 4  SIP Parameter Estimation — `modeling_estimate_sip_parameters`

### Input parameters

| Parameter | Type | Unit | Valid range | Notes |
|---|---|---|---|---|
| `mean_pore_radius_m` | float | m | 1e-8 – 1e-2 | From §3 output |
| `std_pore_radius_m` | float | m | > 0 | |
| `fluid_conductivity_S_m` | float | S/m | > 0 | 1 mS/cm = 0.001 S/m; 100 mS/cm = 0.1 S/m |
| `ionic_strength_mol_L` | float | mol/L | ≥ 0 | From PHREEQC §1 output |
| `surface_conductance_S` | float | S | 1e-12 – 1e-6 | Σs; estimated from ionic strength if omitted |
| `zeta_potential_V` | float | V | typically −0.1 – 0 | Only used if `surface_conductance_S` is None (deprecated path) |
| `porosity` | float | — | 0 – 1 | |
| `specific_surface_area_m2_m3` | float | m² m⁻³ | ≥ 0 | From §3; estimated as 3φ/r if omitted |

### Physical model (Revil & Florsch 2010)

```
τ_i  = r_i² / (2 · D_eff)          D_eff = 1.3×10⁻⁹ m²/s
m_i  = Σs / (σ_fluid · r_i/3 + Σs)  [sphere geometry]
c    ≈ 1 − σ_ln / π                 σ_ln = log-std of pore radii
```

### Surface conductance empirical scaling (Weller et al. 2010)

```
Σs ≈ 5×10⁻⁹ · √(I / 0.01)  S       I in mol/L
```

Typical values:
- Clean quartz sand: Σs ~ 1–5 × 10⁻⁹ S
- Iron-(hydr)oxide coated: Σs ~ 1–5 × 10⁻⁸ S
- Iron-sulfide (FeS) coated: Σs ~ 5×10⁻⁸ – 1×10⁻⁷ S (electronic path adds to EDL)

### Dukhin number

```
Du = Σs / (σ_fluid · r)
Du > 0.1  →  surface polarisation dominates
Du < 0.01 →  bulk fluid conductance dominates
```

### Output units

| Field | Unit |
|---|---|
| `tau_mean_s` | s |
| `tau_range_s` | [s, s] |
| `peak_frequency_hz` | Hz |
| `chargeability_mean` | dimensionless (0–1) |
| `surface_conductance_S` | S |
| `debye_length_nm` | nm |

---

## 5  Precipitation Pore Effect — `modeling_simulate_mineral_precipitation_effect`

| Parameter | Type | Unit | Valid range | Notes |
|---|---|---|---|---|
| `mineral` | str | — | see §6 | Informational; picks correct surface conductance hint |
| `volume_fraction_precipitated` | float | — | [0, 1) | Fraction of pore space filled |
| `mean_pore_radius_m` | float | m | > 0 | Initial mean pore radius |
| `std_pore_radius_m` | float | m | > 0 | |
| `porosity_initial` | float | — | (0, 1) | |
| `fluid_conductivity_S_m` | float | S/m | > 0 | |
| `surface_conductance_precipitate_S` | float | S | optional | Σs of new mineral surface; if omitted inherits ionic-strength estimate |

### Pore-coating geometry model

```
r_new  = r_old · √(1 − Vf)
φ_new  = φ_old · (1 − Vf)
Sp_new = 3 · φ_new / r_new          (may increase if Vf > 0)
```

---

## 6  Mechanistic Interpretation — `modeling_interpret_sip_mechanism`

### Input map

| Parameter | Unit | Source |
|---|---|---|
| `observed_tau_s` | s | Cole-Cole fit (Characterization-tool) |
| `observed_chargeability` | — | Cole-Cole fit |
| `observed_sigma_imag_peak_uS_cm` | µS/cm | SIP feature extraction |
| `observed_sigma_real_S_m` | S/m | SIP feature extraction |
| `prev_tau_s`, `prev_chargeability` | s, — | Previous time-point |
| `supersaturated_minerals` | list[str] | §1 output |
| `saturation_indices` | dict[str, float] | §1 output |
| `pe` | — | §1 aqueous state |
| `ionic_strength_mol_L` | mol/L | §1 aqueous state |
| `fluid_conductivity_S_m` | S/m | §1 or measurement |
| `mean_pore_radius_m` | m | §3 output |
| `porosity` | — | §3 output |
| `sip_parameter_estimate` | dict | §4 `.model_dump()` |

### Five mechanisms evaluated

| Mechanism | Key diagnostic |
|---|---|
| `fluid_sigma_dominated` | σ_imag/σ_real < 0.02 **or** fluid conductivity changed > 20% |
| `surface_polarization` | Du > 0.1 **and** observed τ within 0.5 decades of r²/2D_eff |
| `pore_length_scale_change` | log10(τ_new/τ_old) > 0.3 decades while m is stable (< 30% change) |
| `redox_mineral_surface` | conductive mineral supersaturated (SI > 0) **and** pe in stability field |
| `artifact_dominated` | (requires QC flags from Characterization-tool; pass via calling code) |

### Confidence levels

| Level | Meaning |
|---|---|
| `high` | Multiple independent lines of evidence agree |
| `medium` | Single diagnostic passes threshold |
| `low` | Insufficient data or conflicting evidence |

---

## 7  Mineral Reference

### Target minerals and kinetic policy

| Mineral | Formula | Policy | IP-active? | τ range (s) |
|---|---|---|---|---|
| Mackinawite | FeS | `allow_fast_precipitation` | Yes (electronic) | 4×10⁻⁴ – 4×10⁻² |
| Pyrite | FeS₂ | `report_si_only` | Yes (electronic) | 4×10⁻² – 15 |
| Greigite | Fe₃S₄ | `allow_fast_precipitation` | Yes (electronic) | 1×10⁻³ – 1×10⁻¹ |
| Siderite | FeCO₃ | `allow_equilibrium_check` | Weak (EDL) | 1×10⁻² – 1 |
| Goethite | α-FeOOH | `allow_equilibrium_check` | Weak (EDL) | 4×10⁻⁶ – 1×10⁻² |
| Ferrihydrite | Fe(OH)₃ | `allow_equilibrium_check` | Weak (EDL) | 4×10⁻⁸ – 1×10⁻⁴ |
| Lepidocrocite | γ-FeOOH | `allow_equilibrium_check` | Weak (EDL) | — |
| Calcite | CaCO₃ | `report_si_only` | No | — |
| Dolomite | CaMg(CO₃)₂ | `report_si_only` | No | — |
| Aragonite | CaCO₃ | `report_si_only` | No | — |

### pe stability fields at pH ≈ 7

| Mineral | Stable when pe … |
|---|---|
| Mackinawite, Pyrite, Greigite | < 0 (reducing) |
| Siderite | −4 to 0 |
| Goethite, Ferrihydrite, Lepidocrocite | > 2 (oxidising) |
| Calcite, Dolomite | any |

---

## 7b  Measured Calibrations — fitted, not assumed

> The agent cannot read this sheet (MCP resources are not bound as tools). The
> canonical source is the `modeling_column_calibration` tool, which returns the
> values below as ready-to-pass argument blocks, including the distribution
> width (0.3 × radius) and porosity (0.35) the fit assumed. Change both together.

The forward model's defaults (`mean_pore_radius_m` 10 µm, `Sigma_s_ref` 5e-09 S
at I = 0.01 mol/L, `D_eff` 1.3e-09 m²/s) are generic values for quartz /
iron-oxide sediment. They are a starting point, not a property of any particular
column, and on the columns measured here they are wrong by enough to matter.

Fitted against the real series with `modeling_estimate_forward_parameters`
(`hold_surface_diffusivity=True`, residuals weighted by between-run scatter from
`characterization__series_reproducibility`):

| column         | runs | pore radius        | Sigma_s            | vs scaled default | reduced chi2 |
|----------------|------|--------------------|--------------------|-------------------|--------------|
| col32_1mMNaCl  | 3    | 2.77 ± 0.05 µm     | 5.70e-09 ± 3.0e-10 S | 3.6x            | 0.98         |
| col11_10mMNaCl | 6    | 13.7 ± 1.1 µm      | 1.27e-07 ± 3.7e-08 S | 25x             | 0.63         |

Compare Sigma_s against the *scaled* default, `Sigma_s_ref * sqrt(I / I_ref)`,
not against 5e-09 itself: at I = 0.001 the default is 1.58e-09 S.

Two things follow.

**Use these per column, not globally.** The two columns differ by 5x in pore
radius and 22x in Sigma_s, so there is no single calibration for "these columns"
and the shipped defaults have deliberately not been changed. Pass the row above
for the column being modelled; for any other column, fit it.

**D_eff was held, not measured.** Three unknowns are seen through two observables
— tau constrains r²/D_eff and chargeability constrains Sigma_s/r — so one has to
come from outside the data. D_eff is the least free of the three, being bounded
by the bulk ionic diffusivity, so it is the one held. Every radius and surface
conductance above is conditional on D_eff = 1.3e-09 m²/s, and an independent
pore radius (XCT, mercury intrusion) would break the degeneracy properly and
make all three recoverable.

With these values the model reproduces both series: residuals fall to within
0.5 sigma on tau and chargeability, from +239 and -16.9 sigma on col32 under the
defaults.

## 8  Unit Conversion Quick-Reference

| Quantity | Common field unit | SI (tool input) | Factor |
|---|---|---|---|
| Fluid conductivity | mS/cm | S/m | ÷ 100 |
| Fluid conductivity | µS/cm | S/m | ÷ 1×10⁶ |
| Imaginary conductivity | µS/cm | S/m | ÷ 1×10⁶ |
| Pore radius | µm | m | × 1×10⁻⁶ |
| Relaxation time τ | ms | s | × 1×10⁻³ |
| Ionic strength | mmol/L | mol/L | × 1×10⁻³ |
| Concentration | mg/L | mg/L | (no conversion — tool uses mg/L) |

---

## 9  Environment Variables

| Variable | Default | Purpose |
|---|---|---|
| `PHREEQC_DATABASE` | *(empty → phreeqpython default `phreeqc.dat`)* | Override PHREEQC thermodynamic database |
| `MODELING_OUTPUT_DIR` | *(empty → no file written)* | Directory for JSON result files |

Valid database names (phreeqpython bundled): `phreeqc.dat`, `llnl.dat`, `wateq4f.dat`, `minteq.dat`, `sit.dat`.
