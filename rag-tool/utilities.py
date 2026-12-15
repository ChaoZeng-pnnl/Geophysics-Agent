"""OpenSearch Serverless client and query helpers for the geophysics-corpus index."""

import logging
import os
from typing import Any, Sequence

import boto3
from dotenv import load_dotenv
from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection

from schema import DEFAULT_INDEX_NAME, HYBRID_PIPELINE, ChunkMetadata, Citation

load_dotenv()

logger = logging.getLogger(__name__)

AOSS_MODEL_ID = os.environ["AOSS_MODEL_ID"]

_client: OpenSearch | None = None


SEARCH_TIMEOUT_S = 30
SEARCH_MAX_RETRIES = 1

# The vector side of the index goes cold after hours without a query: the first
# search_hybrid on 2026-11-09 (after 3.5 h idle) and on 2026-11-10 (overnight)
# hung past both 30 s attempts, while keyword search answered at once and warm
# hybrid searches took 2-19 s. A small neural query every few minutes keeps it
# warm; it may wait longer than a user's search, since nobody is waiting on it.
KEEP_WARM_INTERVAL_S = int(os.getenv("RAG_KEEP_WARM_S", "600"))
KEEP_WARM_TIMEOUT_S = 120


def get_client() -> OpenSearch:
    """Return a lazily-initialised, cached AOSS client."""
    global _client
    if _client is not None:
        return _client

    session = boto3.Session(
        aws_access_key_id=os.environ.get("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=os.environ.get("AWS_SECRET_ACCESS_KEY"),
        aws_session_token=os.environ.get("AWS_SESSION_TOKEN"),
        region_name=os.environ.get("AWS_REGION", "us-west-2"),
    )
    credentials = session.get_credentials()
    if credentials is None:
        raise RuntimeError("No AWS credentials found.")

    region = os.environ.get("AWS_REGION", "us-west-2")
    auth = AWSV4SignerAuth(credentials, region=region, service="aoss")

    endpoint = os.environ["AOSS_ENDPOINT"].rstrip("/")
    host = endpoint.replace("https://", "")

    _client = OpenSearch(
        hosts=[{"host": host, "port": 443}],
        http_auth=auth,
        use_ssl=True,
        verify_certs=True,
        pool_maxsize=20,
        # A search normally answers in ~2.5 s, ~17-19 s when several arrive at
        # once. One stalled past 60 s in the 2026-11-09 demo and the agent lost
        # that search. Give up at 30 s and retry once: the worst case stays at
        # the old 60 s, and a stalled request gets a second chance.
        timeout=SEARCH_TIMEOUT_S,
        retry_on_timeout=True,
        max_retries=SEARCH_MAX_RETRIES,
        connection_class=RequestsHttpConnection,
    )
    logger.info("AOSS client initialised: host=%s", host)
    return _client


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _year_filter(start_year: int | None, end_year: int | None) -> dict[str, Any] | None:
    if start_year is None and end_year is None:
        return None
    bounds: dict[str, Any] = {}
    if start_year is not None:
        bounds["gte"] = start_year
    if end_year is not None:
        bounds["lte"] = end_year
    return {"range": {"year": bounds}}


def _chunk_type_filter(chunk_type: str) -> dict[str, Any] | None:
    if not chunk_type:
        return None
    return {"term": {"chunk_type": chunk_type}}


def _build_filters(
    chunk_type: str = "",
    start_year: int | None = None,
    end_year: int | None = None,
) -> list[dict[str, Any]]:
    filters: list[dict[str, Any]] = []
    f = _chunk_type_filter(chunk_type)
    if f:
        filters.append(f)
    y = _year_filter(start_year, end_year)
    if y:
        filters.append(y)
    return filters


def _coerce_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if v)
    return str(value)


def _parse_hit(hit: dict[str, Any]) -> Citation:
    src = hit.get("_source", {})
    meta = ChunkMetadata(
        doc_id=src.get("doc_id", ""),
        chunk_index=src.get("chunk_index", 0) or 0,
        chunk_type=src.get("chunk_type", ""),
        title=_coerce_str(src.get("title", "")),
        authors=_coerce_str(src.get("authors", "")),
        doi=src.get("doi", ""),
        journal=src.get("journal", ""),
        keywords=src.get("keywords") or [],
        year=src.get("year", 0) or 0,
        page_no=src.get("page_no", 0) or 0,
        figure_caption=src.get("figure_caption", ""),
        figure_id=src.get("figure_id", ""),
        figure_image_url=src.get("figure_image_url", ""),
        table_caption=src.get("table_caption", ""),
        table_file_url=src.get("table_file_url", ""),
    )
    return Citation(
        chunk_id=src.get("chunk_id", hit.get("_id", "")),
        content=src.get("content", ""),
        score=float(hit.get("_score") or 0.0),
        metadata=meta,
    )


def _parse_response(response: dict[str, Any]) -> list[Citation]:
    hits = response.get("hits", {}).get("hits", [])
    results = [_parse_hit(h) for h in hits]
    logger.info("Parsed %d hits", len(results))
    return results


# ---------------------------------------------------------------------------
# Query functions
# ---------------------------------------------------------------------------

