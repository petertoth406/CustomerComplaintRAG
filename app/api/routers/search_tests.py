"""Read test questions and canonical source conversations without model calls."""

from pathlib import Path
import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from app.models.source_page import SourcePage
from app.repositories.file_repository import FileRepository
from app.schemas.canonical_document import CanonicalDocumentRecord
from app.schemas.search_tests import SearchTestSet


router = APIRouter(prefix="/search-tests", tags=["search-tests"])
TEST_SET_PATH = Path(__file__).resolve().parents[3] / "testset" / "cases.json"


def get_repository() -> FileRepository:
    return FileRepository()


@router.get("/cases", response_model=SearchTestSet)
def get_cases() -> SearchTestSet:
    try:
        return SearchTestSet.model_validate_json(TEST_SET_PATH.read_text(encoding="utf-8-sig"))
    except FileNotFoundError as error:
        raise HTTPException(404, "A testset/cases.json fájl nem található.") from error
    except (OSError, ValueError) as error:
        raise HTTPException(422, "A testset/cases.json fájl nem olvasható vagy hibás.") from error


@router.get("/documents/{document_id}", response_model=CanonicalDocumentRecord)
def get_document(
    document_id: str,
    repository: Annotated[FileRepository, Depends(get_repository)],
) -> CanonicalDocumentRecord:
    match = re.fullmatch(r"complaint:(levelek(?:[1-9]\d*)?):\d{4,}", document_id)
    if match is None:
        raise HTTPException(422, "Érvénytelen dokumentumazonosító.")
    page = SourcePage.from_name(match[1])
    try:
        documents = repository.load_document_records(page)
    except FileNotFoundError as error:
        raise HTTPException(404, "A forrás nem található az aktuális korpuszban.") from error
    except (OSError, ValueError) as error:
        raise HTTPException(422, "A forrás nem olvasható vagy hibás.") from error
    for document in documents:
        if document.document_id == document_id:
            return document
    raise HTTPException(404, "A forrás nem található az aktuális korpuszban.")
