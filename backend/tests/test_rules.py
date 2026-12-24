"""Guards for the route list and the calendar rule."""

import ast
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app

BACKEND = Path(__file__).resolve().parents[1]
EXPECTED_ROUTES = {
    ("GET", "/anchors"),
    ("PUT", "/anchors/{}"),
    ("POST", "/ask"),
    ("POST", "/auth/login"),
    ("GET", "/auth/me"),
    ("PUT", "/auth/me/settings"),
    ("POST", "/auth/signup"),
    ("GET", "/commitments"),
    ("POST", "/commitments/{}/done"),
    ("GET", "/conflicts"),
    ("POST", "/conflicts/{}/resolve"),
    ("POST", "/corrections/{}/apply"),
    ("POST", "/corrections/{}/dismiss"),
    ("GET", "/dashboard"),
    ("GET", "/entries"),
    ("POST", "/entries/screenshot"),
    ("POST", "/entries/text"),
    ("POST", "/entries/voice"),
    ("DELETE", "/entries/{}"),
    ("GET", "/entries/{}"),
    ("PATCH", "/entries/{}"),
    ("GET", "/entries/{}/audio"),
    ("POST", "/entries/{}/commit"),
    ("GET", "/entries/{}/image"),
    ("POST", "/entries/{}/mentions/{}/hint"),
    ("POST", "/entries/{}/retry"),
    ("GET", "/entries/{}/review"),
    ("GET", "/export"),
    ("PATCH", "/facts/{}/{}"),
    ("GET", "/facts/{}/{}/history"),
    ("GET", "/health"),
    ("GET", "/inbox"),
    ("POST", "/jobs/reminders"),
    ("POST", "/jobs/weekly-reflections"),
    ("DELETE", "/me/data"),
    ("GET", "/notifications"),
    ("POST", "/notifications/read-all"),
    ("POST", "/notifications/{}/read"),
    ("GET", "/people"),
    ("GET", "/people/{}"),
    ("PATCH", "/people/{}"),
    ("POST", "/people/{}/merge"),
    ("POST", "/people/{}/split"),
    ("GET", "/reflections"),
    ("POST", "/reflections"),
    ("POST", "/reflections/{}/email"),
    ("GET", "/suggestions"),
    ("POST", "/suggestions/{}/approve"),
    ("POST", "/suggestions/{}/dismiss"),
}


def test_routes_are_exactly_the_expected_ones():
    actual = {
        (method.upper(), re.sub(r"\{[^}]+\}", "{}", path))
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    assert actual == EXPECTED_ROUTES


def test_no_endpoint_is_a_stub():
    sources = [path.read_text(encoding="utf-8") for path in (BACKEND / "app" / "routers").glob("*.py")]
    assert not [source[:40] for source in sources if "raise not_built" in source]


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
