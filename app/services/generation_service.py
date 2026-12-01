"""Budget and run structured Ollama chat requests."""

import json
from dataclasses import dataclass
from typing import Any, TypeVar

import ollama
from pydantic import BaseModel

from app.core.config import (
    OLLAMA_BASE_URL,
    RAG_ANSWER_TOKENS,
    RAG_CONTEXT_SAFETY_TOKENS,
    RAG_CONTEXT_TOKENS,
    RAG_GENERATION_MODEL,
    RAG_OLLAMA_TIMEOUT_SECONDS,
    RAG_REWRITE_TOKENS,
    RAG_TOKENIZER_MODEL,
    RAG_TOKENIZER_REVISION,
)
from app.services.semantic_backend import SemanticBackendError
from app.services.tokenizer_service import TokenizerService


ResponseModel = TypeVar("ResponseModel", bound=BaseModel)


@dataclass(frozen=True)
class GenerationSettings:
    model: str = RAG_GENERATION_MODEL
    tokenizer_model: str = RAG_TOKENIZER_MODEL
    tokenizer_revision: str = RAG_TOKENIZER_REVISION
    context_tokens: int = RAG_CONTEXT_TOKENS
    answer_tokens: int = RAG_ANSWER_TOKENS
    rewrite_tokens: int = RAG_REWRITE_TOKENS
    safety_tokens: int = RAG_CONTEXT_SAFETY_TOKENS

    def __post_init__(self) -> None:
        if (
            min(self.answer_tokens, self.rewrite_tokens, self.safety_tokens) < 1
            or self.context_tokens <= self.safety_tokens + max(self.answer_tokens, self.rewrite_tokens)
        ):
            raise ValueError("A generálási kontextus és a kimeneti tokenkeretek érvénytelenek.")


@dataclass(frozen=True)
class GenerationMetrics:
    model: str
    estimated_input_tokens: int
    max_output_tokens: int
    prompt_eval_count: int | None
    eval_count: int | None
    total_duration_ns: int | None
    load_duration_ns: int | None
    tokenizer_model: str
    tokenizer_revision: str
    input_budget_tokens: int
    safety_tokens: int
    prompt_token_delta: int | None


@dataclass(frozen=True)
class GenerationCall:
    model: str
    messages: list[dict[str, str]]
    options: dict[str, int]
    metrics: GenerationMetrics
    response: str
    output_schema: dict
    think: bool


class GenerationService:
    def __init__(
        self,
        settings: GenerationSettings | None = None,
        *,
        ollama_client: Any | None = None,
        tokenizer: TokenizerService | None = None,
    ) -> None:
        self.settings = settings or GenerationSettings()
        self.client = ollama_client or ollama.Client(host=OLLAMA_BASE_URL, timeout=RAG_OLLAMA_TIMEOUT_SECONDS)
        self.tokenizer = tokenizer or TokenizerService(
            self.settings.tokenizer_model, self.settings.tokenizer_revision
        )

    def estimate_input(self, system: str, payload: dict) -> int:
        return self._input_size(system, json.dumps(payload, ensure_ascii=False))

    def input_budget(self, max_output_tokens: int) -> int:
        if max_output_tokens < 1 or max_output_tokens + self.settings.safety_tokens >= self.settings.context_tokens:
            raise ValueError("A kimeneti tokenkeret nem fér el a generálási kontextusban.")
        return self.settings.context_tokens - self.settings.safety_tokens - max_output_tokens

    def generate(
        self,
        system: str,
        payload: dict,
        schema: type[ResponseModel],
        *,
        max_output_tokens: int,
    ) -> tuple[ResponseModel, GenerationCall]:
        user_text = json.dumps(payload, ensure_ascii=False)
        input_tokens = self._input_size(system, user_text)
        if input_tokens > self.input_budget(max_output_tokens):
            raise ValueError("A kérdés nem fér el a generálási kontextuskeretben.")
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user_text}]
        options = {"num_ctx": self.settings.context_tokens, "num_predict": max_output_tokens, "temperature": 0}
        output_schema = schema.model_json_schema()
        try:
            response = self.client.chat(
                model=self.settings.model,
                messages=messages,
                format=output_schema,
                options=options,
                think=False,
                stream=False,
            )
            if response.done_reason == "length":
                raise ValueError("Elfogyott a kimeneti tokenkeret.")
            if (response.prompt_eval_count or 0) + max_output_tokens > self.settings.context_tokens:
                raise ValueError("A tényleges modellbemenet meghaladta a kontextuskeretet.")
            response_text = response.message.content or ""
            result = schema.model_validate_json(response_text)
        except Exception as error:
            raise SemanticBackendError(f"Az Ollama-generálás sikertelen ({error}).") from error
        metrics = GenerationMetrics(
            model=response.model or self.settings.model,
            estimated_input_tokens=input_tokens,
            max_output_tokens=max_output_tokens,
            prompt_eval_count=response.prompt_eval_count,
            eval_count=response.eval_count,
            total_duration_ns=response.total_duration,
            load_duration_ns=response.load_duration,
            tokenizer_model=self.settings.tokenizer_model,
            tokenizer_revision=self.settings.tokenizer_revision,
            input_budget_tokens=self.input_budget(max_output_tokens),
            safety_tokens=self.settings.safety_tokens,
            prompt_token_delta=(
                response.prompt_eval_count - input_tokens
                if response.prompt_eval_count is not None else None
            ),
        )
        return result, GenerationCall(
            self.settings.model, messages, options, metrics, response_text, output_schema, False,
        )

    def _input_size(self, system: str, user_text: str) -> int:
        # The safety budget covers the Ollama model's chat template and special tokens.
        return len(self.tokenizer.encode(system).token_ids) + len(self.tokenizer.encode(user_text).token_ids)
