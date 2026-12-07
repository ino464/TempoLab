"""Loads the teaching passages the coach can cite (the RAG library)."""

import json
from functools import cache
from pathlib import Path

from app.coaching.schemas import Passage

PASSAGES_PATH = Path(__file__).with_name("passages.json")


@cache
def load_passages(path: Path = PASSAGES_PATH) -> tuple[Passage, ...]:
    """Read and validate every passage. Cached, since the file rarely changes."""
    data = json.loads(path.read_text(encoding="utf-8"))
    passages = tuple(Passage.model_validate(item) for item in data)
    ids = [passage.id for passage in passages]
    if len(ids) != len(set(ids)):
        raise ValueError("passages.json has duplicate passage IDs")
    return passages
