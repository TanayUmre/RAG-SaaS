import os
from collections.abc import Iterator
from math import hypot, isfinite
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError
from httpx import HTTPError
from httpx2 import HTTPError as SDKHTTPError

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSIONS = 768
EMBEDDING_BYTE_BUDGET = 1800


class EmbeddingInputTooLarge(ValueError):
    pass

class MissingGeminiKey(RuntimeError):
    pass


GEMINI_ERRORS = (MissingGeminiKey, APIError, HTTPError, SDKHTTPError, ValueError)


def can_use_keyword_fallback(error: Exception) -> bool:
    if isinstance(error, (MissingGeminiKey, HTTPError, SDKHTTPError, EmbeddingInputTooLarge)):
        return True
    if isinstance(error, APIError):
        code = error.code or 0
        return code in {401, 403, 408, 429} or code >= 500
    return False


def split_for_embedding(text: str) -> Iterator[str]:
    while len(text.encode("utf-8")) > EMBEDDING_BYTE_BUDGET:
        prefix = text.encode("utf-8")[:EMBEDDING_BYTE_BUDGET].decode("utf-8", errors="ignore")
        boundary = prefix.rfind(" ")
        end = boundary if boundary > len(prefix) // 2 else len(prefix)
        yield text[:end]
        text = text[end:].lstrip()
    if text:
        yield text

def gemini_client() -> genai.Client:
    load_dotenv(PROJECT_ROOT / ".env")
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise MissingGeminiKey("Set GEMINI_API_KEY in the project root .env file.")
    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=25_000, retry_options=types.HttpRetryOptions(attempts=1)),
    )

def embed_texts(
    client: genai.Client,
    texts: list[str],
    task: Literal["RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"],
) -> Iterator[list[float]]:
    batch_size = 32
    if any(len(text.encode("utf-8")) > EMBEDDING_BYTE_BUDGET for text in texts):
        raise EmbeddingInputTooLarge("Text exceeds the embedding input budget.")
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        result = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=[types.Content(parts=[types.Part(text=text)]) for text in batch],
            config={"task_type": task, "output_dimensionality": EMBEDDING_DIMENSIONS},
        )
        embeddings = result.embeddings or []
        if len(embeddings) != len(batch):
            raise ValueError("Gemini returned the wrong number of embeddings.")
        for embedding in embeddings:
            values = embedding.values or []
            length = hypot(*values)
            if len(values) != EMBEDDING_DIMENSIONS or not isfinite(length) or length == 0:
                raise ValueError("Gemini returned an invalid embedding.")
            yield [value / length for value in values]
