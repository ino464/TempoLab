from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.analysis import analyze, mistakes
from app.classify import MoveLabel
from app.coaching.coach import NoteKind
from app.coaching.deepseek import CompleteJSON, DeepSeekClient, DeepSeekError
from app.coaching.pipeline import is_legal_move, run_coaching
from app.coaching.puzzles import Puzzle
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
    coaching preset (see app.coaching.pipeline for the steps).
    """
    data = move.model_dump()
    if not is_legal_move(data):
        raise HTTPException(status_code=400, detail="Move is not legal in fen_before")
    try:
        outcome = run_coaching(
            data, complete_json, move.recent_passage_ids, move.player_rating
        )
    except DeepSeekError as error:
        raise HTTPException(
            status_code=502, detail="Coaching provider failed"
        ) from error
    return {**vars(outcome), "issues": [vars(issue) for issue in outcome.issues]}
