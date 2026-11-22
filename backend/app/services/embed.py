import math
from functools import lru_cache
from typing import Protocol

from google.genai import types

from app.config import get_settings
from app.models import EMBEDDING_DIM
from app.services import cache, llm, retry
from app.services.calls import record_call


class Embedder(Protocol):
    def embed_document(self, text: str, entry_id: int | None = None) -> list[float]: ...

    def embed_query(self, text: str) -> list[float]: ...


class GeminiEmbedder:
    def __init__(self, model: str):
        self.model = model
        # gemini-embedding-2 takes the task as a text prefix; older models take task_type.
        self.uses_prefix = model.startswith("gemini-embedding-2")

    def _embed(self, text: str, task: str, entry_id: int | None = None) -> list[float]:
        config = types.EmbedContentConfig(
            output_dimensionality=EMBEDDING_DIM,
            task_type=None if self.uses_prefix else task,
        )
        with record_call("embed", model=self.model, entry_id=entry_id) as stats:
            key = cache.key_of("embed", self.model, text, EMBEDDING_DIM, task)
            if saved := cache.read(key):
                vector = saved["vector"]
                stats.tokens_in, stats.latency_ms, stats.cached = saved["tokens_in"], saved["latency_ms"], True
            else:
                response, stats.latency_ms = retry.with_backoff(
                    lambda: llm.gemini().models.embed_content(model=self.model, contents=text, config=config)
                )
                if response.usage_metadata:
                    stats.tokens_in = response.usage_metadata.prompt_token_count
                vector = response.embeddings[0].values
                cache.write(key, {"vector": vector, "tokens_in": stats.tokens_in, "latency_ms": stats.latency_ms})
            if len(vector) != EMBEDDING_DIM:
                raise ValueError(f"expected {EMBEDDING_DIM} dimensions, got {len(vector)}")
        norm = math.sqrt(sum(v * v for v in vector)) or 1.0
        return [v / norm for v in vector]

    def embed_document(self, text: str, entry_id: int | None = None) -> list[float]:
        if self.uses_prefix:
            text = f"title: none | text: {text}"
        return self._embed(text, "RETRIEVAL_DOCUMENT", entry_id)

    def embed_query(self, text: str) -> list[float]:
        if self.uses_prefix:
            text = f"task: search result | query: {text}"
        return self._embed(text, "RETRIEVAL_QUERY")


@lru_cache
def get_embedder() -> Embedder:
    """The one place to change to swap providers."""
    return GeminiEmbedder(get_settings().embedding_model)
