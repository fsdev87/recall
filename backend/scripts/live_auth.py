"""Signing the live scripts in as the presentation user when the deployed API has accounts on (D89).

DEMO_EMAIL and DEMO_PASSWORD come from the environment, .env or deploy.env and are never printed.
"""

import os
from pathlib import Path

import httpx
from dotenv import dotenv_values

from app.services import auth

ROOT = Path(__file__).resolve().parents[2]


def demo_login() -> tuple[str | None, str | None]:
    found = {**dotenv_values(ROOT / "deploy.env"), **dotenv_values(ROOT / ".env"),
             **dotenv_values(ROOT / "backend" / ".env"), **os.environ}
    email = auth.normalise_email(found["DEMO_EMAIL"]) if found.get("DEMO_EMAIL") else None
    return email, found.get("DEMO_PASSWORD") or None


def sign_in(client: httpx.Client) -> str | None:
    """Add the demo user's token to the client. Returns why it could not, or None when it is ready."""
    if client.get("/auth/me").status_code != 401:
        return None  # accounts are off: the API serves DEMO_USER_ID to everyone
    email, password = demo_login()
    if not (email and password):
        return "the API has accounts on: set DEMO_EMAIL and DEMO_PASSWORD in .env, then run demo_reset.py"
    response = client.post("/auth/login", json={"email": email, "password": password})
    if response.status_code != 200:
        return f"signing in as the demo user failed ({response.status_code})"
    client.headers["Authorization"] = f"Bearer {response.json()['token']}"
    return None
