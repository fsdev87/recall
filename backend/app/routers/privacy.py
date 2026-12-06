from fastapi import APIRouter, Response

from app.deps import DB, UserId
from app.services import privacy

router = APIRouter(tags=["privacy"])


@router.get("/export")
def export_data(db: DB, user_id: UserId) -> dict:
    return privacy.export(db, user_id)


@router.delete("/me/data", status_code=204)
def delete_my_data(db: DB, user_id: UserId):
    files = privacy.delete_everything(db, user_id)
    db.commit()
    privacy.remove_files(files, db)  # outside the database, so only once the delete has committed
    return Response(status_code=204)
