| Service | Tool | What it does |
|---|---|---|
| Characterization | `characterization__list_datasets` | List ingested SIP series |
| Characterization | `characterization__list_runs` | List the measurements in a series |
| Characterization | `characterization__get_run_metadata` | Get one measurement's metadata and acquisition conditions |
| Characterization | `characterization__get_monitoring_series` | Get a geochemical monitoring time series |
| Characterization | `characterization__get_digitized_series` | Get the curves of a series digitized from a figure |
| Characterization | `characterization__export_sip_spectrum` | Export raw SIP spectrum arrays to JSON for plotting |
| Characterization | `characterization__run_kk_check` | Run Kramers-Kronig consistency check |
| Characterization | `characterization__fit_cole_cole_model` | Fit fixed-order Cole-Cole model |
| Characterization | `characterization__auto_select_cole_cole_model` | Auto-select Cole-Cole model order via BIC |
| Characterization | `characterization__fit_pelton_cole_cole_model` | Fit Pelton Cole-Cole model (geophysical parameterization) |
| Characterization | `characterization__fit_havriliak_negami_model` | Fit Havriliak-Negami model (two-exponent generalization) |
| Characterization | `characterization__fit_sigma_imag_spectrum` | Fit a Cole-Cole relaxation to a supplied sigma'' spectrum |
| Characterization | `characterization__series_reproducibility` | Run-to-run scatter of fitted tau and m |
| Characterization | `characterization__fit_sigma_imag_series` | Fit every stage of a digitized sigma'' series |
| Characterization | `characterization__extract_sip_features` | Extract scalar SIP spectral features |
| Characterization | `characterization__qc_series` | Kramers-Kronig check every run of a series |
| Characterization | `characterization__fit_series` | Fit a Pelton Cole-Cole model to every run of a series |
| Characterization | `characterization__features_series` | Extract spectral features for every run of a series |
| Modeling | `modeling_run_phreeqc_speciation` | Run PHREEQC solution speciation and return saturation indices |
| Modeling | `modeling_simulate_equilibrium_precipitation` | Equilibrate solution against minerals; report amounts precipitated |
| Modeling | `modeling_build_pore_network` | Build cubic pore network and compute SIP-relevant geometry (OpenPNM) |
| Modeling | `modeling_estimate_sip_parameters` | Estimate Cole-Cole τ and chargeability from pore size + EDL physics |
| Modeling | `modeling_simulate_mineral_precipitation_effect` | Estimate how pore-wall coating by a mineral changes SIP response |
| Modeling | `modeling_interpret_sip_mechanism` | Mechanistic attribution: couple pore geometry + PHREEQC to explain SIP |
| Modeling | `modeling_compare_sip_prediction_to_observation` | Misfit: predicted vs fitted τ and m, as residuals in σ |
| Modeling | `modeling_fluid_state_from_conductivity` | Measured conductivity → pore-fluid σ and ionic strength |
| Modeling | `modeling_build_observation_timeline` | Put SIP observations and effluent chemistry on one time axis |
| Modeling | `modeling_fluid_from_bulk_conductivity` | Pore-fluid conductivity from bulk sigma', anchored on a known stage |
| Modeling | `modeling_rank_next_measurements` | Which next measurement most reduces the parameter errors |
| Modeling | `modeling_timeline_sensitivity` | How fluid-versus-surface verdicts depend on the inferred time axis |
| Modeling | `modeling_fit_surface_salinity_exponent` | Fit how surface conductance scales with salinity |
| Modeling | `modeling_fluid_only_chargeability` | Chargeability the pore fluid alone predicts, stage by stage |
| Modeling | `modeling_pool_surface_salinity_exponent` | Pool exponent fits that share a sediment into one b |
| Modeling | `modeling_stage_fluid_robustness` | Do the verdicts survive the stage fluids' error, b and the reference stage |
| Modeling | `modeling_chargeability_error_tolerance` | How much larger the chargeability errors can be before the verdict turns |
| Modeling | `modeling_pore_size_constraint` | Measured pore-size distribution as a fit constraint |
| Modeling | `modeling_column_calibration` | Measured forward-model calibration for a named column |
| Modeling | `modeling_reconcile_time_axis` | Recover pore-volumes-per-day by matching two decay curves |
| Modeling | `modeling_confounder_budget` | Split a chargeability change into pore fluid and surface |
| Modeling | `modeling_fit_forward_to_stages` | Build the timeline and fit the forward model in one call |
| Modeling | `modeling_estimate_forward_parameters` | Fit forward-model parameters to a timeline; report what is identifiable |
| Modeling | `modeling_couple_phreeqc_to_sip` | Forward model: precipitation amount (mol/L) → predicted SIP τ and m shift |
| Literature | `search_keyword` |  |
| Literature | `search_neural` |  |
| Literature | `search_hybrid` |  |
