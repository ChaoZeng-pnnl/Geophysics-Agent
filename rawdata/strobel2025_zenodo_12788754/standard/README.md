# Standard-format data: ZnBr2 injection, column OM01 (Strobel et al. 2025)

## Source and license

- Paper: Strobel, C., Störiko, A., Cirpka, O. A., & Mellage, A. (2025). Are we there yet? A critical experimental assessment of the application of induced polarization for monitoring geochemical processes. *Water Resources Research* 61, e2024WR038567. https://doi.org/10.1029/2024WR038567
- Data and code: Zenodo 12788754, https://doi.org/10.5281/zenodo.12788754, MIT license.
- Archive kept unchanged at `../DataPublication.zip`. The extracted copy in `../DataPublication/` is read-only input. Nothing in it was edited.

## What this folder contains

`ZnBr2_OM01/`

- `YYYYMMDD_OM01_ZnBr2-{top,mid,bot}_<n>.csv`: 645 SIP sweep runs, 215 sweeps × 3 electrode pairs. Each is an O&E PSIP export with one response channel (7, 8 or 9) and that channel's Magnitude, Phase and Impedance columns. Each has a `.csv.meta.json` sidecar.
- `20230508_OM01_ZnBr2-outflow.csv` and `-inflow.csv`: monitoring sheets from `Geochem_data.xlsx` (sheets `ZnBr2_OUT_OM01` and `ZnBr2_IN_OM01`), with EC, flow, pH and ion concentrations. Each has a sidecar.
- `manifest_sip.csv`: for each derived run, the raw file it came from, the SHA-256 of that raw file, the pair, the channel, and the original header date.

`validation_scripts/`: the four scripts that produced the derived files and the validation results below.

## How the files were derived

1. **Pair split.** The raw channel-3 export holds three electrode pairs in one file (top = Chan-7, mid = Chan-8, bot = Chan-9). Each pair was written as a separate file with the header and that pair's columns; the other columns were dropped. Frequency, timing and loop columns were kept.
2. **Dates.** The instrument clock was not set: every raw header reads 2012. The header `Date` and `Time` were replaced with the GMT stamp from the raw filename. The original value is kept in `manifest_sip.csv`.
3. **Geometric factors.** From `SIP_data/GeomFactors.xlsx`, row for column 7, in metres, converted to cm: top 2.00 cm, mid 2.14 cm, bot 2.28 cm (`geometric_factor_cm` in each sidecar).
4. **Replicates.** The index `_<n>` is the order of the raw files within each day for each pair. It does not correspond to any index in the archive.
5. **Excluded.** Two `.log` files in `SIP_data/ZnBr2/` match "ch3" but are not data.

## Time conventions

- SIP timestamps are GMT (from the filename).
- Monitoring timestamps are as recorded in the workbook: sampling start, local time (CEST). The paper's `readSIPdata.m` applies a +2 h correction to SIP times to put them on the experiment clock.
- Time zero is 8 May 2023 09:15 for the ZnBr2 injection (`T0` in `readSIPdata.m`). The first outflow sample is 8 May 09:11.

## Validation done

| Check | Result |
|---|---|
| ETL parse (5 files: top, mid, bot, outflow, inflow) | All pass. SIP runs stored with 2023 timestamps. |
| Δσ″ at 1 Hz vs paper `ionex_sip_src/data/ZnPhys.csv` | Slope 1.00000 for each pair. Max residual 0.0007 / 0.0020 / 0.0025 µS/cm against paper ranges of about 0.5–0.9 µS/cm. Residuals are near-constant offsets, which points to the baseline reference. |
| Bromide and Ca + Mg outflow vs paper `ZnChem.csv` | 32 samples each. Median relative difference about 1e-10; max 6 % (Br) and 2 % (Me). |
| Paper posterior vs observed Me and bromide (11 times) | 90 % band covers 5/11 (Me) and 3/11 (tracer). Tracer peak under-predicted (20.4 vs 22.3 mmol/L). |
| Zn | Zero at all observed times; model median is also zero. Not a strong test. |

Output files for these checks: `validation_delta_sigma_pairs.csv` in this folder.

## Known limitations

- **No Zn in the workbook.** The `ZnBr2_OUT_OM01` sheet has no Zn values. The paper's `ZnChem.csv` has a Zn column, and its source is not documented in the archive.
- **Frequency for Δσ″ is undocumented.** The best match is at 1 Hz, selected from 41 frequencies. The paper does not state its frequency, so this matches the paper's numbers but is not an independent test of the frequency choice.
- **Baseline for Δσ″ is undocumented.** Our baseline is the mean of pre-injection sweeps. The residual offsets above suggest the paper's baseline differs slightly.
- **Single geometric factor per pair.** The sidecar format allows one geometric factor per run; each pair has one, but the factor is for the whole electrode pair, not per measurement.
- **Monitoring sheets are not joined to SIP runs.** Fluid EC is in its own series. Linking fluid to SIP stages is left to the analysis.
- **Model not rerun.** The paper's posterior is compared with the data; the agent's own model has not been run on this case.
- **Environment.** The project virtual environments in this repo do not load (missing `libpython3.11`). The scripts were run with a scratch venv (pandas, openpyxl, scipy, zarr, xarray, pyarrow, pydantic).
