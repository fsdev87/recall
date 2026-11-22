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
    commitments,
    conflicts,
    corrections,
    entries,
    facts,
    inbox,
    people,
    privacy,
    suggestions,
)

logs.configure()


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings().upload_dir.mkdir(parents=True, exist_ok=True)
    yield


app = FastAPI(title="Recall API", version="0.2.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
    allow_headers=["*"],
)
for module in (entries, facts, ask, corrections, people, commitments, conflicts, suggestions, anchors, inbox, privacy):
    app.include_router(module.router)


@app.exception_handler(Refused)
async def refused(_, error: Refused) -> JSONResponse:
    return JSONResponse({"detail": error.message}, status_code=error.status)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
