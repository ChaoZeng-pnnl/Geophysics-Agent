"""SIP Mechanistic Modeling MCP Server.

Provides tools for:
  - PHREEQC geochemical speciation and mineral saturation (via phreeqpython)
  - OpenPNM pore-network geometry and SIP parameter estimation (via openpnm)
  - Mechanistic interpretation coupling pore-network EDL physics with geochemistry

Together these tools explain *why* a measured SIP spectrum looks the way it does:
  - Which minerals are precipitating and what their saturation indices are
  - What pore geometry predicts for Cole-Cole τ and chargeability m
  - Which physical mechanism (EDL surface polarisation, redox mineral IP, fluid
    conductivity shift, or pore-size change) dominates the response

Resources
---------
  modeling://reference          — parameter boundaries, units, PHREEQC keywords
  modeling://reference/minerals — mineral policy, τ ranges, pe stability fields
  modeling://reference/units    — unit conversion table
"""
from pathlib import Path

from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from tools.phreeqc_tools import run_phreeqc_speciation, simulate_equilibrium_precipitation
from tools.openpnm_tools import (
    build_pore_network,
    estimate_sip_parameters,
    simulate_mineral_precipitation_effect,
)
from tools.sip_mechanistic import couple_phreeqc_to_sip, interpret_sip_mechanism
from tools.sip_misfit import compare_sip_prediction_to_observation
from tools.calibration import column_calibration
from tools.constraints import pore_size_constraint
from tools.fluid_correction import (
    fit_surface_salinity_exponent,
    fluid_only_chargeability,
    pool_surface_salinity_exponent,
)
from tools.verdict_robustness import chargeability_error_tolerance, stage_fluid_robustness
from tools.sensitivity import timeline_sensitivity
from tools.design import rank_next_measurements
from tools.bulk_fluid import fluid_from_bulk_conductivity
from tools.cation_exchange_transport import simulate_cation_exchange
from tools.sip_column_coupling import (
    calibrate_sip_reference,
    electrode_segment_positions,
    fit_sorbed_surface_sensitivity,
    fit_tau_salinity_exponent,
    calibrate_sip_reference_spectrum,
    predict_sip_spectrum_from_column_state,
    predict_sip_from_column_state,
    predict_sip_over_electrode_segment,
)
from tools.inverse import (
    build_observation_timeline,
    fit_forward_to_stages,
    confounder_budget,
    reconcile_time_axis,
    estimate_forward_parameters,
    fluid_state_from_conductivity,
)

_REF_PATH = Path(__file__).parent / "src" / "reference.md"


mcp_app = FastMCP("SIP Mechanistic Modeling Tools")


