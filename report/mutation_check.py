#!/usr/bin/env python3
"""Reintroduce each P2 defect and confirm the new tests catch it.

A test that passes against both the fix and the bug proves nothing. For each
fix: patch the source back to its defective form, run the test file that is
supposed to notice, require a failure, then restore the file and verify the
restoration byte-for-byte.

Run with any python3; it shells out to each suite's own venv.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LD = "/share/apps/python/3.11.13/lib"

# (label, source file, test file, [(find, replace), ...])
MUTATIONS = [
    (
        "volume fraction: restore the silent 0.99 clamp",
        "Modeling-tool/tools/sip_mechanistic.py",
        "Modeling-tool",
        "tests/test_volume_fraction_cap.py",
        [(
            """    if volume_fraction_uncapped > 1.0:
        raise ValueError(""",
            """    if False:
        raise ValueError(""",
        )],
    ),
    (
        "volume fraction: stop reporting that the cap applied",
        "Modeling-tool/tools/sip_mechanistic.py",
        "Modeling-tool",
        "tests/test_volume_fraction_cap.py",
        [("    volume_fraction_capped = volume_fraction < volume_fraction_uncapped",
          "    volume_fraction_capped = False")],
    ),
    (
        "phreeqc timeout: remove the per-mineral deadline check",
        "Modeling-tool/tools/phreeqc_tools.py",
        "Modeling-tool",
        "tests/test_phreeqc_timeout.py",
        [('        deadline.check(f"equilibration with {mineral}")\n', "")],
    ),
    (
        "phreeqc timeout: fall back silently on a bad env value",
        "Modeling-tool/tools/phreeqc_tools.py",
        "Modeling-tool",
        "tests/test_phreeqc_timeout.py",
        [("""    except ValueError as exc:
        raise RuntimeError(""",
          """    except ValueError as exc:
        return _DEFAULT_TIMEOUT_S
        raise RuntimeError(""")],
    ),
    (
        "sanitize: substitute empty content for empty content again",
        "Agentic-systems/agents/geophysics_agent.py",
        "Agentic-systems",
        "tests/test_sanitize_and_tracing.py",
        [("                    content=_EMPTY_TOOL_RESULT_TEXT,",
          '                    content="",')],
    ),
    (
        "sanitize: stop logging the substitution",
        "Agentic-systems/agents/geophysics_agent.py",
        "Agentic-systems",
        "tests/test_sanitize_and_tracing.py",
        [("""                logger.warning(
                    "Empty content from tool %s (tool_call_id=%s); substituting a placeholder.",""",
          """                logger.debug(
                    "Empty content from tool %s (tool_call_id=%s); substituting a placeholder.",""")],
    ),
    (
        "fluid chemistry: restore the silent 0.1 S/m default",
        "Modeling-tool/tools/sip_mechanistic.py",
        "Modeling-tool",
        "tests/test_fluid_chemistry_provenance.py",
        [("    fluid_conductivity_sm: Optional[float] = None,\n    ionic_strength_mol_l: Optional[float] = None,",
          "    fluid_conductivity_sm: float = 0.1,\n    ionic_strength_mol_l: float = 0.01,")],
    ),
    (
        "fluid chemistry: claim every value was measured",
        "Modeling-tool/tools/sip_mechanistic.py",
        "Modeling-tool",
        "tests/test_fluid_chemistry_provenance.py",
        [("        fluid_chemistry_source=source,", '        fluid_chemistry_source="measured",')],
    ),
    (
        "fluid chemistry: restore the default in the pore-network tools",
        "Modeling-tool/tools/openpnm_tools.py",
        "Modeling-tool",
        "tests/test_fluid_chemistry_provenance.py",
        [("    fluid_conductivity_sm: Optional[float] = None,\n    ionic_strength_mol_l: Optional[float] = None,\n    surface_conductance_s: Optional[float] = None,",
          "    fluid_conductivity_sm: float = 0.1,\n    ionic_strength_mol_l: float = 0.01,\n    surface_conductance_s: Optional[float] = None,")],
    ),
    (
        "specific conductance: stop reporting it",
        "Modeling-tool/tools/phreeqc_tools.py",
        "Modeling-tool",
        "tests/test_fluid_chemistry_provenance.py",
        [('    raw = getattr(sol, "sc", None)', "    raw = None")],
    ),
    (
        "specific conductance: invert the uS/cm to S/m conversion",
        "Modeling-tool/tools/phreeqc_tools.py",
        "Modeling-tool",
        "tests/test_fluid_chemistry_provenance.py",
        [("sc_uS_cm * 1e-4", "sc_uS_cm * 1e4")],
    ),
    (
        "model order: fit every order the caller asked for",
        "Characterization-tool/tools/sip_fitting.py",
        "Characterization-tool",
        "tests/test_model_order_guard.py",
        [("    max_elements_considered = min(max_elements, len(freq) // 4)",
          "    max_elements_considered = max_elements")],
    ),
    (
        "model order: drop the reduction warning",
        "Characterization-tool/tools/sip_fitting.py",
        "Characterization-tool",
        "tests/test_model_order_guard.py",
        [("""        logger.warning(
            "%s run %s: %d usable points support at most %d Cole-Cole element(s); \"""",
          """        logger.info(
            "%s run %s: %d usable points allow %d Cole-Cole element(s); \"""")],
    ),
    # ---- the three changes that close the forward/observation loop ----
    (
        "database: point the default back at vitens, which has no phosphorus",
        "Modeling-tool/tools/phreeqc_tools.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [('_DATABASE: str = os.environ.get("PHREEQC_DATABASE") or _DEFAULT_DATABASE',
          '_DATABASE: str = os.environ.get("PHREEQC_DATABASE") or "vitens.dat"')],
    ),
    (
        "database: swallow the load failure again instead of raising",
        "Modeling-tool/tools/phreeqc_tools.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [("    error_count = getattr(engine.ip, \"phc_database_error_count\", 0) or 0",
          "    error_count = 0")],
    ),
    (
        "mass balance: go back to total(), which misses complexed species",
        "Modeling-tool/tools/phreeqc_tools.py",
        "Modeling-tool",
        "tests/test_precipitation_amounts.py",
        # Four separate anchors, because each occurrence must be mutated: the
        # amounts are a before/after difference, so flipping only one side of
        # the pair partly cancels and the defect hides.
        [('fe_before = float(sol_initial.total_element("Fe"))',
          'fe_before = float(sol_initial.total("Fe"))'),
         ('fe_after = float(sol_initial.total_element("Fe"))',
          'fe_after = float(sol_initial.total("Fe"))'),
         ('s_before = float(sol_initial.total_element("S"))',
          's_before = float(sol_initial.total("S"))'),
         ('s_after = float(sol_initial.total_element("S"))',
          's_after = float(sol_initial.total("S"))')],
    ),
    (
        "calibration: weld D_eff shut again by ignoring the argument",
        "Modeling-tool/tools/openpnm_tools.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [("    tau_arr = pore_radii**2 / (2.0 * surface_diffusivity_m2_s)",
          "    tau_arr = pore_radii**2 / (2.0 * _D_EFF_M2_S)")],
    ),
    (
        "calibration: stop reporting which D_eff produced the tau",
        "Modeling-tool/tools/openpnm_tools.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [("        surface_diffusivity_m2_s_used=surface_diffusivity_m2_s,",
          "        surface_diffusivity_m2_s_used=_D_EFF_M2_S,")],
    ),
    (
        "calibration: accept a zero diffusivity",
        "Modeling-tool/tools/openpnm_tools.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [("        if value <= 0:\n            raise ValueError(f\"{name} must be positive, got {value!r}.\")\n\n\n# Empirical",
          "        if False:\n            raise ValueError(f\"{name} must be positive, got {value!r}.\")\n\n\n# Empirical")],
    ),
    (
        "misfit: treat a missing sigma as agreement instead of undetermined",
        "Modeling-tool/tools/sip_misfit.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [('    if not with_sigma:\n        verdict = "undetermined"',
          '    if not with_sigma:\n        verdict = "consistent"')],
    ),
    (
        "misfit: divide by sigma only when convenient, letting zero through",
        "Modeling-tool/tools/sip_misfit.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [("        if not math.isfinite(value) or value <= 0:",
          "        if False:")],
    ),
    (
        "misfit: compare tau only, dropping chargeability again",
        "Modeling-tool/tools/sip_misfit.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [('        ("chargeability", predicted_chargeability, observed_chargeability,\n         observed_chargeability_std, observed_chargeability_reproducibility),\n',
          "")],
    ),
    (
        "tolerance: restore the factor-of-10 window the schema never documented",
        "Modeling-tool/tools/sip_mechanistic.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [("_TAU_AGREEMENT_DECADES = float(np.log10(3.0))",
          "_TAU_AGREEMENT_DECADES = 1.0")],
    ),
    # ---- the inverse loop: evolving state, and parameter estimation ----
    (
        "forward model: round chargeability to 4dp again, flattening the Jacobian",
        "Modeling-tool/tools/openpnm_tools.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("        chargeability_mean=_significant(m_mean),",
          "        chargeability_mean=round(m_mean, 4),")],
    ),
    (
        "spectrum fit: claim tau whenever the fit returned one",
        "Characterization-tool/src/drt/sigma_imag.py",
        "Characterization-tool",
        "tests/test_sigma_imag_fitting.py",
        [("        return self.peak_in_band and rel is not None and rel <= _MAX_RELATIVE_TAU_ERROR",
          "        return True")],
    ),
    (
        "spectrum fit: ignore whether the peak is inside the measured band",
        "Characterization-tool/src/drt/sigma_imag.py",
        "Characterization-tool",
        "tests/test_sigma_imag_fitting.py",
        [("    peak_in_band = bool(f_lo * margin <= peak_hz <= f_hi / margin)",
          "    peak_in_band = True")],
    ),
    (
        "spectrum fit: treat a broad relaxation as disqualifying again",
        "Characterization-tool/src/drt/sigma_imag.py",
        "Characterization-tool",
        "tests/test_sigma_imag_fitting.py",
        [("        return self.peak_in_band and rel is not None and rel <= _MAX_RELATIVE_TAU_ERROR",
          "        return self.peak_in_band and rel is not None and rel <= _MAX_RELATIVE_TAU_ERROR and self.c >= 0.3")],
    ),
    (
        "timeline: invent a pore-volume mapping when none was supplied",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    elif pore_volumes_per_day is None:",
          "    elif False:")],
    ),
    (
        "timeline: extrapolate fluid chemistry past the end of the effluent record",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("            if pv < record_lo or pv > record_hi:",
          "            if False:")],
    ),
    (
        "estimation: claim every parameter however wide its interval",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("""        recovered = (
            determined[i]
            and relative is not None
            and relative <= _MAX_RELATIVE_PARAMETER_ERROR
        )""",
          "        recovered = True")],
    ),
    (
        "estimation: drop the physical bounds on the optimiser",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    result = least_squares(all_rows, x0=x0, bounds=(lower, upper), max_nfev=2000,",
          "    result = least_squares(all_rows, x0=x0, max_nfev=2000,")],
    ),
    (
        "estimation: fit happily with no fluid chemistry anywhere",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("""    if not usable:
        # Say what arrived.""",
          """    if False:
        # Say what arrived.""")],
    ),
    # ---- closing the upload-to-agent path ----
    (
        "ingest: let a digitized CSV fall through to the monitoring parser again",
        "ETL-tool/etl/parsers/registry.py",
        "ETL-tool",
        "tests/test_digitized_ingest.py",
        [("    if lowered.endswith(\".csv\"):\n        from etl.parsers import digitized",
          "    if False:\n        from etl.parsers import digitized")],
    ),
    (
        "ingest: drop the sigma' level, leaving chargeability uncomputable",
        "ETL-tool/etl/parsers/digitized.py",
        "ETL-tool",
        "tests/test_digitized_ingest.py",
        [('_SIGMA_REAL_KEYS = ("sigmarealleveluscm", "sigmareallevelsm", "sigmareallevel",',
          '_SIGMA_REAL_KEYS = ("sigmareallevelsuscm", "sigmareallevelsm", "sigmareallevel",')],
    ),
    (
        "ingest: assume every digitized point was cleanly read",
        "ETL-tool/etl/parsers/digitized.py",
        "ETL-tool",
        "tests/test_digitized_ingest.py",
        [('        df[method_col].astype(str) if method_col else "unspecified"',
          '        "color_centroid"')],
    ),
    (
        "reconcile: single starting point, whichever local minimum it lands in",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("""    starts = [
        [rate, offset, math.log(f)]
        for rate in (span / max(days.max(), 1.0) * k for k in (0.3, 0.6, 1.0, 1.6))
        for offset in (0.0, float(pv.min()) * 0.5, float(pv.min()), float(pv.min()) * 1.2)
        for f in (3.0, 9.0, 25.0)
    ]""",
          "    starts = [[0.08, float(pv.min()), math.log(9.0)]]")],
    ),
    (
        "reconcile: present the inferred mapping as a measurement",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("        is_a_measurement=False,", "        is_a_measurement=True,")],
    ),
    (
        "confounder: call every change a fluid effect",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    explained = s_fold <= max(1.5, m_fold / 2.0)", "    explained = True")],
    ),
    (
        'pool: shrink nothing when the fits disagree',
        'Modeling-tool/tools/fluid_correction.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('        std *= math.sqrt(chi2 / dof)', '        pass')],
    ),
    (
        'pool: keep fits too uncertain to pool',
        'Modeling-tool/tools/fluid_correction.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('s <= 0 or s > max_exponent_std:', 's <= 0 or s > 1e9:')],
    ),
    (
        "robustness: ignore the stage fluids' own error",
        'Modeling-tool/tools/verdict_robustness.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('    shifts = [-1.0, 0.0, 1.0]', '    shifts = [0.0, 0.0, 0.0]')],
    ),
    (
        'robustness: pass the unshifted fluid error with a shifted fluid',
        'Modeling-tool/tools/verdict_robustness.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('fluid_conductivity_std_sm=[e * 1e-4 for e in fluid_std])',
          'fluid_conductivity_std_sm=[e * 1e-4 for e in fluid_conductivity_std_us_cm])')],
    ),
    (
        'robustness: call a split verdict robust',
        'Modeling-tool/tools/verdict_robustness.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('_ROBUST_FRACTION = 0.9', '_ROBUST_FRACTION = 0.5')],
    ),
    (
        "tolerance: leave the reference stage's error unscaled",
        'Modeling-tool/tools/verdict_robustness.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('observed_chargeability_std=[s[i] * k for i in order]', 'observed_chargeability_std=[s[i] * (k if i != ref else 1.0) for i in order]')],
    ),
    (
        'tolerance: report the first stage to fall back, not the last',
        'Modeling-tool/tools/verdict_robustness.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('        last = max(outside, key=lambda st: st.flip_factor)', '        last = min(outside, key=lambda st: st.flip_factor)')],
    ),
    (
        'tolerance: let near-repeats shrink the errors',
        'Modeling-tool/tools/verdict_robustness.py',
        "Modeling-tool",
        'tests/test_verdict_robustness.py',
        [('        emp = round(max(1.0, math.sqrt(sum(z2) / len(z2))), 3)', '        emp = round(math.sqrt(sum(z2) / len(z2)), 3)')],
    ),
    (
        'fluid-only: drop the fluid errors from the fitted prediction',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_verdict_robustness.py',
        [('            spread_f = math.hypot(spread_f, fluid_spread(i, "f"))', '            spread_f = spread_f')],
    ),
    (
        "fluid-only: ignore the reference stage's fluid error",
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_verdict_robustness.py',
        [('    if fstd[k]:\n        for sgn in (-1.0, 1.0):', '    if False:\n        for sgn in (-1.0, 1.0):')],
    ),
    (
        "robustness: stop carrying each stage's own fluid error",
        'Modeling-tool/tools/verdict_robustness.py',
        'Modeling-tool',
        'tests/test_verdict_robustness.py',
        [('                    fluid_conductivity_std_sm=[e * 1e-4 for e in fluid_std])', '                    fluid_conductivity_std_sm=None)')],
    ),
    (
        'exponent: call every b plausible',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_verdict_robustness.py',
        [('    plausible = at_bound is False and (b_std is None or (b + 2 * b_std >= lo_b and b - 2 * b_std <= hi_b))', '    plausible = True')],
    ),
    (
        "sigma'' fit: never keep a second term",
        'Characterization-tool/src/drt/sigma_imag.py',
        'Characterization-tool',
        'tests/test_sigma_imag_two_terms.py',
        [('    use_two = (delta_bic is not None and delta_bic > _DELTA_BIC_TWO_TERMS', '    use_two = (False and delta_bic > _DELTA_BIC_TWO_TERMS')],
    ),
    (
        "sigma'' fit: take the smaller in-band term as the main one",
        'Characterization-tool/src/drt/sigma_imag.py',
        'Characterization-tool',
        'tests/test_sigma_imag_two_terms.py',
        [('    return int(np.argmax(area)), False', '    return int(np.argmin(area)), False')],
    ),
    (
        "sigma'' fit: keep a second term on any BIC gain",
        'Characterization-tool/src/drt/sigma_imag.py',
        'Characterization-tool',
        'tests/test_sigma_imag_two_terms.py',
        [('_DELTA_BIC_TWO_TERMS = 10.0', '_DELTA_BIC_TWO_TERMS = -1e9')],
    ),
    (
        "agent: send earlier turns' thinking blocks again (every follow-up question fails)",
        "Agentic-systems/agents/geophysics_agent.py",
        "Agentic-systems",
        "tests/test_prior_reasoning.py",
        [("    messages = _drop_prior_reasoning(messages)\n", "")],
    ),
    (
        "agent: number each search's citations on its own (References shows [2]..[6] twice)",
        "Agentic-systems/utilities/tools_result_parsing.py",
        "Agentic-systems",
        "tests/test_reply_citations.py",
        [('out.append(c.model_copy(update={"tag_number": len(out) + 1}))', "out.append(c)")],
    ),
    (
        "sigma'' series: drop the fitted curve from each stage (no points-with-fit plot)",
        "Characterization-tool/tools/sigma_imag_fitting.py",
        "Characterization-tool",
        "tests/test_sigma_imag_series_curves.py",
        [("curve_sigma_imag=_sig(fit.curve(grid)),", "curve_sigma_imag=[],")],
    ),
    (
        "sigma'' fit: treat resampled points as independent readings (errors 1.8x small)",
        "Characterization-tool/src/drt/sigma_imag.py",
        "Characterization-tool",
        "tests/test_sigma_imag_independent_points.py",
        [("(v * error_scale for v in stds)", "(v for v in stds)")],
    ),
    (
        "sigma'' series: stop passing the independent-point count to the fit",
        "Characterization-tool/tools/sigma_imag_fitting.py",
        "Characterization-tool",
        "tests/test_sigma_imag_independent_points.py",
        [("            n_independent=n_independent,\n", "            n_independent=None,\n")],
    ),
    (
        "prompt: let derived pore water explain the sigma' change",
        "Agentic-systems/agents/geophysics_agent.py",
        "Agentic-systems",
        "tests/test_prompt_digitized_reasoning.py",
        [("that the fluid explains the σ′ or chargeability changes: that is circular.",
          "that the fluid explains the σ′ or chargeability changes.")],
    ),
    (
        "sigma'' fit: allow a flat c = 0.05 background term (SMI day 55 unusable)",
        "Characterization-tool/src/drt/sigma_imag.py",
        "Characterization-tool",
        "tests/test_sigma_imag_main_term.py",
        [("_MIN_C = 0.10\n", "_MIN_C = 0.05\n")],
    ),
    (
        "sigma'' fit: pick the main term by in-band area when both peak in band",
        "Characterization-tool/src/drt/sigma_imag.py",
        "Characterization-tool",
        "tests/test_sigma_imag_main_term.py",
        [("        return int(np.argmin(peaks)), True\n",
          "        area = [float(np.sum(cole_cole_sigma_imag(f, d, 10.0 ** lt, c))) for d, lt, c in terms]\n"
          "        return int(np.argmax(area)), True\n")],
    ),
    (
        "sigma'' fit: count a zero-amplitude term as a second relaxation",
        "Characterization-tool/src/drt/sigma_imag.py",
        "Characterization-tool",
        "tests/test_sigma_imag_main_term.py",
        [("               and _both_terms_contribute(f, s, two.x))", "               and True)")],
    ),
    (
        "ingest: look for repeated bytes only in this upload's date partition",
        "ETL-tool/etl/pipeline.py",
        "ETL-tool",
        "tests/test_pipeline.py",
        [('for key in processed.list_keys(f"{RUNS_PREFIX}/"):',
          'for key in processed.list_keys(f"{RUNS_PREFIX}/dt=__never__/"):')],
    ),
    (
        "upload: queue a file without asking whether it is already ingested",
        "frontend/components/upload_panel.py",
        "frontend",
        "tests/test_known_upload.py",
        [("        run = _already_ingested(digest)\n", "        run = None\n")],
    ),
    (
        "upload: accept a run whose key shares only the short hash",
        "frontend/services/s3_uploader.py",
        "frontend",
        "tests/test_known_upload.py",
        [('if not row.empty and row.iloc[0].get("sha256") == sha256:', "if not row.empty:")],
    ),
    (
        "model: keep using connections that sat idle for minutes",
        "Agentic-systems/utilities/models.py",
        "Agentic-systems",
        "tests/test_idle_model_client.py",
        [("        if idle is None or idle <= MODEL_CLIENT_IDLE_REFRESH_S:\n", "        if True:\n")],
    ),
    (
        "sandbox: keep using connections that sat idle for minutes",
        "Agentic-systems/utilities/sandbox_tools.py",
        "Agentic-systems",
        "tests/test_visualization_capture.py",
        [("        if idle is not None and idle > CLIENT_IDLE_REFRESH_S:\n", "        if False:\n")],
    ),
    (
        "sandbox: let parallel calls into one sandbox run at once",
        "Agentic-systems/utilities/sandbox_tools.py",
        "Agentic-systems",
        "tests/test_visualization_capture.py",
        [("    with _call_lock(thread_id, sandbox):\n        _client_ready_for_call()",
          "    if True:\n        _client_ready_for_call()")],
    ),
    (
        "sandbox: do not retry a new session that hung on its first call",
        "Agentic-systems/utilities/sandbox_tools.py",
        "Agentic-systems",
        "tests/test_visualization_capture.py",
        [("        if session_id not in _answered_sessions:\n", "        if False:\n")],
    ),
    (
        "prompt: let a different follow-up skip its figure as a repeat",
        "Agentic-systems/agents/geophysics_agent.py",
        "Agentic-systems",
        "tests/test_prompt_digitized_reasoning.py",
        [("A follow-up\n  that asks a DIFFERENT question gets the figure", "A follow-up\n  may reuse the figure")],
    ),
    (
        "prompt: let the ranking tool run on default parameters",
        "Agentic-systems/agents/geophysics_agent.py",
        "Agentic-systems",
        "tests/test_prompt_digitized_reasoning.py",
        [("With generic defaults its ranking means nothing: do not call", "With generic defaults it still runs, so call")],
    ),
    (
        "prompt: allow a trend to start at an excluded stage",
        "Agentic-systems/agents/geophysics_agent.py",
        "Agentic-systems",
        "tests/test_prompt_digitized_reasoning.py",
        [("- Quote a change, trend or fold factor only between usable stages.",
          "- Quote changes between stages.")],
    ),
    (
        "upload: style the already-ingested card with the sidebar classes",
        "frontend/components/upload_panel.py",
        "frontend",
        "tests/test_known_upload.py",
        [("        \"<div class='up-known'><div class='up-known-head'>\"\n",
          "        \"<div class='ev-card'><div class='up-known-head'>\"\n")],
    ),
    (
        "sandbox: let botocore retry a hung session (5 min per call)",
        "Agentic-systems/utilities/sandbox_tools.py",
        "Agentic-systems",
        "tests/test_visualization_capture.py",
        [('retries={"mode": "standard", "total_max_attempts": 1}', 'retries={"mode": "legacy", "max_attempts": 4}')],
    ),
    (
        "plot: stop capturing figures left open (plots silently lost)",
        "Agentic-systems/utilities/sandbox_tools.py",
        "Agentic-systems",
        "tests/test_visualization_capture.py",
        [("'code': plotting_code + _AUTO_FIGURE_EPILOGUE,", "'code': plotting_code,")],
    ),
    (
        "plot: report success when no figure was produced",
        "Agentic-systems/utilities/sandbox_tools.py",
        "Agentic-systems",
        "tests/test_visualization_capture.py",
        [('        errors.append("no_figure_produced")\n', "")],
    ),
    (
        "agent: leave literature searches out of Tool calls (a failed search is invisible)",
        "Agentic-systems/main.py",
        "Agentic-systems",
        "tests/test_reply_citations.py",
        [("                output = rag_call_output(msg, found)\n", "                output = None\n")],
    ),
    (
        "confounder: let an m indistinguishable from zero set the fold-change",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    return std is None or m >= M_DETECTION_SIGMA * float(std)", "    return True")],
    ),
    (
        "confounder: judge a missing error as undetermined",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    return std is None or m >= M_DETECTION_SIGMA * float(std)",
          "    return std is not None and m >= M_DETECTION_SIGMA * float(std)")],
    ),
    (
        "confounder: divide instead of multiply, inverting the correction",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    surface = m * sigma_w", "    surface = m / sigma_w")],
    ),
    (
        "estimation: stay quiet when there are fewer residuals than parameters",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_next_steps.py",
        [("    if n_res < n_free:\n        misfit_note = (",
          "    if False:\n        misfit_note = (")],
    ),
    (
        "series fit: hide which stages fail the identifiability test",
        "Characterization-tool/tools/sigma_imag_fitting.py",
        "Characterization-tool",
        "tests/test_sigma_imag_fitting.py",
        [("            tau_is_identifiable=fit.tau_is_identifiable,",
          "            tau_is_identifiable=True,")],
    ),
    # ---- the uncertainty the misfit divides by ----
    (
        "misfit: go back to the within-fit error even when scatter was supplied",
        "Modeling-tool/tools/sip_misfit.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [('    for candidate, label in ((reproducibility, "between_run"), (observed_std, "within_fit")):',
          '    for candidate, label in ((observed_std, "within_fit"), (reproducibility, "between_run")):')],
    ),
    (
        "misfit: stop flagging the within-fit fallback",
        "Modeling-tool/tools/sip_misfit.py",
        "Modeling-tool",
        "tests/test_sip_misfit_and_calibration.py",
        [("    if within_only:\n        limitations.append(", "    if False:\n        limitations.append(")],
    ),
    (
        "reproducibility: report the within-fit error as the scatter",
        "Characterization-tool/tools/series_reproducibility.py",
        "Characterization-tool",
        "tests/test_series_reproducibility.py",
        [("        between = statistics.stdev(values)        # sample sd: n-1, not population",
          "        between = statistics.median(stds) if stds else 0.0")],
    ),
    (
        "reproducibility: keep unconverged fits in the average",
        "Characterization-tool/tools/series_reproducibility.py",
        "Characterization-tool",
        "tests/test_series_reproducibility.py",
        [("        if tau_std / tau > _MAX_RELATIVE_TAU_ERROR:", "        if False:")],
    ),
    (
        "reproducibility: report a single run as perfectly reproducible",
        "Characterization-tool/tools/series_reproducibility.py",
        "Characterization-tool",
        "tests/test_series_reproducibility.py",
        [("    if len(kept) < 2:", "    if False:")],
    ),
    # ---- holding a parameter to break the degeneracy ----
    (
        "estimation: ignore the hold flags and fit everything anyway",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    free_index = [i for i, n in enumerate(names_in_order) if not held[n]]",
          "    free_index = [i for i, n in enumerate(names_in_order)]")],
    ),
    # "present a held parameter as recovered" is deliberately absent. A held
    # parameter is not in free_index, so it never receives a standard error, so
    # `recovered` is already False before the explicit `not held[...]` is
    # reached -- removing that check changes no behaviour. The check stays as
    # redundant defence, but a mutation that cannot alter the output certifies
    # nothing and would sit here reading as an uncaught defect forever.
    (
        "estimation: stop saying which parameter was held",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("    for name, is_held in held.items():\n        if is_held and name != \"pore_radius_std_fraction\":",
          "    for name, is_held in held.items():\n        if False:")],
    ),
    (
        "calibration: drop the distribution width from the forward arguments",
        "Modeling-tool/tools/calibration.py",
        "Modeling-tool",
        "tests/test_column_calibration.py",
        [('        "std_pore_radius_m": spread_m,\n', "")],
    ),
    (
        "calibration: offer the fit uncertainty as the distribution width",
        "Modeling-tool/tools/calibration.py",
        "Modeling-tool",
        "tests/test_column_calibration.py",
        [("    spread_m = cal.pore_radius_m * cal.pore_radius_spread_fraction",
          "    spread_m = cal.pore_radius_std_m")],
    ),
    (
        "calibration: drop the surface conductance from the forward arguments",
        "Modeling-tool/tools/calibration.py",
        "Modeling-tool",
        "tests/test_column_calibration.py",
        [('        "surface_conductance_s": cal.surface_conductance_s,\n', "")],
    ),
    (
        "calibration: anchor the coupling reference at the default ionic strength",
        "Modeling-tool/tools/calibration.py",
        "Modeling-tool",
        "tests/test_column_calibration.py",
        [('        "surface_conductance_ref_ionic_strength_mol_l": cal.ionic_strength_mol_l,\n', "")],
    ),
    (
        "calibration: fall back to the first calibration for an unknown column",
        "Modeling-tool/tools/calibration.py",
        "Modeling-tool",
        "tests/test_column_calibration.py",
        [("    found = _CALIBRATIONS.get(column)",
          "    found = _CALIBRATIONS.get(column) or next(iter(_CALIBRATIONS.values()))")],
    ),    (
        "digitized series: return the curve unsorted",
        "Characterization-tool/tools/sip_loader.py",
        "Characterization-tool",
        "tests/test_digitized_series_tool.py",
        [('        ordered = group.sort_values("x_value")\n', '        ordered = group\n')],
    ),
    (
        "digitized series: ignore an unknown curve name",
        "Characterization-tool/tools/sip_loader.py",
        "Characterization-tool",
        "tests/test_digitized_series_tool.py",
        [("        if unknown:\n            raise ValueError(\n                f\"Series {series!r} has no curve(s)",
          "        if False:\n            raise ValueError(\n                f\"Series {series!r} has no curve(s)")],
    ),
    (
        "digitized series: stop counting hand-read points",
        "Characterization-tool/tools/sip_loader.py",
        "Characterization-tool",
        "tests/test_digitized_series_tool.py",
        [('            "n_manual": sum(m.startswith("manual") for m in methods),',
          '            "n_manual": 0,')],
    ),
    (
        "monitoring reader: drop the redirect to the digitized reader",
        "Characterization-tool/tools/dataset_registry.py",
        "Characterization-tool",
        "tests/test_digitized_series_tool.py",
        [('            + _READER_HINT.get(run["kind"], "")\n', "")],
    ),    (
        "combined fit: drop the hold flag on the way to the estimator",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("        hold_surface_diffusivity=hold_surface_diffusivity,\n        hold_surface_conductance=hold_surface_conductance,\n        fit_distribution_width=",
          "        hold_surface_conductance=hold_surface_conductance,\n        fit_distribution_width=")],
    ),
    (
        "combined fit: drop the effluent record when building",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [("        effluent_conductivity_us_cm=effluent_conductivity_us_cm,\n        pore_volumes_per_day=pore_volumes_per_day,\n        pore_volumes_at_day_zero=pore_volumes_at_day_zero,\n        temperature_c=temperature_c,\n        observed_c=observed_c,",
          "        pore_volumes_per_day=pore_volumes_per_day,\n        pore_volumes_at_day_zero=pore_volumes_at_day_zero,\n        temperature_c=temperature_c,\n        observed_c=observed_c,")],
    ),
    (
        "empty-fluid error: go back to blaming the flow rate",
        "Modeling-tool/tools/inverse.py",
        "Modeling-tool",
        "tests/test_inverse_loop.py",
        [('            f"No timepoint carries fluid chemistry: received {len(timeline.points)} "\n            f"point(s), ',
          '            f"No timepoint carries fluid chemistry. Supply pore_volumes_per_day. "\n            f"')],
    ),    (
        "chargeability: go back to sigma''_peak / sigma'",
        'Characterization-tool/tools/sigma_imag_fitting.py',
        'Characterization-tool',
        'tests/test_sigma_imag_fitting.py',
        [('            chargeability, chargeability_std = seigel_chargeability(\n                fit.d_sigma, fit.d_sigma_std, sigma_real)',
          '            chargeability, chargeability_std = seigel_chargeability(\n                fit.d_sigma, fit.d_sigma_std, sigma_real)\n            chargeability = float(cole_cole_sigma_imag(np.array([fit.peak_frequency_hz]), fit.d_sigma, fit.tau_s, fit.c)[0]) / sigma_real')],
    ),
    (
        'reproducibility: stop reporting c',
        'Characterization-tool/tools/series_reproducibility.py',
        'Characterization-tool',
        'tests/test_series_reproducibility.py',
        [('        ("c", "c", "c_std"),\n',
          '')],
    ),
    (
        'forward model: report the population-mean tau as the spectrum tau',
        'Modeling-tool/tools/openpnm_tools.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('        tau_peak_s=_significant(tau_peak),',
          '        tau_peak_s=_significant(tau_mean),')],
    ),
    (
        'forward model: round the predicted width again',
        'Modeling-tool/tools/openpnm_tools.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('    return float(10.0 ** fit.x[1]), float(fit.x[2])',
          '    return float(10.0 ** fit.x[1]), float(round(fit.x[2], 3))')],
    ),
    (
        'fit: compare the population-mean tau with measured tau',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('(math.log10(est.tau_peak_s) - math.log10(p.observed_tau_s)) / sigma_log',
          '(math.log10(est.tau_mean_s) - math.log10(p.observed_tau_s)) / sigma_log')],
    ),
    (
        'fit: drop the constraint rows',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('        return np.concatenate([residuals(free_log), constraint_rows(free_log)])',
          '        return np.concatenate([residuals(free_log), constraint_rows(free_log)[:0]])')],
    ),
    (
        'fit: shrink the covariance on a good fit again',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('variance = np.diag(covariance) * max(1.0, chi_square / dof)',
          'variance = np.diag(covariance) * (chi_square / dof)')],
    ),
    (
        'fit: default finite-difference step again',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('                           diff_step=1e-5)',
          '                           diff_step=None)')],
    ),
    (
        'fit: test degeneracy on the full Jacobian again',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('    jac_data, jac_con = jac[:n_data], jac[n_data:]',
          '    jac_data, jac_con = jac, jac[n_data:]')],
    ),
    (
        'fit: let an inert parameter drift',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_inverse_loop.py',
        [('        if np.array_equal(all_rows(bumped), base_rows):',
          '        if False:')],
    ),
    (
        'fit: ignore the measured width',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('            if fit_distribution_width and p.observed_c is not None and p.observed_c_std:',
          '            if False and p.observed_c is not None and p.observed_c_std:')],
    ),
    (
        'timeline: ignore the interpolation rule',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('                if effluent_matching == "interpolate":',
          '                if False:')],
    ),
    (
        'fluid-only: drop the salinity scaling',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('        scale = math.sqrt(ionic / ionic_strength_mol_l[k])',
          '        scale = 1.0')],
    ),
    (
        "fluid-only: ignore the reference stage's uncertainty",
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('    if m_ref_std:\n',
          '    if False:\n')],
    ),
    (
        'XCT: treat a volume distribution as a count',
        'Modeling-tool/tools/constraints.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('            w = w / r ** 3',
          '            w = w')],
    ),
    (
        'XCT: keep unresolved pores',
        'Modeling-tool/tools/constraints.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('    resolved = r >= limit if limit else np.ones_like(r, dtype=bool)',
          '    resolved = np.ones_like(r, dtype=bool)')],
    ),
    (
        'XCT: drop the representativeness error',
        'Modeling-tool/tools/constraints.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('    rep = representativeness_relative_error * mean',
          '    rep = 0.0')],
    ),
    (
        'sensitivity: ignore the seed',
        'Modeling-tool/tools/sensitivity.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('    rng = np.random.default_rng(seed)',
          '    rng = np.random.default_rng()')],
    ),
    (
        'design: replicates add no information',
        'Modeling-tool/tools/design.py',
        'Modeling-tool',
        'tests/test_next_steps.py',
        [('              fisher=f0 * (extra_replicates + 1)),',
          '              fisher=f0),')],
    ),    (
        'database build: match reaction text literally again',
        'Modeling-tool/database/build_fixed_database.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('    return (side(left), side(right))',
          '    return (reaction,)')],
    ),
    (
        'bulk fluid: forget the surface term when fixing F',
        'Modeling-tool/tools/bulk_fluid.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('    fluid_part = ref_bulk - surface_conductivity_us_cm',
          '    fluid_part = ref_bulk')],
    ),
    (
        'bulk fluid: pass every independent check',
        'Modeling-tool/tools/bulk_fluid.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('                residual_sigma=round(res, 3), consistent=abs(res) <= _CHECK_LIMIT))',
          '                residual_sigma=round(res, 3), consistent=True))')],
    ),
    (
        'bulk fluid: stop comparing with the lab formation factor',
        'Modeling-tool/tools/bulk_fluid.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('    if lab_formation_factor:\n        comb',
          '    if False:\n        comb')],
    ),
    (
        'timeline: ignore per-stage fluid',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('        if stage_fluid_conductivity_us_cm is not None:\n            # The protocol',
          '        if False:\n            # The protocol')],
    ),
    (
        'timeline: accept a flow mapping and per-stage fluid together',
        'Modeling-tool/tools/inverse.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('        if pore_volumes_per_day is not None:\n            raise ValueError(\n                "Give either',
          '        if False:\n            raise ValueError(\n                "Give either')],
    ),
    (
        'exponent: ignore the fitted b and use sqrt(I)',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('            pred_f = _m(r, spread, sw, ionic, s_ref * ratio ** surface_salinity_exponent, porosity)',
          '            pred_f = _m(r, spread, sw, ionic, s_ref * ratio ** 0.5, porosity)')],
    ),
    (
        'exponent: let calibration stages count as tests',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('            if i != k and obs_std and not calibrating:',
          '            if i != k and obs_std:')],
    ),
    (
        'exponent: drop its uncertainty from the predictions',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('                spread_f = math.hypot(spread_f, abs(e[1] - e[0]) / 2.0)',
          '                spread_f = spread_f')],
    ),
    (
        'exponent: keep the bracketing verdict when b is given',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('        v_f = _verdict([p.residual_sigma_fitted for p in points])\n        verdict = v_f',
          '        v_f = _verdict([p.residual_sigma_fitted for p in points])')],
    ),
    (
        'exponent: accept a calibration with no salinity contrast',
        'Modeling-tool/tools/fluid_correction.py',
        'Modeling-tool',
        'tests/test_protocol_tools.py',
        [('    if max(ionic) / min(ionic) < 2.0:',
          '    if False:')],
    ),
]


