"""Configuration for the current file-based backend."""

import os
from pathlib import Path
from typing import Literal


BASE_URL = "https://fogyasztovedelem.hu/Varia_x"
OUTPUT_DIR = Path(
    os.getenv("OUTPUT_DIR", Path(__file__).resolve().parents[2] / "output")
)
CHAT_DB_PATH = Path(os.getenv("CHAT_DB_PATH", OUTPUT_DIR / "chat.sqlite3"))
CHAT_CHUNK_CONFIG_ID = "fixed_500_100_v1"
CHUNK_CONFIG_DIR = Path(
    os.getenv(
        "CHUNK_CONFIG_DIR",
        Path(__file__).resolve().parents[2] / "config" / "chunking",
    )
)
DEFAULT_CHUNK_CONFIG_ID = os.getenv(
    "DEFAULT_CHUNK_CONFIG_ID",
    "structural_hr_v1",
)
SOURCE_INSECURE = os.getenv("SOURCE_INSECURE", "false").lower() in {"1", "true", "yes"}
DEV_MODE = os.getenv("DEV_MODE", "false").lower() in {"1", "true", "yes"}
READ_ONLY_CORPUS = os.getenv("READ_ONLY_CORPUS", "false").lower() in {"1", "true", "yes"}


CanonicalDocumentSchemaVersion = Literal["1.0"]
CANONICAL_DOCUMENT_SCHEMA_VERSION: CanonicalDocumentSchemaVersion = "1.0"

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
OLLAMA_EMBEDDING_MODEL = os.getenv(
    "OLLAMA_EMBEDDING_MODEL", "bge-m3"
)
OLLAMA_EMBEDDING_CONTEXT_TOKENS = int(os.getenv("OLLAMA_EMBEDDING_CONTEXT_TOKENS", "8192"))
RAG_GENERATION_MODEL = os.getenv("RAG_GENERATION_MODEL", "qwen3:4b")
RAG_TOKENIZER_MODEL = os.getenv("RAG_TOKENIZER_MODEL", "Qwen/Qwen3-4B")
RAG_TOKENIZER_REVISION = os.getenv(
    "RAG_TOKENIZER_REVISION", "1cfa9a7208912126459214e8b04321603b3df60c"
)
RAG_CONTEXT_TOKENS = int(os.getenv("RAG_CONTEXT_TOKENS", "8192"))
RAG_ANSWER_TOKENS = int(os.getenv("RAG_ANSWER_TOKENS", "512"))
RAG_REWRITE_TOKENS = int(os.getenv("RAG_REWRITE_TOKENS", "128"))
RAG_CONTEXT_SAFETY_TOKENS = int(os.getenv("RAG_CONTEXT_SAFETY_TOKENS", "256"))
RAG_OLLAMA_TIMEOUT_SECONDS = float(os.getenv("RAG_OLLAMA_TIMEOUT_SECONDS", "360"))
RAG_MAX_DISTANCE = float(os.getenv("RAG_MAX_DISTANCE", "0.50"))

CHROMA_HOST = os.getenv("CHROMA_HOST", "127.0.0.1")
CHROMA_PORT = int(os.getenv("CHROMA_PORT", "8001"))
EMBEDDING_BATCH_SIZE = int(os.getenv("EMBEDDING_BATCH_SIZE", "32"))
