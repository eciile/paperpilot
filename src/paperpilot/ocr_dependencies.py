"""FastAPI dependencies for PaperPilot OCR engines."""

from functools import lru_cache
import os

from paperpilot.ocr_engine import OcrEngine
from paperpilot.paddle_ocr_engine import PaddleOcrEngine


@lru_cache(maxsize=1)
def get_ocr_engine() -> OcrEngine:
    """Return the shared OCR engine used by the application."""
    language = os.getenv('PAPERPILOT_OCR_LANG', 'en').strip().lower()
    if language not in {'en', 'fr'}:
        raise ValueError('PAPERPILOT_OCR_LANG must be en or fr.')
    return PaddleOcrEngine(language=language)
