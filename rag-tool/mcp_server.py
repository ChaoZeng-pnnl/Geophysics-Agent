"""MCP server — RAG access over the geophysics-corpus AOSS index."""

import logging
import os
from enum import Enum
from typing import Annotated, Sequence

from dotenv import load_dotenv
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import JSONResponse

load_dotenv()

from utilities import query_keyword, query_neural, query_hybrid
from schema import Citation

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

N_RESULTS_MAX = int(os.getenv("N_RESULTS_MAX", 10))

mcp_app = FastMCP("Geophysics corpus RAG — AOSS")


@mcp_app.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


class ChunkType(str, Enum):
    ANY = ""
    TEXT = "text"
    FIGURE = "figure"
    TABLE = "table"


def _cap(size: int) -> int:
    return min(size, N_RESULTS_MAX) if N_RESULTS_MAX > 0 else size


@mcp_app.tool(
    name="search_keyword",
    description=(
        "BM25 keyword search over the geophysics literature corpus. "
        "Searches the content, title, authors, and keywords fields. "
        "Use for exact term matching or author/journal lookups."
    ),
)
def search_keyword_tool(
    terms: Annotated[Sequence[str], "Keyword terms to search for"],
    size: Annotated[int, f"Number of results (max {N_RESULTS_MAX})"] = N_RESULTS_MAX,
    chunk_type: ChunkType = ChunkType.ANY,
    start_year: Annotated[int | None, "Inclusive lower bound for publication year"] = None,
    end_year: Annotated[int | None, "Inclusive upper bound for publication year"] = None,
) -> list[Citation]:
    logger.info("search_keyword: terms=%s size=%d chunk_type=%s", list(terms), size, chunk_type)
    return query_keyword(
        terms=terms,
        size=_cap(size),
        chunk_type=chunk_type.value,
        start_year=start_year,
        end_year=end_year,
    )


@mcp_app.tool(
    name="search_neural",
    description=(
        "Semantic neural search over the geophysics literature corpus using "
        "Bedrock Titan Text Embed v2 (server-side, 1024-d, cosine). "
        "Best for conceptual or natural-language questions."
    ),
)
def search_neural_tool(
    question: Annotated[str, "Natural-language question or query"],
    size: Annotated[int, f"Number of results (max {N_RESULTS_MAX})"] = N_RESULTS_MAX,
    k: Annotated[int, "Nearest-neighbour candidates (pre-filter)"] = 50,
    chunk_type: ChunkType = ChunkType.ANY,
    start_year: Annotated[int | None, "Inclusive lower bound for publication year"] = None,
    end_year: Annotated[int | None, "Inclusive upper bound for publication year"] = None,
) -> list[Citation]:
    logger.info("search_neural: question=%r size=%d k=%d chunk_type=%s", question, size, k, chunk_type)
    return query_neural(
        question=question,
        size=_cap(size),
        k=k,
        chunk_type=chunk_type.value,
        start_year=start_year,
        end_year=end_year,
    )


@mcp_app.tool(
    name="search_hybrid",
    description=(
        "Hybrid BM25 + neural search over the geophysics literature corpus. "
        "Combines keyword precision with semantic recall via the AOSS "
        "hybrid-search-pipeline (min-max norm, 0.3 BM25 / 0.7 neural). "
        "Recommended default for most scientific questions."
    ),
)
def search_hybrid_tool(
    question: Annotated[str, "Natural-language question or query"],
    size: Annotated[int, f"Number of results (max {N_RESULTS_MAX})"] = N_RESULTS_MAX,
    k: Annotated[int, "Nearest-neighbour candidates (pre-filter)"] = 50,
    chunk_type: ChunkType = ChunkType.ANY,
    start_year: Annotated[int | None, "Inclusive lower bound for publication year"] = None,
    end_year: Annotated[int | None, "Inclusive upper bound for publication year"] = None,
) -> list[Citation]:
    logger.info("search_hybrid: question=%r size=%d k=%d chunk_type=%s", question, size, k, chunk_type)
    return query_hybrid(
        question=question,
        size=_cap(size),
        k=k,
        chunk_type=chunk_type.value,
        start_year=start_year,
        end_year=end_year,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Geophysics corpus RAG MCP server")
    parser.add_argument(
        "--transport",
        default=os.getenv("MCP_TRANSPORT", "streamable-http"),
        choices=["stdio", "http", "sse", "streamable-http"],
    )
    parser.add_argument("--host", default=os.getenv("MCP_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MCP_PORT", "8102")))
    parser.add_argument("--path", default=os.getenv("MCP_PATH", "/mcp"))
    args = parser.parse_args()

    from utilities import KEEP_WARM_INTERVAL_S, keep_warm

    if KEEP_WARM_INTERVAL_S > 0:
        import threading

        threading.Thread(target=keep_warm, name="aoss-keep-warm", daemon=True).start()
        logger.info("keep-warm: neural query every %d s", KEEP_WARM_INTERVAL_S)

    if args.transport == "stdio":
        mcp_app.run(transport="stdio")
    else:
        mcp_app.run(
            transport=args.transport,
            host=args.host,
            port=args.port,
            path=args.path,
        )
