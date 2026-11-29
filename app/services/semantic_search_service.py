"""Coordinate chunking, embedding generation, and semantic search."""

from dataclasses import dataclass
from typing import Any

from app.core.chunk_config import ChunkConfigRegistry
from app.core.config import EMBEDDING_BATCH_SIZE
from app.models.source_page import SourcePage
from app.repositories.chroma_repository import ChromaRepository, VectorRecord
from app.repositories.file_repository import FileRepository
from app.schemas.chunking import ChunkConfig
from app.services.chunking_service import ChunkingService
from app.services.embedding_service import EmbeddingService


TOP_RESULTS = 5


@dataclass(frozen=True)
class EmbeddingSummary:
    page_id: int | None
    page: str
    chunk_config_id: str
    collection_name: str
    chunks_jsonl: str
    embedded_count: int
    skipped_count: int
    reused_count: int = 0


class SemanticSearchService:
    def __init__(
        self,
        file_repository: FileRepository | None = None,
        ollama_client: Any | None = None,
        embedding_service: EmbeddingService | None = None,
        chunking_service: ChunkingService | None = None,
        chunk_config_registry: ChunkConfigRegistry | None = None,
    ) -> None:
        self.file_repository = file_repository or FileRepository()
        self.embedding_service = embedding_service or EmbeddingService(
            ollama_client=ollama_client
        )
        self.chunking_service = chunking_service or ChunkingService()
        self.chunk_config_registry = chunk_config_registry or ChunkConfigRegistry()
        self.vector_stores: dict[str, ChromaRepository] = {}

    def embed_pages(
        self,
        pages: list[SourcePage] | None,
        chunk_config_ids: list[str] | None = None,
        *,
        reuse_existing: bool = False,
    ) -> list[EmbeddingSummary]:
        """Index selected pages, or synchronize all saved pages when pages is None."""
        synchronize = pages is None
        if pages is None:
            pages = self.file_repository.document_pages()
            if not pages:
                raise FileNotFoundError("Nem található mentett documents.jsonl fájl.")

        configs = self.chunk_config_registry.resolve(chunk_config_ids)
        summaries = [
            self.embed_page(page, config, reuse_existing=reuse_existing)
            for page in pages
            for config in configs
        ]
        if synchronize:
            saved_pages = set(self.file_repository.document_pages())
            for config in configs:
                vector_store = self.vector_store_for(config)
                for page in vector_store.stored_pages() - saved_pages:
                    with self.file_repository.page_lock(page):
                        if not (self.file_repository.page_dir(page) / "documents.jsonl").is_file():
                            vector_store.delete(vector_store.stored_ids_for_page(page.name))
        return summaries

    def embed_page(
        self,
        page: SourcePage,
        config: ChunkConfig,
        *,
        reuse_existing: bool = False,
    ) -> EmbeddingSummary:
        with self.file_repository.page_lock(page):
            return self._embed_page(page, config, reuse_existing=reuse_existing)

    def _embed_page(
        self,
        page: SourcePage,
        config: ChunkConfig,
        *,
        reuse_existing: bool,
    ) -> EmbeddingSummary:
        documents = self.file_repository.load_documents(page)
        chunks = self.chunking_service.chunk_documents(documents, config)
        self.file_repository.save_chunks(page, config.id, chunks)
        vector_store = self.vector_store_for(config)
        answer_statuses = {
            document["document_id"]: document["answer_status"] or "no_complaint"
            for document in documents
        }

        records: list[VectorRecord] = []
        for chunk in chunks:
            metadata: dict[str, str | int] = {
                "page": chunk.source_page,
                "document_id": chunk.document_id,
                "document_index": chunk.document_index,
                "chunk_id": chunk.chunk_id,
                "chunk_config_id": chunk.chunk_config_id,
                "chunk_index": chunk.chunk_index,
                "strategy": chunk.strategy,
                "token_start": chunk.token_start,
                "token_end": chunk.token_end,
                "token_count": chunk.token_count,
                "source_url": chunk.source_url,
                "answer_status": answer_statuses[chunk.document_id],
                "embedding_model": self.embedding_service.model,
                "embedding_context_tokens": self.embedding_service.context_tokens,
            }
            if chunk.source_page_id is not None:
                metadata["page_id"] = chunk.source_page_id
            records.append(
                VectorRecord(
                    record_id=chunk.chunk_id,
                    document=chunk.text,
                    metadata=metadata,
                )
            )

        stored = vector_store.stored_records_for_page(page.name) if reuse_existing else None
        pending = records if stored is None else [
            record for record in records if stored.get(record.record_id) != record
        ]
        status_updates = []
        if stored is not None:
            to_embed = []
            for record in pending:
                previous = stored.get(record.record_id)
                if (
                    previous is not None
                    and previous.document == record.document
                    and {**previous.metadata, "answer_status": record.metadata["answer_status"]}
                    == record.metadata
                ):
                    status_updates.append(record)
                else:
                    to_embed.append(record)
            pending = to_embed
        for start in range(0, len(status_updates), EMBEDDING_BATCH_SIZE):
            vector_store.update_answer_statuses(status_updates[start : start + EMBEDDING_BATCH_SIZE])
        for start in range(0, len(pending), EMBEDDING_BATCH_SIZE):
            batch = pending[start : start + EMBEDDING_BATCH_SIZE]
            embeddings = self.embedding_service.embed(
                [record.document for record in batch]
            )
            vector_store.upsert(batch, embeddings)

        current_ids = {record.record_id for record in records}
        stored_ids = vector_store.stored_ids_for_page(page.name) if stored is None else stored
        stale_ids = [stored_id for stored_id in stored_ids if stored_id not in current_ids]
        vector_store.delete(stale_ids)

        chunked_document_ids = {chunk.document_id for chunk in chunks}
        return EmbeddingSummary(
            page_id=page.page_id,
            page=page.name,
            chunk_config_id=config.id,
            collection_name=config.collection_name,
            chunks_jsonl=f"output/{page.name}/chunks/{config.id}.jsonl",
            embedded_count=len(pending),
            reused_count=len(records) - len(pending),
            skipped_count=sum(
                str(document["document_id"]) not in chunked_document_ids
                for document in documents
            ),
        )

    def search(
        self,
        query: str,
        chunk_config_id: str,
        *,
        top_k: int = TOP_RESULTS,
    ) -> list[dict[str, Any]]:
        if not 1 <= top_k <= 20:
            raise ValueError("A top k értékének 1 és 20 közé kell esnie.")
        query_text = query.strip()
        if not query_text:
            raise ValueError("A keresési szöveg nem lehet üres.")

        config = self.chunk_config_registry.get(chunk_config_id)
        query_embedding = self.embedding_service.embed([query_text])[0]
        results = self.vector_store_for(config).search(
            query_embedding,
            n_results=top_k,
        )
        hits: list[dict[str, Any]] = []
        for rank, result in enumerate(results, start=1):
            metadata = result.metadata
            hits.append(
                {
                    "rank": rank,
                    "page_id": metadata.get("page_id"),
                    "page": metadata.get("page", ""),
                    "document_id": metadata.get("document_id", ""),
                    "document_index": metadata.get("document_index", 0),
                    "chunk_id": metadata.get("chunk_id", ""),
                    "chunk_config_id": metadata.get("chunk_config_id", config.id),
                    "chunk_index": metadata.get("chunk_index", 0),
                    "token_count": metadata.get("token_count", 0),
                    "text": result.document,
                    "source_url": metadata.get("source_url", ""),
                    "distance": result.distance,
                }
            )
        return hits

    def vector_store_for(self, config: ChunkConfig) -> ChromaRepository:
        if config.id not in self.vector_stores:
            self.vector_stores[config.id] = ChromaRepository(
                collection_name=config.collection_name
            )
        return self.vector_stores[config.id]
