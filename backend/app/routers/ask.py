import logging

from fastapi import APIRouter, HTTPException

from app.config import get_settings
from app.deps import DB, UserId
from app.schemas import AskIn, AskOut
from app.errors import Refused
from app.services import conversation, retry

router = APIRouter(tags=["ask"])
log = logging.getLogger("recall.ask")


@router.post("/ask", response_model=AskOut)
def ask(body: AskIn, db: DB, user_id: UserId):
    settings = get_settings()
    if not settings.gemini_api_key:
        raise HTTPException(503, "GEMINI_API_KEY is not configured")
    try:
        return conversation.respond(db, user_id, body.text, body.mode)
    except Refused:
        raise
    except retry.QuotaExhausted as error:
        raise HTTPException(503, "The free daily AI quota is used up. Try again tomorrow.") from error
    except Exception as error:
        log.exception("ask failed")
        raise HTTPException(502, "Could not answer right now. Please try again.") from error
