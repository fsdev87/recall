import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("origin", ["http://localhost:3000", "https://recall.example"])
def test_cors_allows_configured_origins(origin):
    response = client.get("/health", headers={"Origin": origin})
    assert response.headers["access-control-allow-origin"] == origin


def test_cors_rejects_other_origins():
    response = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_cors_allows_this_projects_vercel_previews_only():
    preview = "https://recall-qgb3zoqi7-mustafa-farazs-projects.vercel.app"
    assert client.get("/health", headers={"Origin": preview}).headers["access-control-allow-origin"] == preview
    for other in ("https://recall-x-someone-else.vercel.app", "https://evil.example/recall-a-mustafa-farazs-projects.vercel.app"):
        assert "access-control-allow-origin" not in client.get("/health", headers={"Origin": other}).headers
