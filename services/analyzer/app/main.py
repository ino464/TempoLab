import json
import logging
import os
from collections.abc import Iterator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.analysis import analyze, analyze_positions, mistakes
from app.classify import MoveLabel
from app.coaching.coach import NoteKind
from app.coaching.deepseek import CompleteJSON, DeepSeekClient, DeepSeekError
from app.coaching.pipeline import is_legal_move, run_coaching
from app.coaching.puzzles import Puzzle
from app.coaching.schemas import CoachingNote, GameExample, MoveExplanation, Passage
from app.pgn import PGNError, parse_pgn
from app.rate_limit import DAY, HOUR, RateLimiter
from app.schemas import AnalysisResponse, MoveAnalysis

logger = logging.getLogger(__name__)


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
    eco: str | None = Field(
        default=None,
        description="The game's ECO code (from the PGN), to match master games "
        "from the same opening.",
        pattern=r"^[A-E]\d\d$",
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
        default_factory=list,
        description="Master games from this or a similar position.",
    )
    puzzles: list[Puzzle] = Field(
        default_factory=list, description="Practice puzzles on the same themes."
    )


LOCAL_FRONTEND = "http://localhost:3000"


def allowed_origins(value: str | None) -> list[str]:
    """Sites allowed to call the API, from ALLOWED_ORIGINS (comma-separated).

    Defaults to the local Next.js dev server.
    """
    origins = [origin.strip().rstrip("/") for origin in (value or "").split(",")]
    return [origin for origin in origins if origin] or [LOCAL_FRONTEND]


app = FastAPI(title="TempoLab Analyzer")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(os.environ.get("ALLOWED_ORIGINS")),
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


@app.post("/api/v1/analyze/stream")
def analyze_game_stream(request: AnalysisRequest) -> StreamingResponse:
    """/api/v1/analyze, sent as one JSON line per move as each one finishes.

    Lines, in order: {"type": "start", "total": n}, then
    {"type": "move", "move": {...}} for each move, then
    {"type": "done", "critical_positions": [...]}. If the engine fails
    partway, the last line is {"type": "error", "detail": "..."} instead.
    Because data keeps arriving, hosts that cut off silent requests (Fly.io
    after 60 seconds) don't stop long games.
    """
    try:
        positions = parse_pgn(request.pgn)
    except PGNError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return StreamingResponse(
        _analysis_lines(positions), media_type="application/x-ndjson"
    )


def _line(event: dict[str, object]) -> str:
    return json.dumps(event) + "\n"


def _move_json(evaluation: dict[str, object]) -> dict[str, object]:
    return MoveAnalysis.model_validate(evaluation).model_dump(mode="json")


def _analysis_lines(positions: list[dict[str, object]]) -> Iterator[str]:
    yield _line({"type": "start", "total": len(positions)})
    analysis = []
    try:
        for evaluation in analyze_positions(positions):
            analysis.append(evaluation)
            yield _line({"type": "move", "move": _move_json(evaluation)})
    except Exception:
        logger.exception("Analysis failed partway through a game")
        yield _line(
            {"type": "error", "detail": "Analysis failed partway. Please try again."}
        )
        return
    critical = [_move_json(evaluation) for evaluation in mistakes(analysis)]
    yield _line({"type": "done", "critical_positions": critical})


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


def _env_int(name: str, default: int) -> int:
    value = os.environ.get(name, "").strip()
    return int(value) if value else default


@lru_cache
def get_coach_limiter() -> RateLimiter:
    """Coaching calls DeepSeek, so cap it per visitor and for the whole site.

    COACH_LIMIT_PER_HOUR (per IP, default 20) and COACH_LIMIT_PER_DAY
    (everyone, default 300) change the limits.
    """
    return RateLimiter(
        per_client=_env_int("COACH_LIMIT_PER_HOUR", 20),
        client_window=HOUR,
        total=_env_int("COACH_LIMIT_PER_DAY", 300),
        total_window=DAY,
    )


def client_ip(request: Request) -> str:
    """The visitor's IP. On Fly the proxy puts it in Fly-Client-IP."""
    forwarded = request.headers.get("fly-client-ip")
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


@app.post("/api/v1/coach", response_model=CoachingResponse)
def coach_move(
    move: CoachingRequest,
    request: Request,
    complete_json: Annotated[CompleteJSON, Depends(get_complete_json)],
    limiter: Annotated[RateLimiter, Depends(get_coach_limiter)],
):
    """Coach one move from a previous /api/v1/analyze response.

    The move is labelled from the engine's numbers, and each label has its own
    coaching preset (see app.coaching.pipeline for the steps).
    """
    data = move.model_dump()
    if not is_legal_move(data):
        raise HTTPException(status_code=400, detail="Move is not legal in fen_before")
    refused = limiter.check(client_ip(request))
    if refused:
        raise HTTPException(status_code=429, detail=refused)
    try:
        outcome = run_coaching(
            data,
            complete_json,
            move.recent_passage_ids,
            move.player_rating,
            move.eco,
        )
    except DeepSeekError as error:
        raise HTTPException(
            status_code=502, detail="Coaching provider failed"
        ) from error
    return {**vars(outcome), "issues": [vars(issue) for issue in outcome.issues]}
