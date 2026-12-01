"""Request and response contracts for embedding and semantic search."""

from pydantic import BaseModel, Field, model_validator

from app.core.config import DEFAULT_CHUNK_CONFIG_ID
from app.schemas.preprocessing import PageSelection


class EmbeddingRequest(PageSelection):
    all_saved_pages: bool = False
    chunk_config_ids: list[str] = Field(
        default_factory=lambda: [DEFAULT_CHUNK_CONFIG_ID],
        min_length=1,
    )
    reuse_existing: bool = Field(
        default=False,
        description="Azonos embeddingmodell esetén a változatlan chunkok vektorainak újrahasználata.",
    )

    @model_validator(mode="after")
    def validate_all_saved_pages(self) -> "EmbeddingRequest":
        if self.all_saved_pages and (self.page_id is not None or self.start_page is not None):
            raise ValueError("Az összes mentett oldal kiválasztása mellé nem adható meg oldal vagy tartomány.")
        return self


class EmbeddingResult(BaseModel):
    page_id: int | None
    page: str
    chunk_config_id: str
    collection_name: str
    chunks_jsonl: str
    embedded_count: int
    skipped_count: int
    reused_count: int = 0


class EmbeddingResponse(BaseModel):
    results: list[EmbeddingResult]
    embedded_count: int
    skipped_count: int
    reused_count: int = 0


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    chunk_config_id: str = DEFAULT_CHUNK_CONFIG_ID
    top_k: int = Field(default=5, ge=1, le=20)


class SearchHit(BaseModel):
    rank: int
    page_id: int | None
    page: str
    document_id: str
    document_index: int
    chunk_id: str
    chunk_config_id: str
    chunk_index: int
    token_count: int
    text: str
    source_url: str
    distance: float


class SearchResponse(BaseModel):
    query: str
    chunk_config_id: str
    results: list[SearchHit]