# Health check endpoints
@mcp_app.custom_route("/modeling/health", methods=["GET"])
async def health_modeling(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"}, status_code=200)


@mcp_app.custom_route("/health", methods=["GET"])
async def health_root(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"}, status_code=200)


# PHREEQC tools
mcp_app.tool(
    name="modeling_run_phreeqc_speciation",
    annotations={"title": "Run PHREEQC solution speciation and return saturation indices"},
)(run_phreeqc_speciation)

mcp_app.tool(
    name="modeling_simulate_equilibrium_precipitation",
    annotations={"title": "Equilibrate solution against minerals; report amounts precipitated"},
)(simulate_equilibrium_precipitation)

# OpenPNM pore-network tools
mcp_app.tool(
    name="modeling_build_pore_network",
    annotations={"title": "Build cubic pore network and compute SIP-relevant geometry (OpenPNM)"},
)(build_pore_network)

mcp_app.tool(
    name="modeling_estimate_sip_parameters",
    annotations={"title": "Estimate Cole-Cole τ and chargeability from pore size + EDL physics"},
)(estimate_sip_parameters)

mcp_app.tool(
    name="modeling_simulate_mineral_precipitation_effect",
    annotations={"title": "Estimate how pore-wall coating by a mineral changes SIP response"},
)(simulate_mineral_precipitation_effect)

# Full mechanistic interpretation
mcp_app.tool(
    name="modeling_interpret_sip_mechanism",
    annotations={"title": "Mechanistic attribution: couple pore geometry + PHREEQC to explain SIP"},
)(interpret_sip_mechanism)

# Predicted vs measured, in units of the measurement's own uncertainty
mcp_app.tool(
    name="modeling_compare_sip_prediction_to_observation",
    annotations={"title": "Misfit: predicted vs fitted τ and m, as residuals in σ"},
)(compare_sip_prediction_to_observation)

# Inverse modelling: measured fluid state, a timeline, and parameter estimation
mcp_app.tool(
    name="modeling_fluid_state_from_conductivity",
    annotations={"title": "Measured conductivity → pore-fluid σ and ionic strength"},
)(fluid_state_from_conductivity)

mcp_app.tool(
    name="modeling_build_observation_timeline",
    annotations={"title": "Put SIP observations and effluent chemistry on one time axis"},
)(build_observation_timeline)

mcp_app.tool(
    name="modeling_fluid_from_bulk_conductivity",
    annotations={"title": "Pore-fluid conductivity from bulk sigma', anchored on a known stage"},
)(fluid_from_bulk_conductivity)

mcp_app.tool(
    name="modeling_rank_next_measurements",
    annotations={"title": "Which next measurement most reduces the parameter errors"},
)(rank_next_measurements)

mcp_app.tool(
    name="modeling_timeline_sensitivity",
    annotations={"title": "How fluid-versus-surface verdicts depend on the inferred time axis"},
)(timeline_sensitivity)

mcp_app.tool(
    name="modeling_fit_surface_salinity_exponent",
    annotations={"title": "Fit how surface conductance scales with salinity"},
)(fit_surface_salinity_exponent)

mcp_app.tool(
    name="modeling_fluid_only_chargeability",
    annotations={"title": "Chargeability the pore fluid alone predicts, stage by stage"},
)(fluid_only_chargeability)

mcp_app.tool(
    name="modeling_pool_surface_salinity_exponent",
    annotations={"title": "Pool exponent fits that share a sediment into one b"},
)(pool_surface_salinity_exponent)

mcp_app.tool(
    name="modeling_stage_fluid_robustness",
    annotations={"title": "Do the verdicts survive the stage fluids' error, b and the reference stage"},
)(stage_fluid_robustness)

mcp_app.tool(
    name="modeling_chargeability_error_tolerance",
    annotations={"title": "How much larger the chargeability errors can be before the verdict turns"},
)(chargeability_error_tolerance)

mcp_app.tool(
    name="modeling_pore_size_constraint",
    annotations={"title": "Measured pore-size distribution as a fit constraint"},
)(pore_size_constraint)

mcp_app.tool(
    name="modeling_column_calibration",
    annotations={"title": "Measured forward-model calibration for a named column"},
)(column_calibration)

mcp_app.tool(
    name="modeling_reconcile_time_axis",
    annotations={"title": "Recover pore-volumes-per-day by matching two decay curves"},
)(reconcile_time_axis)

mcp_app.tool(
    name="modeling_confounder_budget",
    annotations={"title": "Split a chargeability change into pore fluid and surface"},
)(confounder_budget)

mcp_app.tool(
    name="modeling_fit_forward_to_stages",
    annotations={"title": "Build the timeline and fit the forward model in one call"},
)(fit_forward_to_stages)

mcp_app.tool(
    name="modeling_estimate_forward_parameters",
    annotations={"title": "Fit forward-model parameters to a timeline; report what is identifiable"},
)(estimate_forward_parameters)

# Quantitative PHREEQC→SIP forward coupling
mcp_app.tool(
    name="modeling_couple_phreeqc_to_sip",
    annotations={"title": "Forward model: precipitation amount (mol/L) → predicted SIP τ and m shift"},
)(couple_phreeqc_to_sip)

# Column transport and its link to SIP
mcp_app.tool(
    name="modeling_simulate_cation_exchange",
    annotations={"title": "1-D column transport with competitive cation exchange; outflow and electrode profiles"},
)(simulate_cation_exchange)

mcp_app.tool(
    name="modeling_calibrate_sip_reference",
    annotations={"title": "Pin the pore-scale SIP model to a measured reference state (tau, m, sigma_0)"},
)(calibrate_sip_reference)

mcp_app.tool(
    name="modeling_predict_sip_from_column_state",
    annotations={"title": "sigma'' over time from pore fluid and exchange-site occupancy at an electrode"},
)(predict_sip_from_column_state)

mcp_app.tool(
    name="modeling_electrode_segment_positions",
    annotations={"title": "Positions over the column segment an electrode pair measures (L = A / k)"},
)(electrode_segment_positions)

mcp_app.tool(
    name="modeling_predict_sip_over_electrode_segment",
    annotations={"title": "sigma'' an electrode pair measures, with the column state varying along its segment"},
)(predict_sip_over_electrode_segment)

mcp_app.tool(
    name="modeling_fit_tau_salinity_exponent",
    annotations={"title": "Fit how the relaxation time tau scales with pore-water conductivity"},
)(fit_tau_salinity_exponent)

mcp_app.tool(
    name="modeling_calibrate_sip_reference_spectrum",
    annotations={"title": "Pin a relaxation-time distribution to a measured reference sigma'' spectrum"},
)(calibrate_sip_reference_spectrum)

mcp_app.tool(
    name="modeling_predict_sip_spectrum_from_column_state",
    annotations={"title": "sigma''(f, t) from pore fluid and exchange sites, with a relaxation-time distribution"},
)(predict_sip_spectrum_from_column_state)

mcp_app.tool(
    name="modeling_fit_sorbed_surface_sensitivity",
    annotations={"title": "Fit how exchange-site occupancy changes surface conductance; fluid-only misfit alongside"},
)(fit_sorbed_surface_sensitivity)


# ---------------------------------------------------------------------------
# Resources — reference sheet slices
# ---------------------------------------------------------------------------

def _parse_section(heading: str) -> str:
    """Return the markdown block starting at `## heading` up to the next `##`."""
    text = _REF_PATH.read_text()
    lines = text.splitlines(keepends=True)
    collecting = False
    buf: list[str] = []
    for line in lines:
        if line.startswith("## ") and heading.lower() in line.lower():
            collecting = True
            buf.append(line)
        elif collecting:
            if line.startswith("## "):
                break
            buf.append(line)
    return "".join(buf).strip() if buf else f"Section '{heading}' not found."


@mcp_app.resource(
    uri="modeling://reference",
    name="modeling_reference",
    title="SIP Modeling Tool — Full Parameter Reference",
    description=(
        "Complete reference sheet: parameter boundaries, valid PHREEQC solution "
        "keywords, unit conversions, mineral policy table, and pe stability fields. "
        "Read this before calling any modeling tool."
    ),
    mime_type="text/markdown",
)
def full_reference() -> str:
    return _REF_PATH.read_text()


@mcp_app.resource(
    uri="modeling://reference/minerals",
    name="modeling_reference_minerals",
    title="SIP Modeling Tool — Mineral Reference",
    description=(
        "Mineral policy (allow_fast_precipitation / allow_equilibrium_check / report_si_only), "
        "IP-activity, Cole-Cole τ ranges, and pe stability fields at pH ≈ 7."
    ),
    mime_type="text/markdown",
)
def mineral_reference() -> str:
    return _parse_section("Mineral Reference")


@mcp_app.resource(
    uri="modeling://reference/units",
    name="modeling_reference_units",
    title="SIP Modeling Tool — Unit Conversion Table",
    description=(
        "Quick unit conversion: mS/cm ↔ S/m, µS/cm ↔ S/m, µm ↔ m, ms ↔ s, "
        "mmol/L ↔ mol/L, and environment variable defaults."
    ),
    mime_type="text/markdown",
)
def unit_reference() -> str:
    units_section = _parse_section("Unit Conversion Quick-Reference")
    env_section = _parse_section("Environment Variables")
    return f"{units_section}\n\n---\n\n{env_section}"


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description="SIP Mechanistic Modeling MCP server")
    parser.add_argument(
        "--transport",
        default=os.getenv("MCP_TRANSPORT", "streamable-http"),
        choices=["stdio", "http", "sse", "streamable-http"],
    )
    parser.add_argument("--host", default=os.getenv("MCP_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MCP_PORT", "8101")))
    parser.add_argument("--path", default=os.getenv("MCP_PATH", "/mcp"))
    args = parser.parse_args()

    if args.transport == "stdio":
        mcp_app.run(transport="stdio")
    else:
        mcp_app.run(
            transport=args.transport,
            host=args.host,
            port=args.port,
            path=args.path,
        )
