"""Sign-in (D89): scrypt password hashes and signed bearer tokens (HS256 JWT, standard library only)."""

import base64
import hashlib
import hmac
import json
import re
import secrets
import time
import uuid

from app.config import get_settings

SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD = 8


class BadToken(Exception):
    pass


def normalise_email(email: str) -> str:
    return email.strip().lower()


def valid_email(email: str) -> bool:
    return bool(EMAIL.match(email)) and len(email) <= 254


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    try:
        _, n, r, p, salt, digest = stored.split("$")
        found = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(found.hex(), digest)


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(message: bytes) -> bytes:
    return hmac.new(get_settings().auth_secret.encode(), message, hashlib.sha256).digest()


def make_token(user_id: uuid.UUID, *, days: int | None = None, purpose: str = "session") -> str:
    now = int(time.time())
    lifetime = (days if days is not None else get_settings().auth_token_days) * 86400
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"sub": str(user_id), "iat": now, "exp": now + lifetime, "use": purpose}).encode())
    signature = _b64(_sign(f"{header}.{payload}".encode()))
    return f"{header}.{payload}.{signature}"


def read_token(token: str, *, purpose: str = "session") -> uuid.UUID:
    try:
        header, payload, signature = token.split(".")
        expected = _sign(f"{header}.{payload}".encode())
        if not hmac.compare_digest(expected, _unb64(signature)):
            raise BadToken("bad signature")
        if json.loads(_unb64(header)).get("alg") != "HS256":
            raise BadToken("bad algorithm")
        claims = json.loads(_unb64(payload))
        if claims.get("use", "session") != purpose:
            raise BadToken("wrong purpose")
        if int(claims["exp"]) < time.time():
            raise BadToken("expired")
        return uuid.UUID(claims["sub"])
    except BadToken:
        raise
    except (ValueError, KeyError, TypeError) as error:
        raise BadToken("malformed") from error
