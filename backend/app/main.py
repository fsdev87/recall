import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import logs
from app.config import get_settings
from app.errors import Refused
from app.routers import (
    anchors,
    ask,
    auth,
    commitments,
    conflicts,
    corrections,
    entries,
    facts,
    inbox,
    people,
    privacy,
    reflections,
    suggestions,
)

logs.configure()
log = logging.getLogger("recall.main")
WARM_CONNECTIONS = 2


def warm_pool() -> None:
    """Open a couple of database connections before the first request needs them (TLS to the pooler)."""
    from sqlalchemy import text

    from app.db import get_engine

    try:
        engine = get_engine()
        held = [engine.connect() for _ in range(WARM_CONNECTIONS)]
        for connection in held:
            connection.execute(text("select 1"))
        for connection in held:
            connection.close()  # back to the pool, still open
    except Exception as error:  # a cold first request is better than a failed start
        log.warning("could not warm the database pool: %s", type(error).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings().upload_dir.mkdir(parents=True, exist_ok=True)
    if get_settings().database_url:
        threading.Thread(target=warm_pool, name="warm-pool", daemon=True).start()  # never delays /health
    yield


app = FastAPI(title="Recall API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_origin_regex=get_settings().frontend_origin_regex or None,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["*"],
)
for module in (auth, entries, facts, ask, corrections, people, commitments, conflicts, suggestions, anchors, inbox, privacy, reflections):
    app.include_router(module.router)


@app.exception_handler(Refused)
async def refused(_, error: Refused) -> JSONResponse:
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
