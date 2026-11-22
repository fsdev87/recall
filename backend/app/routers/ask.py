import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.schemas import AskIn, AskOut
from app.services import agent

router = APIRouter(tags=["ask"])
log = logging.getLogger("recall.ask")


@router.post("/ask", response_model=AskOut)
def ask(body: AskIn, db: Annotated[Session, Depends(get_db)]):
    settings = get_settings()
    if not settings.gemini_api_key:
        raise HTTPException(503, "GEMINI_API_KEY is not configured")
    try:
        return agent.answer_question(db, settings.demo_user_id, body.text, body.mode)
    except Exception as error:
        log.exception("ask failed")
        raise HTTPException(502, "Could not answer right now. Please try again.") from error
