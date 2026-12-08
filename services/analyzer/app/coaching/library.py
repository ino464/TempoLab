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


LIBRARY_DIR = Path(__file__).resolve().parents[2] / "data" / "library"


@cache
def load_library(library_dir: Path = LIBRARY_DIR) -> tuple[Passage, ...]:
    """Hand-written passages plus every ingested book (data/library/*.jsonl)."""
    passages = list(load_passages())
    for path in sorted(library_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                passages.append(Passage.model_validate_json(line))
    ids = [passage.id for passage in passages]
    if len(ids) != len(set(ids)):
        raise ValueError("the passage library has duplicate IDs")
    return tuple(passages)