def run_tests(suite: str, test_file: str) -> int:
    """pytest's exit code: 0 all passed, 1 tests failed, 2-5 it never ran them.

    The distinction is the whole point. An earlier version of this script
    returned the raw code and treated anything non-zero as "the mutation was
    caught" -- so when test_volume_fraction_cap.py did not exist, pytest exited
    4 (usage error) and two mutations were reported as caught by a test file
    that was not there. A harness that cannot tell "the test failed" from "the
    test did not run" certifies nothing.
    """
    py = ROOT / suite / ".venv" / "bin" / "python"
    proc = subprocess.run(
        [str(py), "-m", "pytest", test_file, "-q", "--no-header", "-x"],
        cwd=ROOT / suite,
        env={"PATH": "/usr/bin:/bin", "LD_LIBRARY_PATH": LD, "HOME": str(Path.home()),
             "TMPDIR": "/scratch/%s/tmp" % Path.home().name},
        capture_output=True,
        text=True,
    )
    if proc.returncode not in (0, 1):
        raise RuntimeError(
            f"pytest could not run {suite}/{test_file} (exit {proc.returncode}):\n"
            + (proc.stdout or proc.stderr)[-800:]
        )
    return proc.returncode


def main() -> int:
    failures = []

    # Control run. Without it, a test file that fails for its own reasons --
    # or is missing -- makes every mutation against it look caught.
    for label, _rel_src, suite, test_file, _patches in MUTATIONS:
        if not (ROOT / suite / test_file).is_file():
            print(f"MISSING  {suite}/{test_file}")
            return 1
    checked = {(suite, test_file) for _l, _s, suite, test_file, _p in MUTATIONS}
    for suite, test_file in sorted(checked):
        if run_tests(suite, test_file) != 0:
            print(f"BASELINE FAILS  {suite}/{test_file} — fix that before mutating")
            return 1
    print(f"baseline: {len(checked)} test file(s) pass unmutated")

    for label, rel_src, suite, test_file, patches in MUTATIONS:
        src = ROOT / rel_src
        original = src.read_text()
        digest = hashlib.md5(original.encode()).hexdigest()

        mutated = original
        for find, replace in patches:
            occurrences = mutated.count(find)
            if occurrences == 0:
                print(f"SKIP  {label}\n      pattern not found in {rel_src}")
                failures.append(label)
                mutated = None
                break
            if occurrences > 1:
                # replace(..., 1) below rewrites only the first hit. A pattern
                # that matches several places therefore applies a *partial*
                # mutation, and a partial mutation can cancel itself out and be
                # reported as caught-by-nothing. Make the caller disambiguate.
                print(f"SKIP  {label}\n      pattern matches {occurrences} places "
                      f"in {rel_src}; give a unique anchor for each one")
                failures.append(label)
                mutated = None
                break
            mutated = mutated.replace(find, replace, 1)
        if mutated is None:
            continue

        src.write_text(mutated)
        try:
            code = run_tests(suite, test_file)
        finally:
            src.write_text(original)
            assert hashlib.md5(src.read_text().encode()).hexdigest() == digest, (
                f"failed to restore {rel_src}"
            )

        if code == 0:
            print(f"NOT CAUGHT  {label}")
            failures.append(label)
        else:
            print(f"caught      {label}")

    print("----")
    if failures:
        print(f"{len(failures)} mutation(s) not caught:")
        for f in failures:
            print(f"  - {f}")
        return 1
    print(f"all {len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    sys.exit(main())
