"""Which facts deserve a calendar suggestion (SPEC 6.9). Never calls the calendar (R3)."""

from app.models import Commitment, Event, ImportantDate, ScreenshotItem

EVENT_CATEGORIES = ("event_poster", "invitation", "ticket")


def qualifies(fact) -> bool:
    """Never tentative events, wishes or unresolved dates. The caller checks that the fact is kept."""
    if isinstance(fact, Event):
        return fact.modality == "planned" and fact.event_date is not None
    if isinstance(fact, Commitment):
        return fact.state == "open" and fact.due_date is not None
    if isinstance(fact, ImportantDate):
        return bool(fact.month and fact.day)
    if isinstance(fact, ScreenshotItem):
        return fact.category in EVENT_CATEGORIES and fact.event_date is not None
    return False
