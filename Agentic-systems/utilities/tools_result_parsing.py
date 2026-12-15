"""Parse tool outputs into API response objects."""

import logging
import re
from typing import Any
from functools import lru_cache

import markdown as md
import requests
from langchain_core.messages import ToolMessage

from utilities.api_schema import Citation, Image

logger = logging.getLogger(__name__)

_RAG_TOOL_NAMES = {"search_keyword", "search_neural", "search_hybrid"}
_VIZ_TOOL_NAME = "visualization_engine"

# Corpus table assets are markdown files in the geophysics-corpus-assets bucket.
_TABLE_FETCH_TIMEOUT = 10
_TABLE_MAX_BYTES = 200_000
# Leading provenance line written by the corpus pipeline, e.g.
# "(p3) - 10x4 - source=docling" (the dashes are em dashes).
_PROVENANCE_RE = re.compile(r"^\(p\d+\)\s*[—-]\s*\d+x\d+\s*[—-]\s*source=.*$")


def is_rag_tool(tool_name: str) -> bool:
    return tool_name in _RAG_TOOL_NAMES


def is_viz_tool(tool_name: str) -> bool:
    return tool_name == _VIZ_TOOL_NAME


def parse_citations(tool_message: ToolMessage) -> list[Citation]:
    """Parse citations from a RAG tool message.

    The rag-tool returns Citation objects whose metadata lives under the
    `metadata` sub-object (title, authors, year, doi, journal …).
    """
    citations: list[Citation] = []
    try:
        artifact = getattr(tool_message, "artifact", None)
        if isinstance(artifact, dict):
            results = artifact.get("structured_content", {}).get("result", [])
        else:
            import json
            content = getattr(tool_message, "content", "")
            if isinstance(content, str):
                try:
                    results = json.loads(content)
                except Exception:
                    results = []
            elif isinstance(content, list):
                results = content
            else:
                results = []

        for idx, item in enumerate(results, start=1):
            if not isinstance(item, dict):
                continue
            meta = item.get("metadata", {}) or {}
            citations.append(
                Citation(
                    chunk_id=item.get("chunk_id") or meta.get("doc_id", ""),
                    title=meta.get("title", ""),
                    authors=meta.get("authors", ""),
                    publish_year=meta.get("year", 0),
                    full_text=item.get("content", ""),
                    tag_number=idx,
                    document_id=meta.get("doc_id", ""),
                    page_start=meta.get("page_no"),
                    doi=meta.get("doi"),
                    journal=meta.get("journal"),
                    score=item.get("score"),
                    chunk_type=meta.get("chunk_type", ""),
                    figure_caption=meta.get("figure_caption", ""),
                    figure_image_url=meta.get("figure_image_url", ""),
                    table_caption=meta.get("table_caption", ""),
                    table_file_url=meta.get("table_file_url", ""),
                )
            )
    except Exception as exc:
        logger.error("Failed to parse citations: %s", exc, exc_info=True)
    return citations


def _clean_caption(caption: str) -> str:
    """Drop the corpus pipeline's provenance line from an indexed caption.

    Indexed table captions arrive as "(p3) - 10x4 - source=docling\n\nTable 2. …";
    only the human-readable part belongs in the UI.
    """
    kept = [
        line.strip()
        for line in (caption or "").splitlines()
        if line.strip() and not _PROVENANCE_RE.match(line.strip())
    ]
    return " ".join(kept)


@lru_cache(maxsize=256)
def _fetch_table_html(url: str) -> tuple[str, str] | None:
    """Fetch a corpus table asset and render it as (caption, HTML table).

    The asset is markdown: a provenance line, the caption, then a pipe table.
    Returns None when the asset cannot be fetched, so a dead URL degrades to a
    text-only citation instead of failing the turn. Cached because the same
    table is commonly cited across turns of a conversation.
    """
    try:
        resp = requests.get(url, timeout=_TABLE_FETCH_TIMEOUT)
        resp.raise_for_status()
    except requests.RequestException as exc:
        logger.warning("Could not fetch table asset %s: %s", url, exc)
        return None

    raw = resp.content[:_TABLE_MAX_BYTES].decode("utf-8", errors="replace")
    truncated = len(resp.content) > _TABLE_MAX_BYTES
    if truncated:
        logger.warning("Table asset %s exceeded %d bytes; truncated", url, _TABLE_MAX_BYTES)

    caption_lines: list[str] = []
    body_lines: list[str] = []
    for line in raw.splitlines():
        # Everything before the first pipe row is provenance and caption.
        if not body_lines and not line.lstrip().startswith("|"):
            stripped = line.strip()
            if stripped and not _PROVENANCE_RE.match(stripped):
                caption_lines.append(stripped)
            continue
        body_lines.append(line)

    if not body_lines:
        logger.warning("Table asset %s contained no table rows", url)
        return None

    table_html = md.markdown("\n".join(body_lines), extensions=["tables"])
    if truncated:
        table_html += "<div class='table-note'>Table truncated for display.</div>"
    return " ".join(caption_lines), table_html


