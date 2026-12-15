# Geophysics Agent

A cloud-based agentic system for spectral induced polarization (SIP) laboratory data. The language model plans, calls tools and explains; every number comes from a tool.

Companion code for: C. Zeng, *Numbers from tools, words from the model: a cloud-based agentic system for spectral induced polarization, validated against an independent reactive-transport model* (arXiv preprint).

## Layout

| Folder | What it is |
|---|---|
| `frontend/` | Streamlit web frontend: chat, upload with metadata capture, figures |
| `ETL-tool/` | Event-driven ingest (AWS Lambda): parse, validate, content-hash deduplication, provenance, Parquet output |
| `Agentic-systems/` | Agent backend: LangGraph ReAct loop on Claude (Amazon Bedrock), code sandbox, Langfuse tracing |
| `Characterization-tool/` | MCP service, 18 tools: QC, Kramers-Kronig, Cole-Cole/Pelton and σ″ fits, features, repeatability |
| `Modeling-tool/` | MCP service, 33 tools: PHREEQC, pore fluid, cation-exchange transport, SIP calibration and prediction, OpenPNM, robustness, design |
| `rag-tool/` | MCP service, 3 tools: keyword, neural and hybrid search over the literature corpus (OpenSearch Serverless) |
| `infra-cdk/` | AWS CDK for the deployment (ECS services, ALB, S3, Lambda, IAM) |
| `langfuse-cdk/` | AWS CDK for the self-hosted Langfuse observability stack (web, worker, ClickHouse, Postgres, Redis); see `LANGFUSE-RUNBOOK.md` |
| `report/` | Verification (mutation tests, regression runs, synthetic column), figure scripts and the paper sources (`report/paper/arxiv/`) |
| `rawdata/strobel2025_zenodo_12788754/standard/` | The case-study data converted to the standard format, the validation scripts and the fit results |

## Running

Each service has its own `requirements.txt`, `Dockerfile`, `.env.example` and `tests/`. Copy `.env.example` to `.env` and fill it in; never commit `.env`. The Langfuse stack needs its own `SALT`, `NEXTAUTH_SECRET` and `ENCRYPTION_KEY` in `langfuse-cdk/config/config.py` (placeholders show how to generate them).

```bash
cd Modeling-tool && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt && pytest -q
```

## Case-study data

The converted ZnBr₂/OM01 data in `rawdata/.../standard/` are derived from Strobel, Störiko, Cirpka & Mellage (2025), *Water Resources Research* 61, e2024WR038567, https://doi.org/10.1029/2024WR038567. The original data, code and posterior samples (MIT license) are at https://doi.org/10.5281/zenodo.12788754. The figure scripts that compare with the published model expect that archive unpacked at `rawdata/strobel2025_zenodo_12788754/DataPublication/`.

## Not included

Credentials and `.env` files, virtual environments, the literature PDFs behind the corpus, demo videos, and internal report templates.
