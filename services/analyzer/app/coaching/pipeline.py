"""The coaching pipeline: everything between a coach request and its reply.

Steps, in order:
1. Label the move from the engine's numbers (app.classify).
2. Gather evidence, all picked by code: passages for the position's themes and
   label, master games, and practice puzzles for blunders and mistakes.
3. Ask DeepSeek with the label's preset, verify the reply, retry once.
4. Keep only the passages the note cites. Master games are all shown: they
   were matched by code, so they're evidence whether or not the note names them.

Evidence is optional: if a lookup fails, coaching goes ahead without it.
The HTTP layer (app.main) only checks the request and maps errors.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import chess

from app.classify import MoveLabel, classify
from app.coaching.coach import (
    NOTE_KINDS,
    NoteKind,
    coach_for_label,
    coaching_input_from_analysis,
)
from app.coaching.deepseek import CompleteJSON
from app.coaching.master_games import examples_for
from app.coaching.puzzles import Puzzle, pick
from app.coaching.query import position_themes
from app.coaching.retriever import retrieve
from app.coaching.schemas import (
    CoachingInput,
    CoachingNote,
    GameExample,
    MoveExplanation,
    Passage,
)
from app.coaching.verifier import Issue

logger = logging.getLogger(__name__)

DEFAULT_RATING = 1500


@dataclass
class Evidence:
    passages: list[Passage] = field(default_factory=list)
    games: list[GameExample] = field(default_factory=list)
    puzzles: list[Puzzle] = field(default_factory=list)


@dataclass
class CoachingOutcome:
    label: MoveLabel
    kind: NoteKind
    note: CoachingNote | None
    explanation: MoveExplanation | None
    issues: list[Issue]
    attempts: int
    passages: list[Passage]  # only the cited ones
    games: list[GameExample]  # all found, cited or not
    puzzles: list[Puzzle]


def is_legal_move(move: dict[str, Any]) -> bool:
    try:
        board = chess.Board(move["fen_before"])
        return chess.Move.from_uci(move["move"]) in board.legal_moves
    except ValueError:
        return False


def gather_evidence(
    position: CoachingInput,
    label: MoveLabel,
    recent_ids: Iterable[str] = (),
    player_rating: int | None = None,
    eco: str | None = None,
) -> Evidence:
    """Passages, master games and puzzles for this move. Failures are skipped."""
    recent = list(recent_ids)
    mistake = NOTE_KINDS[label] == "mistake"
    evidence = Evidence()
    try:
        evidence.passages = retrieve(position, recent_ids=recent, label=label)
    except Exception:
        logger.exception("Passage retrieval failed")
    try:
        # Mistakes: masters who found the better move. Otherwise: your move.
        evidence.games = examples_for(
            position,
            recent_ids=recent,
            move=None if mistake else position.move_played,
            eco=eco,
        )
    except Exception:
        logger.exception("Master game lookup failed")
    if mistake:  # puzzles train the theme of a mistake
        try:
            evidence.puzzles = pick(
                position_themes(position),
                rating=player_rating or DEFAULT_RATING,
                recent_ids=recent,
            )
        except Exception:
            logger.exception("Puzzle lookup failed")
    return evidence


def run_coaching(
    move: dict[str, Any],
    complete_json: CompleteJSON,
    recent_ids: Iterable[str] = (),
    player_rating: int | None = None,
    eco: str | None = None,
) -> CoachingOutcome:
    """Coach one MoveAnalysis dict. Raises DeepSeekError if DeepSeek fails."""
    label = classify(move)
    kind = NOTE_KINDS[label]
    position = coaching_input_from_analysis(move)
    evidence = gather_evidence(position, label, recent_ids, player_rating, eco)
    position = position.model_copy(
        update={"passages": evidence.passages, "games": evidence.games}
    )

    result = coach_for_label(position, label, complete_json)
    cited = set(result.note.citations) if result.note else set()
    return CoachingOutcome(
        label=label,
        kind=kind,
        note=result.note if kind == "mistake" else None,
        explanation=result.note if kind == "explanation" else None,
        issues=result.issues,
        attempts=result.attempts,
        passages=[p for p in evidence.passages if p.id in cited],
        games=evidence.games,
        puzzles=evidence.puzzles,
    )
