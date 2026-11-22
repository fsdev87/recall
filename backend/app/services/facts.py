from sqlalchemy import ColumnElement, and_, select
from sqlalchemy.orm import aliased


def current(model) -> ColumnElement[bool]:
    """SPEC 5: current = confirmed and not superseded. Everything that answers or displays uses this.

    A pending or rejected successor does not hide the confirmed fact it would replace.
    """
    newer = aliased(model)
    replaced = (
        select(newer.id)
        .where(newer.supersedes_id == model.id, newer.status.in_(("confirmed", "superseded")))
        .exists()
    )
    return and_(model.status == "confirmed", ~replaced)
