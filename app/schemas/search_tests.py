"""The manually maintained search test set."""

from pydantic import BaseModel, Field, model_validator


class SourceDocument(BaseModel):
    document_id: str = Field(pattern=r"^complaint:levelek(?:[1-9]\d*)?:\d{4,}$")


class SearchTestCase(BaseModel):
    id: str = Field(min_length=1)
    topic: str
    question: str = Field(min_length=1)
    expected_answer_points: list[str]
    reference_answer: str
    source_documents: list[SourceDocument] = Field(min_length=1)


class SearchTestSet(BaseModel):
    schema_version: int
    language: str
    purpose: str
    cases: list[SearchTestCase] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_ids(self) -> "SearchTestSet":
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("A tesztkérdések azonosítói nem lehetnek azonosak.")
        return self
