from datetime import datetime

from pydantic import BaseModel, Field

from app.classify import MoveLabel


class EngineEvaluation(BaseModel):
    """Stockfish's score from White's perspective."""

    centipawns: int | None
    mate: int | None


class EngineProvenance(BaseModel):
    """Details for one Stockfish search, not the overall API request."""

    engine_name: str
    requested_depth: int
    reported_depth: int | None
    search_duration_ms: float
    search_started_at: datetime


class MoveAnalysis(BaseModel):
    """Analysis of one played move and the positions around it."""

    centipawn: int | None = Field(
        description="Evaluation change for the player who moved; positive is better."
    )
    ply: int
    move: str
    fen_before: str
    fen_after: str
    best_move_before: str | None
    principal_variation_before: list[str]
    evaluation_before: EngineEvaluation
    provenance_before: EngineProvenance
    best_move_after: str | None
    principal_variation_after: list[str]
    evaluation_after: EngineEvaluation
    provenance_after: EngineProvenance
    second_best_move_before: str | None = Field(
        default=None, description="Stockfish's second choice before the move."
    )
    second_principal_variation_before: list[str] = Field(default_factory=list)
    second_evaluation_before: EngineEvaluation | None = None
    classification: MoveLabel = Field(
        default="good",
        description="blunder, mistake, good, great or brilliant, from the "
        "engine's numbers (see app.classify).",
    )


class AnalysisResponse(BaseModel):
    """The full game analysis and up to three ranked critical moves."""

    analysis: list[MoveAnalysis]
    critical_positions: list[MoveAnalysis]
