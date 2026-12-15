*What could cause this according to the literature, and what single measurement would make it firm?*

The literature offers several candidate causes of the rise in m between day 26 and day 55, but none of it measured this layer, so it can't pick one. Relative to what's measured in this layer, the literature mostly describes processes that were seen in other columns.

## Possible causes from the literature

| Candidate | What the literature says | How well it fits this layer |
|---|---|---|
| **Pore-fluid change** (salinity, EDL) | Wu & Peruzzo (2020) report that σ″ rises and τ falls with salinity, citing Gurin et al. (2015). They also note that studies disagree on how chargeability scales with salinity. Iván et al. (2026), on arid soils with clay, found m rising with fluid conductivity up to about 0.1 S/m and falling above that. | The sign is not settled. Derived pore water falls from about 350 to about 300 µS/cm (0.03 S/m, inside the rising branch in the soil study). In the surface-conduction limit that fall would raise m. The literature gives no consistent prediction for this fluid change, and the Iván result comes from different sediments. |
| **Solid-phase evolution of the SMI-influenced sediment** | Emerson et al. (2024, J. Contam. Hydrol.) and Emerson et al. (2021, PNNL-30440) describe a dynamic SIP response to sulfur-modified iron (SMI) in sand and Hanford sediment. Chargeability and τ generally rose first and then fell. The authors tie the lower-frequency peak shifts (from about 13 Hz to 0.2–0.5 Hz) to changes in mineralogy, iron adsorption, or particle size and porosity. pXRD confirmed alteration after 77 days. | Those columns had SMI mixed in the sediment and were static. Here the sediment layer contains no SMI and sits downstream of the 100 wt.% layer under constant flow. My own hypothesis, not stated in the sources, is that iron or sulfur species released from the upstream layer could coat or alter this layer. |
| **Iron-sulfide or oxide coating** | Per PNNL-30440, SMI and ZVI additions raise σ″, while FeS additions lower σ″ at 0.01–1 Hz. | A coating would be expected to change τ and c as well as m. Here c narrows from 0.34 to 0.23, and τ (1.02, 1.66, 2.92, 1.80, 1.08 s) has no monotonic trend. That pattern doesn't point to a mechanism. |

**Limits of this reading**
- None of this identifies a mineral. SIP alone can't, and I found no solid-phase data for this layer before day 58.
- The corpus covers Fig 3.50–3.52 effluent only as figure captions. I did not find the report's own explanation for the rise in m in this layer.
- Table 3.10 (post-experiment, after polyphosphate and the flush) lists a layer after the 100 wt.% SMI layer with a BET area of 3.18 ± 0.13 m²/g, against about 5.3–5.8 m²/g for the other layers. I haven't confirmed that this is the layer in Fig 3.48, and it was measured after the polyphosphate step. It can't speak to the changes before day 58.

## The single measurement that would settle it
**Pore-water conductivity measured in this layer at each SIP session from day 15 to day 55, with ionic strength from major ions.** In practice that means a sample or interstitial port at the layer.

Why this one:
- Between day 26 and day 55 the fluid is measured only at day 46 and day 55, and those values come from the column-outlet effluent. The outlet effluent integrates every layer and isn't the water in this layer. My own doubt about the day-37 effluent spike (1,149 µS/cm) comes from exactly this.
- With per-stage fluid in hand, the confounder budget, the fluid-only prediction, the stage-fluid robustness check and the error-tolerance scan can all run. At present they can't, because day 26–33 have no measured fluid.
- A salinity step would also let me fit the surface-salinity exponent, which removes the disagreement among published scalings.

If the measured fluid at day 26–33 were about 1,100 µS/cm (like the day-37 effluent), the fluid could account for the change. If it stayed near 300–350 µS/cm, the fluid couldn't, and a surface change would have to be considered. That outcome depends on the derived fluid being right, which is circular for now.

**What this would not give:**
- It would not identify a mineral or a mechanism. That needs solid-phase work on the layer (XRD, SEM or sequential extraction, and BET against an unreacted layer). I'd treat the pore-water measurement as the decisive one for fluid versus surface, and the solid-phase work as the follow-up.
- I haven't run `modeling_rank_next_measurements`. It needs a calibrated fit of pore radius, surface diffusivity and surface conductance for this column. No calibration exists for `smi100`, and the two stages with measured fluid can't support a fit. So the choice above comes from the gaps in the stage record, not from a formal ranking.

No figure: this was a literature and design question, and the evidence plot from the last answer still applies.

**References**
- Emerson, H. P., Szecsody, J. E., et al. (2021). *Spectral Induced Polarization-Biogeochemical Relationships for Remediation Amendment Monitoring*. PNNL-30440 (DOI 10.2172/1835069).
- Emerson, H. P., Szecsody, J. E., et al. (2024). Spectral induced polarization of corrosion of sulfur modified iron in sediments. *J. Contaminant Hydrology* (DOI 10.1016/j.jconhyd.2024.104439).
- Wu, Y., & Peruzzo, L. (2020). Effects of salinity and pH on the spectral induced polarization signals of graphite particles. *Geophys. J. Int.* (DOI 10.1093/gji/ggaa087).
- Iván, V., Mary, B., Peruzzo, L., et al. (2026). Distinguishing water salinity, water saturation and clay content using spectral induced polarization. *Geophys. J. Int.* (DOI 10.1093/gji/ggag038).
