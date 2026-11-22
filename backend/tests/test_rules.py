"""Guards for SPEC section 9 and rule R3."""

import ast
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

BACKEND = Path(__file__).resolve().parents[1]
BUILT = {
    ("GET", "/health"),
    ("POST", "/entries/voice"),
    ("POST", "/entries/text"),
    ("GET", "/entries"),
    ("GET", "/entries/{}"),
    ("DELETE", "/entries/{}"),
    ("POST", "/ask"),
    ("GET", "/people"),
    ("GET", "/people/{}"),
    ("PATCH", "/entries/{}"),
    ("GET", "/entries/{}/review"),
    ("POST", "/entries/{}/commit"),
    ("GET", "/entries/{}/audio"),
    ("GET", "/entries/{}/image"),
    ("GET", "/anchors"),
    ("PUT", "/anchors/{}"),
}


def spec_endpoints() -> set[tuple[str, str]]:
    spec = (BACKEND.parent / "SPEC.md").read_text(encoding="utf-8")
    section = spec.split("## 9. API", 1)[1].split("## 10.", 1)[0]
    found = re.findall(r"`(GET|POST|PATCH|PUT|DELETE) (/[^\s`?]*)", section)
    return {(method, re.sub(r"\{[^}]+\}", "{}", path)) for method, path in found}


def test_routes_are_exactly_spec_section_9():
    actual = {
        (method.upper(), re.sub(r"\{[^}]+\}", "{}", path))
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    assert actual == spec_endpoints()


@pytest.mark.parametrize("method, path", sorted(spec_endpoints() - BUILT))
def test_endpoints_not_built_yet_return_501(method, path):
    url = path.replace("/facts/{}/{}", "/facts/event/1").replace("{}", "1")
    response = TestClient(app).request(method, url)
    assert response.status_code == 501
    assert "Not built yet" in response.json()["detail"]


@pytest.mark.parametrize("method", ["PATCH", "PUT", "DELETE"])
def test_cors_allows_every_method_the_api_uses(method):
    headers = {"Origin": "http://localhost:3000", "Access-Control-Request-Method": method}
    assert TestClient(app).options("/anchors/1", headers=headers).status_code == 200


def test_calendar_is_only_reachable_from_the_suggestions_router():
    offenders = []
    for path in (BACKEND / "app").rglob("*.py"):
        name = path.relative_to(BACKEND / "app").as_posix()
        if name in ("routers/suggestions.py", "services/calendar.py"):
            continue
        imported = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported |= {alias.name for alias in node.names}
            elif isinstance(node, ast.ImportFrom):
                imported |= {f"{node.module}.{alias.name}" for alias in node.names}
        if any(i.startswith(("app.services.calendar", "googleapiclient")) for i in imported):
            offenders.append(name)
    assert offenders == []
