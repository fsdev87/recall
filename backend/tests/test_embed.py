from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from app.models import EMBEDDING_DIM, Entry
from app.services import embed


@pytest.fixture
def fake_api(monkeypatch):
    @contextmanager
    def no_log(*args, **kwargs):
        yield SimpleNamespace(tokens_in=None, latency_ms=None)

    monkeypatch.setattr(embed, "record_call", no_log)
    requests = []

    def returns(size: int):
        def embed_content(**request):
            requests.append(request)
            return SimpleNamespace(usage_metadata=None, embeddings=[SimpleNamespace(values=[2.0] * size)])

        client = SimpleNamespace(models=SimpleNamespace(embed_content=embed_content))
        monkeypatch.setattr(embed.llm, "gemini", lambda: client)
        return requests

    return returns


def test_requests_the_size_of_the_vector_column(fake_api):
    requests = fake_api(768)
    vector = embed.GeminiEmbedder("gemini-embedding-2").embed_document("hello")
    assert requests[0]["config"].output_dimensionality == EMBEDDING_DIM == Entry.__table__.c.embedding.type.dim == 768
    assert sum(v * v for v in vector) == pytest.approx(1.0)


def test_rejects_any_other_size(fake_api):
    fake_api(3072)
    with pytest.raises(ValueError, match="768"):
        embed.GeminiEmbedder("gemini-embedding-2").embed_query("hello")
