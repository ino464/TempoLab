import logging
from functools import lru_cache
from typing import Annotated

import chess
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.analysis import analyze, mistakes
from app.classify import MoveLabel, classify
from app.coaching.coach import (
    NOTE_KINDS,
    NoteKind,
    coach_for_label,
    coaching_input_from_analysis,
)
from app.coaching.deepseek import CompleteJSON, DeepSeekClient, DeepSeekError
from app.coaching.master_games import examples_for
from app.coaching.puzzles import Puzzle, pick
from app.coaching.query import position_themes
from app.coaching.retriever import retrieve
from app.coaching.schemas import CoachingNote, GameExample, MoveExplanation, Passage
from app.pgn import PGNError
from app.schemas import AnalysisResponse, MoveAnalysis


class AnalysisRequest(BaseModel):
    pgn: str


class CoachingIssue(BaseModel):
    code: str
    detail: str


class CoachingRequest(MoveAnalysis):
    """A critical position from /api/v1/analyze, plus what the player has seen."""

    recent_passage_ids: list[str] = Field(
        default_factory=list,
        description="Passage, game and puzzle IDs shown recently, so new ones "
        "come first.",
    )
    player_rating: int | None = Field(
        default=None, description="Used to pick practice puzzles near your level."
    )


class CoachingResponse(BaseModel):
    """A verified note, or no note plus the problems that blocked it.

    label is the move's label (blunder ... brilliant). kind says which note
    that label gets: a mistake note (in `note`) for blunders and mistakes, or
    an explanation (in `explanation`) for good, great and brilliant moves.
    """

    label: MoveLabel
    kind: NoteKind
    note: CoachingNote | None = None
    explanation: MoveExplanation | None = None
    issues: list[CoachingIssue]
    attempts: int
    passages: list[Passage] = Field(
        default_factory=list, description="The passages the note cites."
    )
    games: list[GameExample] = Field(
        default_factory=list, description="The master games the note cites."
    )
    puzzles: list[Puzzle] = Field(
        default_factory=list, description="Practice puzzles on the same themes."
    )


logger = logging.getLogger(__name__)

app = FastAPI(title="TempoLab Analyzer")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/v1/analyze", response_model=AnalysisResponse)
def analyze_game(request: AnalysisRequest):
    try:
        analysis = analyze(request.pgn)
    except PGNError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    mistakelist = mistakes(analysis)
    return {"analysis": analysis, "critical_positions": mistakelist}


@lru_cache
def _deepseek_client() -> DeepSeekClient:
    return DeepSeekClient()


def get_complete_json() -> CompleteJSON:
    try:
        return _deepseek_client().complete_json
    except DeepSeekError as error:
        raise HTTPException(
            status_code=503, detail="Coaching is not configured: DEEPSEEK_API_KEY"
        ) from error


@app.post("/api/v1/coach", response_model=CoachingResponse)
def coach_move(
    move: CoachingRequest,
    complete_json: Annotated[CompleteJSON, Depends(get_complete_json)],
):
    """Coach one move from a previous /api/v1/analyze response.

    The move is labelled from the engine's numbers, and each label has its own
    coaching preset. Blunders and mistakes get a note on what went wrong plus
    practice puzzles; good, great and brilliant moves get an explanation,
    backed by masters who played the same move.
    """
    try:
        board = chess.Board(move.fen_before)
        legal = chess.Move.from_uci(move.move) in board.legal_moves
    except ValueError:
        legal = False
    if not legal:
        raise HTTPException(status_code=400, detail="Move is not legal in fen_before")

    label = classify(move.model_dump())
    kind = NOTE_KINDS[label]
    position = coaching_input_from_analysis(move.model_dump())
    try:
        passages = retrieve(position, recent_ids=move.recent_passage_ids, label=label)
    except Exception:  # Coaching still works without passages.
        logger.exception("Passage retrieval failed")
        passages = []
    try:
        games = examples_for(
            position,
            recent_ids=move.recent_passage_ids,
            move=position.move_played if kind == "explanation" else None,
        )
    except Exception:  # Coaching still works without master games.
        logger.exception("Master game lookup failed")
        games = []
    position = position.model_copy(update={"passages": passages, "games": games})
    puzzles = []
    if kind == "mistake":  # puzzles train the theme of a mistake
        try:
            puzzles = pick(
                position_themes(position),
                rating=move.player_rating or 1500,
                recent_ids=move.recent_passage_ids,
            )
        except Exception:  # Coaching still works without puzzles.
            logger.exception("Puzzle lookup failed")
    try:
        result = coach_for_label(position, label, complete_json)
    except DeepSeekError as error:
        raise HTTPException(
            status_code=502, detail="Coaching provider failed"
        ) from error
    cited = set(result.note.citations) if result.note else set()
    return {
        "label": label,
        "kind": kind,
        "note": result.note if kind == "mistake" else None,
        "explanation": result.note if kind == "explanation" else None,
        "issues": [vars(issue) for issue in result.issues],
        "attempts": result.attempts,
        "passages": [passage for passage in passages if passage.id in cited],
        "games": [game for game in games if game.id in cited],
        "puzzles": puzzles,
    }
