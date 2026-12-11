"""FastAPI dependencies for structured document extraction."""

from functools import lru_cache
import os

from paperpilot.extractor import StructuredExtractor
from paperpilot.ollama_extractor import (
    OllamaStructuredExtractor,
)


@lru_cache(maxsize=1)
def get_structured_extractor() -> StructuredExtractor:
    """Return the shared structured extractor."""
    return OllamaStructuredExtractor(
        model_name=os.getenv("PAPERPILOT_CHAT_MODEL", "qwen2.5:7b"),
        base_url=os.getenv("PAPERPILOT_OLLAMA_URL", "http://localhost:11434"),
    )