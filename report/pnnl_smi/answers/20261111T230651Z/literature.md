*What does the literature say about how iron-mineral precipitation changes SIP chargeability and relaxation time? Cite the sources.*

The literature I found points to a consistent direction for metallic or electronically conductive iron phases. Precipitation raises chargeability, and often raises τ too. I found no direct evidence in the corpus for non-conductive Fe(III) (oxyhydr)oxide coatings on silicate sand. I answered from this one search only; this is a literature-only question, so I made no figure.

## Evidence by system

### 1. Zero-valent iron (Fe⁰) with hydroxide and carbonate precipitates
- **Slater, Choi & Wu (2005), *Geophysics* 70(4), G87–G94, doi:10.1190/1.1990218.**
  - They forced Fe(OH)₂, Fe(OH)₃, FeCO₃ and Fe₂(CO₃)₃ to form on Fe⁰ surfaces in sand columns. Before and after measurements were made at the same electrolyte composition and activity, which removes the fluid-conductivity confounder.
  - Precipitation "increases the magnitude of the phase peak and shifts the position of the phase peak to lower frequencies." In Cole-Cole terms, normalized chargeability (mₙ) and relaxation time (τₙ) both rose. The phase peak shift was seen at both 30% and 70% Fe⁰.
  - Their explanation for mₙ is that precipitates roughen the metal surface and raise the specific surface area. Their explanation for τₙ is a larger effective polarizable particle size. These are interpretations, not independently verified.
  - The same work found that polarization magnitude scales linearly with Fe⁰ surface area. It also found that an oxidation-only experiment was not detectably sensitive to the level of oxidation of the Fe⁰ surface (Slater, Korte & Baker, 2003–2005 DOE report, doi:10.2172/861332).
- **Slater et al. DOE report (doi:10.2172/861332)** also fits τ = 1.98×10⁻⁷·S_A^1.79 to Fe⁰ surface area in a permeable reactive barrier, so τ increases with reactive iron surface area.
- **Ma et al. (2025), *JGR Solid Earth*, doi:10.1029/2024jb030107** (ZVI–activated carbon–sand mixtures). The phase peak moves to lower frequency as the ZVI ages. σ′ rises where the same sample was not re-saturated each time, which the authors attribute to accumulating conductive corrosion products.
- **Wu et al. (2008, 2009)** appear only in a reference list I retrieved (Emerson et al., 2021, PNNL report, doi:10.2172/1835069). The titles are "iron oxide versus calcite precipitation in granular ZVI columns" and "Calcite precipitation dominates the electrical signatures of ZVI columns." I did not read their contents. The titles alone are a reminder that non-iron phases can dominate the signal.

### 2. Iron sulfide (FeS)
- **Ntarlagiannis, Doherty & Williams (2010), *Geophysics*, doi:10.1190/1.3467759** (abiotic FeS).
  - Normalized chargeability scales linearly with FeS mass (Mn = 1.56·FeS + 0.003, R² = 0.99, per the figure summary).
  - The authors state that abiotic FeS affects mainly phase magnitude and normalized chargeability. They contrast this with biomineralization, which has been shown to shift peak frequency and time constant.
  - The retrieved figure summaries disagree on the τ trend. One describes a plateau after a mass threshold of about 0.006 g, and another describes a non-linear shift. I would treat the τ behavior as not settled from this search.
  - They also argue that the peak frequency tracks the size of the polarizable targets (after Wong, 1979), and that precipitate particle size should stay constant under stable conditions.
- **Slater, Ntarlagiannis, Personna & Hubbard (2007), *GRL*, doi:10.1029/2007GL031840,** and **Personna et al. (2008), *JGR*, doi:10.1029/2007JG000614** (microbial FeS).
  - Anomalies of about 10 mrad appeared during FeS formation under anaerobic conditions. They disappeared on dissolution under aerobic conditions.
  - The Cole-Cole τ was interpreted as an equivalent polarizable sphere diameter, or the size of FeS-encrusted pores. Chargeability was interpreted through FeS surface area per pore volume.
  - The trends were read as pore-filling and pore-emptying (pore-size reduction and then expansion), and they appear reversible.

### 3. Iron precipitates in limestone
- **Hao et al. (2021), *Sci. Total Environ.*, doi:10.1016/j.scitotenv.2021.149641** (acidic FeCl₃ through limestone). The figure summaries I saw report chargeability increasing with precipitate mass. They also report the precipitate size distribution shifting to larger radii from 1 to 228 h. I did not see a stated τ trend.
- The corpus metadata for this paper is mixed up with Ma et al. (2025). Two records carry the Hao title with the Ma DOI. Check the citation against the originals.

### 4. Theory for the metallic-grain case
- **Revil, Florsch & Mao (2015), *Geophysics*, doi:10.1190/geo2014-0577.1,** and **Revil et al. (2015), *Geophysics*, doi:10.1190/geo2014-0578.1.**
  - τ = a²/D, with an apparent D of about 3×10⁻⁵ m²/s for pyrite and magnetite grains. Fitted values include D = 2.6–2.9×10⁻⁵ m²/s with R ≈ 0.95–0.98.
  - Chargeability scales with metallic volume fraction (M ≈ (9/2)·φₘ in the 2022 *Minerals* review in the corpus).
  - Two different relaxation-time definitions are in use: the conductivity form (peak of phase) and the resistivity form. Check which a given paper reports before comparing τ values.
- **Revil et al. (2017), *Geophysics*, doi:10.1190/geo2016-0389.1:** τ is proportional to grain size squared across several metallic minerals, with D = 0.028 m²/s.
- **Martin, Weller & Behling (2021), *GJI*, doi:10.1093/gji/ggab333:** τₙ rises only slightly with pyrite content, with a power-law exponent of about 0.3.

### 5. Fluid chemistry as a confounder
- **Placencia-Gómez & Slater (2015), *J. Appl. Geophys.*, doi:10.1016/j.jappgeo.2015.11.001** (pyrite columns with FeCl₃ and FeSO₄).
  - Pore-water σ_w, ion type and redox reactions changed φ and total chargeability, with a smaller effect on mean τ.
  - Higher φ and chargeability in the single column were attributed to secondary minerals. These formed either in the pore space or as coatings that raise specific surface.

## Synthesis
| Quantity | Typical reported response to iron precipitation | Confidence |
|---|---|---|
| Chargeability / phase magnitude | Increases (linear with FeS mass; increases after Fe⁰ precipitation; increases with iron mass in limestone). | Fairly consistent across studies, but mostly for conductive phases. |
| τ | Increases when precipitation enlarges the effective polarizable particle (Fe⁰, limestone size distribution). Interpreted as pore-size reduction in microbial FeS. Little change or plateau in abiotic FeS. | Mixed. Interpretation depends on the system. |

## Limitations
- The results come from electronically conductive phases (Fe⁰, FeS, pyrite, magnetite), where the polarization is partly or wholly electrode-type. They should not be carried over to insulating Fe(III) oxyhydroxide coatings on silicate sand, where polarization is double-layer controlled. No direct measurement for that case turned up in this search. Mellage et al. (2018, doi:10.1021/acs.est.7b04420) used ferrihydrite-coated sand, but I only retrieved its methods, not its results.
- Several of these studies identify the mineral from geochemical modeling, visual evidence or SEM. SIP alone does not identify a mineral.
- Fluid conductivity and ionic strength change both m and τ. Only Slater et al. (2005) explicitly held the electrolyte constant before and after precipitation. In other studies the fluid effect is not separated.
- Several corpus records have mismatched titles, authors or DOIs. I cited from the content and checked DOIs against it where I could, but the references should be verified before use.
