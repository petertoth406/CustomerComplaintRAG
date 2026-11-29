"""Request and response contracts for saved conversations."""

from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.core.config import CHAT_CHUNK_CONFIG_ID
from app.schemas.chunking import ChunkConfig


class TurnRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
    after: int = Field(ge=0, description="A kliens által betöltött fordulók száma.")
    chunk_config_id: str = Field(default=CHAT_CHUNK_CONFIG_ID, min_length=1)


class ChatConfigurations(BaseModel):
    default_chunk_config_id: str
    configurations: list[ChunkConfig]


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
