import math
import threading
from collections import OrderedDict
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
    QUERY_CACHE = 512  # questions repeat ("when did I last see Ali?"), entries do not

    def __init__(self, model: str):
        self.model = model
        self._queries: OrderedDict[str, list[float]] = OrderedDict()
        self._lock = threading.Lock()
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
                try:
                    response, stats.latency_ms = retry.with_backoff(
                        lambda: llm.before_request(self.model)
                        or llm.gemini().models.embed_content(model=self.model, contents=text, config=config)
                    )
                except retry.QuotaExhausted as error:
                    error.model = getattr(error, "model", None) or self.model
                    raise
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
        """Remembered in memory, so asking the same thing again skips a provider call."""
        with self._lock:
            if (vector := self._queries.get(text)) is not None:
                self._queries.move_to_end(text)
                return vector
        prefixed = f"task: search result | query: {text}" if self.uses_prefix else text
        vector = self._embed(prefixed, "RETRIEVAL_QUERY")
        with self._lock:
            self._queries[text] = vector
            while len(self._queries) > self.QUERY_CACHE:
                self._queries.popitem(last=False)
        return vector


@lru_cache
def get_embedder() -> Embedder:
    """The one place to change to swap providers."""
    return GeminiEmbedder(get_settings().embedding_model)
