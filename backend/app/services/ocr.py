"""OCR for the screenshot baseline (SPEC 6.8). Evaluation only: not installed in the deployed image.

Uses the Tesseract program if there is one, otherwise RapidOCR (pip, requirements-dev.txt).
"""

import logging
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path


def engine_name() -> str:
    return "tesseract" if shutil.which("tesseract") else "rapidocr"


@lru_cache
def _rapid():
    try:
        from rapidocr import RapidOCR
    except ImportError as error:
        raise RuntimeError("OCR needs `pip install -r requirements-dev.txt`") from error
    engine = RapidOCR()
    logging.getLogger("RapidOCR").setLevel(logging.ERROR)
    return engine


def read_text(image: Path) -> str:
    if engine_name() == "tesseract":
        done = subprocess.run(
            ["tesseract", str(image), "stdout"], capture_output=True, text=True, encoding="utf-8", timeout=120
        )
        done.check_returncode()
        return done.stdout.strip()
    return "\n".join(_rapid()(str(image)).txts or ()).strip()
