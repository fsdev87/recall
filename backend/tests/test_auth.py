"""Accounts (D89): sign-up, sign-in, tokens, and isolation between users."""

import pytest

from app import models
from app.config import get_settings
from app.routers import auth as auth_router
from app.services import auth


@pytest.fixture
def accounts(monkeypatch):
    monkeypatch.setattr(get_settings(), "auth_secret", "test-secret-not-real")
    auth_router._attempts.clear()
    yield
    auth_router._attempts.clear()


def sign_up(client, email="sara@example.com", password="correct horse", name="Sara"):
    return client.post("/auth/signup", json={"name": name, "email": email, "password": password})


def test_password_hash_round_trip():
    stored = auth.hash_password("correct horse")
    assert stored.startswith("scrypt$") and "correct horse" not in stored
    assert auth.check_password("correct horse", stored)
    assert not auth.check_password("wrong horse", stored)
    assert not auth.check_password("x", None)


def test_token_round_trip_and_tampering(accounts, user_id):
    token = auth.make_token(user_id)
    assert auth.read_token(token) == user_id
    header, payload, signature = token.split(".")
    with pytest.raises(auth.BadToken):
        auth.read_token(f"{header}.{payload}.{signature[:-2]}AA")
    with pytest.raises(auth.BadToken):
        auth.read_token(auth.make_token(user_id, days=-1))
    with pytest.raises(auth.BadToken):
        auth.read_token(auth.make_token(user_id, purpose="unsubscribe"))
    with pytest.raises(auth.BadToken):
        auth.read_token("not-a-token")


def test_without_a_secret_the_api_is_the_demo_user(client):
    assert client.get("/auth/me").json()["id"] == str(get_settings().demo_user_id)
    assert sign_up(client).status_code == 409


def test_sign_up_sign_in_and_me(accounts, client, db):
    created = sign_up(client)
    assert created.status_code == 201
    token = created.json()["token"]
    me = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert me["email"] == "sara@example.com" and me["auth_enabled"] is True
    user = db.get(models.User, auth.read_token(token))
    assert user.password_hash != "correct horse"
    assert db.query(models.UserAnchor).filter_by(user_id=user.id).count() == 4

    signed_in = client.post("/auth/login", json={"email": "  SARA@example.com", "password": "correct horse"})
    assert signed_in.status_code == 200
    assert client.post("/auth/login", json={"email": "sara@example.com", "password": "nope nope"}).status_code == 401
    assert sign_up(client).status_code == 409  # same email again
    assert sign_up(client, email="not-an-email").status_code == 422
    assert sign_up(client, email="b@example.com", password="short").status_code == 422


def test_every_route_needs_a_token(accounts, client):
    assert client.get("/health").status_code == 200
    for path in ("/entries", "/people", "/inbox", "/dashboard", "/auth/me", "/export"):
        response = client.get(path)
        assert response.status_code == 401, path
        assert response.headers["www-authenticate"] == "Bearer"
    assert client.get("/entries", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_users_cannot_see_each_others_entries(accounts, client):
    a = {"Authorization": f"Bearer {sign_up(client, email='a@example.com').json()['token']}"}
    b = {"Authorization": f"Bearer {sign_up(client, email='b@example.com').json()['token']}"}
    from app.services import ingest

    original = ingest.process_entry
    try:
        ingest.process_entry = lambda db, entry: None  # no model calls in this test
        entry = client.post("/entries/text", json={"text": "Met Hamza at the gym"}, headers=a).json()
    finally:
        ingest.process_entry = original
    assert client.get(f"/entries/{entry['id']}", headers=a).status_code == 200
    assert client.get(f"/entries/{entry['id']}", headers=b).status_code == 404
    assert client.get("/entries", headers=b).json() == []
    assert client.delete(f"/entries/{entry['id']}", headers=b).status_code == 404
    # File routes take the token as a query parameter.
    token_a = a["Authorization"].split()[1]
    assert client.get(f"/entries/{entry['id']}/audio?token={token_a}").status_code == 404  # no file, but allowed
    assert client.get(f"/entries/{entry['id']}/audio").status_code == 401


def test_settings_are_saved(accounts, client):
    headers = {"Authorization": f"Bearer {sign_up(client).json()['token']}"}
    saved = client.put("/auth/me/settings", json={"reflection_email": True, "reminder_email": False}, headers=headers)
    assert saved.json()["settings"] == {"reflection_email": True, "reminder_email": False}


def test_sign_in_is_throttled(accounts, client):
    sign_up(client)
    codes = [
        client.post("/auth/login", json={"email": "sara@example.com", "password": "wrong guess"}).status_code
        for _ in range(auth_router.ATTEMPTS_PER_MINUTE + 1)
    ]
    assert codes[-1] == 429
