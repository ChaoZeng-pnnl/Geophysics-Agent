"""SIP Characterization MCP Server.

Exposes Kramers-Kronig validation, Cole-Cole fitting, spectral feature
extraction and spectrum export as MCP tools backed by the local DRT analysis
library. Data arrives already cleaned: the ingest pipeline parses instrument
exports on upload and this service reads datasets by id.

Plotting is handled by a separate sandbox that reads the JSON metadata files
written by each tool when SIP_OUTPUT_DIR (or the per-call output_dir parameter)
is configured.
"""
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

from tools.sip_loader import (
    export_sip_spectrum,
    get_digitized_series,
    get_monitoring_series,
    get_run_metadata,
    list_sip_datasets,
    list_sip_runs,
)
from tools.sip_qc import run_kk_check
from tools.sip_series import features_series, fit_series, qc_series
from tools.sip_fitting import (
    fit_cole_cole_model,
    auto_select_cole_cole_model,
    fit_pelton_cole_cole_model,
    fit_havriliak_negami_model,
)
from tools.sip_features import extract_sip_features
from tools.series_reproducibility import series_reproducibility
from tools.sigma_imag_fitting import (
    fit_sigma_imag_series_tool,
    fit_sigma_imag_spectrum_tool,
)


mcp_app = FastMCP("SIP Characterization Tools")


# Health check endpoints
@mcp_app.custom_route("/sip/health", methods=["GET"])
async def health_sip(request: Request) -> JSONResponse:
    """Health check under /sip path."""
    return JSONResponse({"status": "ok"}, status_code=200)


@mcp_app.custom_route("/health", methods=["GET"])
async def health_root(request: Request) -> JSONResponse:
    """Health check on root path."""
    return JSONResponse({"status": "ok"}, status_code=200)


# Register tools
mcp_app.tool(name="characterization__list_datasets", annotations={"title": "List ingested SIP series"})(list_sip_datasets)
mcp_app.tool(name="characterization__list_runs", annotations={"title": "List the measurements in a series"})(list_sip_runs)
mcp_app.tool(name="characterization__get_run_metadata", annotations={"title": "Get one measurement's metadata and acquisition conditions"})(get_run_metadata)
mcp_app.tool(name="characterization__get_monitoring_series", annotations={"title": "Get a geochemical monitoring time series"})(get_monitoring_series)
mcp_app.tool(name="characterization__get_digitized_series", annotations={"title": "Get the curves of a series digitized from a figure"})(get_digitized_series)
mcp_app.tool(name="characterization__export_sip_spectrum", annotations={"title": "Export raw SIP spectrum arrays to JSON for plotting"})(export_sip_spectrum)
mcp_app.tool(name="characterization__run_kk_check", annotations={"title": "Run Kramers-Kronig consistency check"})(run_kk_check)
mcp_app.tool(name="characterization__fit_cole_cole_model", annotations={"title": "Fit fixed-order Cole-Cole model"})(fit_cole_cole_model)
mcp_app.tool(name="characterization__auto_select_cole_cole_model", annotations={"title": "Auto-select Cole-Cole model order via BIC"})(auto_select_cole_cole_model)
mcp_app.tool(name="characterization__fit_pelton_cole_cole_model", annotations={"title": "Fit Pelton Cole-Cole model (geophysical parameterization)"})(fit_pelton_cole_cole_model)
mcp_app.tool(name="characterization__fit_havriliak_negami_model", annotations={"title": "Fit Havriliak-Negami model (two-exponent generalization)"})(fit_havriliak_negami_model)
mcp_app.tool(name="characterization__fit_sigma_imag_spectrum", annotations={"title": "Fit a Cole-Cole relaxation to a supplied sigma'' spectrum"})(fit_sigma_imag_spectrum_tool)
mcp_app.tool(name="characterization__series_reproducibility", annotations={"title": "Run-to-run scatter of fitted tau and m"})(series_reproducibility)
mcp_app.tool(name="characterization__fit_sigma_imag_series", annotations={"title": "Fit every stage of a digitized sigma'' series"})(fit_sigma_imag_series_tool)
mcp_app.tool(name="characterization__extract_sip_features", annotations={"title": "Extract scalar SIP spectral features"})(extract_sip_features)

# Series-level tools. A time-series question asked run by run costs a model
# round trip per run — the expensive part — so these do the whole series in one
# call and fan the work out internally.
mcp_app.tool(name="characterization__qc_series", annotations={"title": "Kramers-Kronig check every run of a series"})(qc_series)
mcp_app.tool(name="characterization__fit_series", annotations={"title": "Fit a Pelton Cole-Cole model to every run of a series"})(fit_series)
mcp_app.tool(name="characterization__features_series", annotations={"title": "Extract spectral features for every run of a series"})(features_series)


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description="SIP Characterization MCP server")
    parser.add_argument(
        "--transport",
        default=os.getenv("MCP_TRANSPORT", "streamable-http"),
        choices=["stdio", "http", "sse", "streamable-http"],
    )
    parser.add_argument("--host", default=os.getenv("MCP_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MCP_PORT", "8100")))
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