def query_keyword(
    terms: Sequence[str],
    *,
    index_name: str = DEFAULT_INDEX_NAME,
    size: int = 10,
    text_fields: Sequence[str] = ("content", "title", "authors", "keywords"),
    chunk_type: str = "",
    start_year: int | None = None,
    end_year: int | None = None,
) -> list[Citation]:
    """BM25 multi-match keyword search over text and metadata fields."""
    filters = _build_filters(chunk_type, start_year, end_year)
    mm: dict[str, Any] = {
        "multi_match": {
            "query": " ".join(terms),
            "fields": list(text_fields),
            "type": "best_fields",
        }
    }
    query: dict[str, Any] = (
        {"bool": {"must": [mm], "filter": filters}} if filters else mm
    )
    body: dict[str, Any] = {
        "_source": {"excludes": ["embedding"]},
        "size": size,
        "query": query,
    }
    logger.info("keyword query: terms=%s index=%s size=%d", list(terms), index_name, size)
    resp = get_client().search(index=index_name, body=body)
    return _parse_response(resp)


def query_neural(
    question: str,
    *,
    index_name: str = DEFAULT_INDEX_NAME,
    size: int = 10,
    k: int = 50,
    chunk_type: str = "",
    start_year: int | None = None,
    end_year: int | None = None,
) -> list[Citation]:
    """Semantic neural search — embeddings generated server-side by AOSS Titan pipeline."""
    filters = _build_filters(chunk_type, start_year, end_year)
    neural_clause: dict[str, Any] = {
        "neural": {
            "embedding": {
                "query_text": question,
                "model_id": AOSS_MODEL_ID,
                "k": k,
            }
        }
    }
    query: dict[str, Any] = (
        {"bool": {"must": [neural_clause], "filter": filters}}
        if filters
        else neural_clause
    )
    body: dict[str, Any] = {
        "_source": {"excludes": ["embedding"]},
        "size": size,
        "query": query,
    }
    logger.info("neural query: question=%r index=%s k=%d size=%d", question, index_name, k, size)
    resp = get_client().search(index=index_name, body=body)
    return _parse_response(resp)


def query_hybrid(
    question: str,
    *,
    index_name: str = DEFAULT_INDEX_NAME,
    size: int = 10,
    k: int = 50,
    text_fields: Sequence[str] = ("content", "title", "authors", "keywords"),
    chunk_type: str = "",
    start_year: int | None = None,
    end_year: int | None = None,
) -> list[Citation]:
    """Hybrid BM25 + neural search using the AOSS hybrid-search-pipeline."""
    filters = _build_filters(chunk_type, start_year, end_year)
    body: dict[str, Any] = {
        "_source": {"excludes": ["embedding"]},
        "size": size,
        "query": {
            "hybrid": {
                "queries": [
                    {
                        "bool": {
                            "must": [
                                {
                                    "multi_match": {
                                        "query": question,
                                        "fields": list(text_fields),
                                    }
                                }
                            ],
                            "filter": filters,
                        }
                    },
                    {
                        "bool": {
                            "must": [
                                {
                                    "neural": {
                                        "embedding": {
                                            "query_text": question,
                                            "model_id": AOSS_MODEL_ID,
                                            "k": k,
                                        }
                                    }
                                }
                            ],
                            "filter": filters,
                        }
                    },
                ]
            }
        },
    }
    logger.info("hybrid query: question=%r index=%s k=%d size=%d", question, index_name, k, size)
    resp = get_client().search(
        index=index_name,
        body=body,
        params={"search_pipeline": HYBRID_PIPELINE},
    )
    return _parse_response(resp)


def warm_index(index_name: str = DEFAULT_INDEX_NAME) -> float:
    """Run one minimal neural query so the vector index stays loaded. Returns seconds."""
    import time

    body = {
        "_source": False,
        "size": 1,
        "query": {"neural": {"embedding": {
            "query_text": "spectral induced polarization", "model_id": AOSS_MODEL_ID, "k": 1}}},
    }
    start = time.monotonic()
    get_client().search(index=index_name, body=body, request_timeout=KEEP_WARM_TIMEOUT_S)
    return time.monotonic() - start


def keep_warm(interval_s: int = KEEP_WARM_INTERVAL_S, stop=None, max_rounds: int | None = None) -> int:
    """Warm the index now and then every ``interval_s`` until ``stop`` is set.

    Runs in a daemon thread. A failed round is logged as a warning and the loop
    goes on: a missed warm-up only means the next user search may be slow,
    which is what happened without it. Returns the number of rounds that failed.
    """
    import threading

    stop = stop or threading.Event()
    failures = 0
    rounds = 0
    while not stop.is_set():
        try:
            logger.info("keep-warm: neural query answered in %.1f s", warm_index())
        except Exception as exc:  # noqa: BLE001 - logged, and the loop must survive
            failures += 1
            logger.warning("keep-warm: neural query failed (%s: %s)", type(exc).__name__, exc)
        rounds += 1
        if max_rounds is not None and rounds >= max_rounds:
            break
        stop.wait(interval_s)
    return failures