def evidence_images(citations: list[Citation]) -> list[Image]:
    """Build display-ready visuals for figure and table citations.

    Figures are passed through as public S3 URLs (the browser fetches them).
    Tables are fetched and converted to HTML here, so they arrive as a visual
    artifact rather than a link. Each image carries source_chunk_id so the
    frontend can attribute it to its citation and keep it apart from the
    agent's own generated plots.
    """
    images: list[Image] = []
    for c in citations:
        if c.chunk_type == "figure" and c.figure_image_url:
            images.append(
                Image(
                    id=f"fig_{c.chunk_id}",
                    url=c.figure_image_url,
                    mime_type="image/png",
                    title=c.figure_caption or c.title,
                    source_chunk_id=c.chunk_id,
                )
            )
        elif c.chunk_type == "table" and c.table_file_url:
            fetched = _fetch_table_html(c.table_file_url)
            if fetched is None:
                continue
            asset_caption, html = fetched
            images.append(
                Image(
                    id=f"tbl_{c.chunk_id}",
                    html=html,
                    mime_type="text/html",
                    title=_clean_caption(c.table_caption) or asset_caption or c.title,
                    source_chunk_id=c.chunk_id,
                )
            )
    return images


# Sandbox artifacts arrive named "image" or "file" by the runtime, which is no
# more use as a caption than no name at all. A real caption comes from the
# visualization tool's figure_title argument.
_PLACEHOLDER_NAMES = {"image", "file", "figure", "plot", "output"}


def _figure_title(item: dict, idx: int) -> str:
    title = (item.get("title") or "").strip()
    if title:
        return title
    name = (item.get("name") or "").strip()
    if name and name.lower().rsplit(".", 1)[0] not in _PLACEHOLDER_NAMES:
        return name
    return f"Figure {idx}"


def parse_viz_images(tool_message: ToolMessage) -> list[Image]:
    """Extract images from a visualization_engine tool message.

    The AgentCore sandbox returns artifacts with keys:
      - mimeType / mime_type
      - data      (raw bytes encoded as base64 str by sandbox_tools.py)
      - data_base64
      - text      (for HTML/SVG artifacts)
    """
    images: list[Image] = []
    try:
        artifact = getattr(tool_message, "artifact", None)
        if not isinstance(artifact, dict):
            return images

        # Full artifact may have been stored; resolve via artifact_manager if needed.
        visual_artifacts = (
            artifact.get("structured_content", {})
            .get("result", {})
            .get("visual_artifacts", [])
        )

        for idx, item in enumerate(visual_artifacts or [], start=1):
            if not isinstance(item, dict):
                # Could be an Image instance serialised by sandbox_tools
                if hasattr(item, "model_dump"):
                    item = item.model_dump()
                else:
                    continue

            mime_type = item.get("mime_type") or item.get("mimeType")
            data_b64 = item.get("data_base64") or item.get("data")
            text_payload = item.get("text")
            html_payload = item.get("html")

            # AgentCore HTML artifact lives in `text` when mimeType is text/html
            if html_payload is None and isinstance(text_payload, str) and (mime_type or "").startswith("text/html"):
                html_payload = text_payload

            images.append(
                Image(
                    id=item.get("id") or f"visual_artifact_{idx}",
                    title=_figure_title(item, idx),
                    mime_type=mime_type,
                    data_base64=data_b64,
                    html=html_payload,
                    url=item.get("url"),
                )
            )
    except Exception as exc:
        logger.error("Failed to parse viz images: %s", exc, exc_info=True)
    return images


def parse_images(tool_message: ToolMessage) -> list[Image]:
    """Generic image extractor (for non-viz tools that embed images)."""
    return parse_viz_images(tool_message)


def message_text(content: Any) -> str:
    """The reader-facing text of an assistant message.

    A model may return its content as a plain string or as a list of blocks.
    Claude 5.x on Bedrock does the latter: a ``reasoning_content`` block holding
    an empty text and a base64 signature, then the answer in a ``text`` block.
    Stringifying that list is what put a Python repr and the signature at the
    top of the answer the user reads, so only text blocks are joined here.

    Anything unrecognised falls back to ``str``, because showing something odd
    beats showing nothing.
    """
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text") or ""
                if text:
                    parts.append(text)
        return "\n".join(parts).strip()
    return str(content).strip() if content else ""


def number_citations(citations: list[Citation]) -> list[Citation]:
    """Drop repeated chunks and number what is left 1..N in order of first retrieval.

    Each search call numbers its own hits from 1, so a turn with several searches
    had [2]..[6] twice in References. The model cites by author and year, not by
    these numbers, so renumbering across the turn changes nothing it said.
    """
    seen: set[str] = set()
    out: list[Citation] = []
    for c in citations:
        if not c.chunk_id or c.chunk_id in seen:
            continue
        seen.add(c.chunk_id)
        out.append(c.model_copy(update={"tag_number": len(out) + 1}))
    return out


def rag_call_output(tool_message: ToolMessage, citations: list[Citation]) -> Any:
    """What a literature search returned, compact enough for the Tool calls panel.

    Searches used to be turned into citations only and left out of the panel, so
    a turn of four searches and one model call showed "Tool calls (1)", and a
    failed search was invisible. The full text is already in References.
    """
    content = getattr(tool_message, "content", "")
    text = content if isinstance(content, str) else ""
    if text.lstrip().startswith("Error"):
        return text[:2000]
    return {
        "hits": len(citations),
        "sources": [
            " · ".join(
                str(v) for v in (c.title or c.document_id, c.publish_year or None,
                                 f"p. {c.page_start}" if c.page_start else None,
                                 c.chunk_type or None) if v
            )
            for c in citations
        ],
    }
