"""Disk cache of provider results, switched on only by evaluation runs, so a rerun does not re-spend quota."""

import hashlib
import json
import os

from fastapi.encoders import jsonable_encoder

from app.config import get_settings


def key_of(*parts) -> str:
    encoded = json.dumps(
        jsonable_encoder(parts, custom_encoder={bytes: lambda value: hashlib.sha256(value).hexdigest()}),
        sort_keys=True,
    )
    return hashlib.sha256(encoded.encode()).hexdigest()


def read(key: str) -> dict | None:
    if not (folder := get_settings().llm_cache_dir):
        return None
    path = folder / key[:2] / f"{key}.json"
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write(key: str, value: dict) -> None:
    if not (folder := get_settings().llm_cache_dir):
        return
    path = folder / key[:2] / f"{key}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(f".{os.getpid()}.tmp")
    partial.write_text(json.dumps(value), encoding="utf-8")
    os.replace(partial, path)
