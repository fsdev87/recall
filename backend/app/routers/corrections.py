from fastapi import APIRouter

from app.deps import DB, UserId
from app.schemas import CorrectionOut
from app.services import corrections

router = APIRouter(prefix="/corrections", tags=["corrections"])


@router.post("/{correction_id}/apply", response_model=CorrectionOut)
def apply_correction(db: DB, user_id: UserId, correction_id: int):
    row = corrections.apply(db, user_id, correction_id)
    db.commit()
    return row


@router.post("/{correction_id}/dismiss", response_model=CorrectionOut)
def dismiss_correction(db: DB, user_id: UserId, correction_id: int):
    row = corrections.dismiss(db, user_id, correction_id)
    db.commit()
    return row
