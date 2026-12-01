"""ChromaDB persistence for embedded text records."""

from dataclasses import dataclass
from typing import Any

import chromadb

from app.core.config import CHROMA_HOST, CHROMA_PORT
from app.models.source_page import SourcePage
from app.services.semantic_backend import SemanticBackendError


MetadataValue = str | int | float | bool


@dataclass(frozen=True)
class VectorRecord:
    record_id: str
    document: str
    metadata: dict[str, MetadataValue]


@dataclass(frozen=True)
class VectorSearchResult:
    document: str
    metadata: dict[str, Any]
    distance: float


class ChromaRepository:
    def __init__(
        self,
        collection_name: str,
        collection: Any | None = None,
        chroma_client: Any | None = None,
    ) -> None:
        if collection is None:
            try:
                client = chroma_client or chromadb.HttpClient(
                    host=CHROMA_HOST,
                    port=CHROMA_PORT,
                )
                collection = client.get_or_create_collection(
                    name=collection_name,
                    metadata={"hnsw:space": "cosine"},
                )
            except Exception as error:
                raise SemanticBackendError(f"A ChromaDB kapcsolat nem hozható létre: {error}") from error
        self.collection = collection

    def upsert(self, records: list[VectorRecord], embeddings: list[list[float]]) -> None:
        if not records:
            return
        if len(records) != len(embeddings):
            raise ValueError("A rekordok és embeddingek száma nem egyezik.")

        try:
            self.collection.upsert(
                ids=[record.record_id for record in records],
                embeddings=embeddings,
                documents=[record.document for record in records],
                metadatas=[record.metadata for record in records],
            )
        except Exception as error:
            raise SemanticBackendError(f"A ChromaDB írás sikertelen: {error}") from error

    def stored_ids_for_page(self, page: str) -> list[str]:
        try:
            stored = self.collection.get(where={"page": page})
        except Exception as error:
            raise SemanticBackendError(f"A ChromaDB olvasás sikertelen: {error}") from error
        return list(stored.get("ids", []))

    def stored_pages(self) -> set[SourcePage]:
        try:
            metadata_rows = self.collection.get(include=["metadatas"])["metadatas"] or []
        except Exception as error:
            raise SemanticBackendError(f"A ChromaDB oldalak nem olvashatók: {error}") from error
        pages = set()
        for metadata in metadata_rows:
            name = (metadata or {}).get("page")
            if isinstance(name, str) and (page := SourcePage.from_name(name)) is not None:
                pages.add(page)
        return pages

    def stored_answer_statuses(self) -> dict[str, str | None]:
        try:
            stored = self.collection.get(include=["metadatas"])
            return {
                record_id: (metadata or {}).get("answer_status")
                for record_id, metadata in zip(stored["ids"], stored["metadatas"] or [], strict=True)
            }
        except Exception as error:
            raise SemanticBackendError(f"A ChromaDB válaszstátuszok nem olvashatók: {error}") from error

    def update_answer_statuses(self, records: list[VectorRecord]) -> None:
        if not records:
            return
        try:
            self.collection.update(
                ids=[record.record_id for record in records],
                metadatas=[{"answer_status": record.metadata["answer_status"]} for record in records],
            )
        except Exception as error:
            raise SemanticBackendError(f"A ChromaDB válaszstátuszok nem frissíthetők: {error}") from error

    def stored_records_for_page(self, page: str) -> dict[str, VectorRecord]:
        try:
            stored = self.collection.get(
                where={"page": page},
                include=["documents", "metadatas"],
            )
            return {
                record_id: VectorRecord(record_id, document or "", metadata or {})
                for record_id, document, metadata in zip(
                    stored["ids"], stored["documents"] or [], stored["metadatas"] or [],
                    strict=True,
                )
            }
        except Exception as error:
            raise SemanticBackendError(f"A ChromaDB olvasás sikertelen: {error}") from error

    def delete(self, record_ids: list[str]) -> None:
        if not record_ids:
            return
        try:
            self.collection.delete(ids=record_ids)
        except Exception as error:
            raise SemanticBackendError(
                f"A ChromaDB törlés sikertelen: {error}"
            ) from error

    def search(
        self, query_embedding: list[float], *, n_results: int, answered_only: bool = False,
    ) -> list[VectorSearchResult]:
        filters = {"where": {"answer_status": "answered"}} if answered_only else {}
        try:
            result = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=n_results,
                include=["documents", "metadatas", "distances"],
                **filters,
            )
        except Exception as error:
            raise SemanticBackendError(f"A ChromaDB keresés sikertelen: {error}") from error

        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        return [
            VectorSearchResult(
                document=document or "",
                metadata=metadata or {},
                distance=float(distance),
            )
            for document, metadata, distance in zip(
                documents,
                metadatas,
                distances,
            )
        ]
