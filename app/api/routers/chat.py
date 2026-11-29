"""Conversation history and RAG turns."""

from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import JsonValue

from app.repositories.chat_repository import ChatRepository
from app.schemas.chat import Conversation, ConversationSummary, RenameConversationRequest, SavedTurn, TurnRequest
from app.services.conversation_service import ConversationService, TurnExchange
from app.services.semantic_backend import SemanticBackendError


router = APIRouter(prefix="/chat/conversations", tags=["chat"])


def get_chat_repository() -> ChatRepository:
    return ChatRepository()


Repository = Annotated[ChatRepository, Depends(get_chat_repository)]


@router.get("")
def list_conversations(repository: Repository) -> list[ConversationSummary]:
    return repository.list_conversations()


@router.post("", status_code=status.HTTP_201_CREATED)
def create_conversation(repository: Repository) -> Conversation:
    return repository.create()


@router.get("/{conversation_id}")
def get_conversation(conversation_id: str, repository: Repository) -> Conversation:
    conversation = repository.get(conversation_id)
    if conversation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "A beszélgetés nem található.")
    return conversation


@router.patch("/{conversation_id}")
def rename_conversation(
    conversation_id: str, request: RenameConversationRequest, repository: Repository
) -> ConversationSummary:
    if not repository.rename(conversation_id, request.title):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "A beszélgetés nem található.")
    return ConversationSummary(id=conversation_id, title=request.title)


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(conversation_id: str, repository: Repository) -> None:
    repository.delete(conversation_id)


@router.get("/{conversation_id}/turns/{number}/details")
def get_turn_details(conversation_id: str, number: int, repository: Repository) -> dict[str, JsonValue]:
    details = repository.get_turn_details(conversation_id, number)
    if details is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "A válaszhoz nem találhatók mentett részletek.")
    return details


@router.post("/{conversation_id}/turns")
def send_turn(conversation_id: str, request: TurnRequest, repository: Repository) -> Conversation:
    conversation = get_conversation(conversation_id, repository)
    if request.after == len(conversation.turns):
        history = [TurnExchange(turn.question, turn.answer) for turn in conversation.turns]
        try:
            result = ConversationService().answer(request.question, history)
        except ValueError as error:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(error)) from error
        except SemanticBackendError as error:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error

        # The conversation may have changed or been deleted while Ollama was running.
        details = asdict(result)
        for field in ("question", "answer", "rewrite_input", "answer_input", "rewrite_metrics", "answer_metrics"):
            del details[field]
        repository.append(
            conversation_id,
            SavedTurn(number=request.after + 1, question=request.question, answer=result.answer),
            details,
        )
        conversation = get_conversation(conversation_id, repository)

    if request.after < len(conversation.turns) and conversation.turns[request.after].question == request.question:
        return conversation
    raise HTTPException(status.HTTP_409_CONFLICT, "A beszélgetés időközben megváltozott.")
