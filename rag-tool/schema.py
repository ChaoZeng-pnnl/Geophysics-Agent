"""Pydantic models for the geophysics-corpus AOSS index."""

import os
from typing import List, Optional
from pydantic import BaseModel, Field

DEFAULT_INDEX_NAME = os.getenv("OPENSEARCH_INDEX", "geophysics-corpus")
HYBRID_PIPELINE = "hybrid-search-pipeline"


class ChunkMetadata(BaseModel):
    doc_id: str = ""
    chunk_index: int = 0
    chunk_type: str = ""          # "text" | "figure" | "table"
    title: str = ""
    authors: str = ""
    doi: str = ""
    journal: str = ""
    keywords: List[str] = Field(default_factory=list)
    year: int = 0
    page_no: int = 0
    figure_caption: str = ""
    figure_id: str = ""
    figure_image_url: str = ""
    table_caption: str = ""
    table_file_url: str = ""


class Citation(BaseModel):
    chunk_id: str
    content: str          # the text body of the chunk
    score: float = 0.0
    metadata: ChunkMetadata = Field(default_factory=ChunkMetadata)
