"""Container entry point: optionally migrate, then serve."""

import logging
import os

import uvicorn
from alembic import command
from alembic.config import Config

from app import logs
from app.config import BACKEND_DIR

log = logging.getLogger("recall.start")


def migrations_enabled() -> bool:
    """Only the word "true" turns migrations on."""
    return os.environ.get("RUN_MIGRATIONS", "").strip().lower() == "true"


def migrate() -> None:
    config = Config()  # no ini file, so Alembic leaves the redacting log handler alone
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(config, "head")  # upgrade only


def main() -> None:
    logs.configure()
    if migrations_enabled():
        try:
            migrate()
        except Exception:
            log.exception("migrations failed, not starting")
            raise SystemExit(1) from None
    port = int(os.environ.get("PORT", "8000"))
    # log_config=None keeps uvicorn's own tracebacks on the redacting handler.
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, log_config=None)


if __name__ == "__main__":
    main()
