"""Request and response contracts for saved conversations."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class TurnRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    after: int = Field(ge=0, description="A kliens által betöltött fordulók száma.")


class RenameConversationRequest(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class SavedTurn(BaseModel):
    number: int
    question: str
    answer: str
    has_details: bool = False


class ConversationSummary(BaseModel):
    id: str
    title: str | None


class Conversation(ConversationSummary):
    turns: list[SavedTurn]
