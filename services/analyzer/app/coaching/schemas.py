"""Data passed to and returned from the coaching LLM.

Moves are always UCI strings (for example "e2e4") so code can check them
against python-chess and the engine line without parsing prose.
"""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas import EngineEvaluation

Theme = Literal[
    "tactics",
    "hanging_piece",
    "king_safety",
    "development",
    "pawn_structure",
    "piece_activity",
    "endgame_technique",
    "missed_mate",
    "allowed_mate",
    "other",
]


class Passage(BaseModel):
    """A reference text the model may cite. Filled by RAG later; empty for now."""

    id: str = Field(description="Stable citation ID, for example 'P1'.")
    text: str
    source: str | None = None
    themes: list[Theme] = []


class GameExample(BaseModel):
    """A master game that reached the same position. Facts come from the database."""

    id: str = Field(description="Stable citation ID, for example 'G1834'.")
    white: str
    black: str
    white_elo: int
    black_elo: int
    event: str
    year: str
    result: str
    next_move: str = Field(description="What the master played here, in UCI.")
    ply: int = Field(description="Half-moves played before this position.")
    moves: list[str] = Field(description="The whole game in SAN, for replay.")
    match: Literal["exact", "similar"] = Field(
        default="exact",
        description="exact: the same position. similar: a position like it "
        "(after the opening), where next_move belongs to the master's game.",
    )
    similarity: float | None = Field(
        default=None, description="0 to 1, for similar matches."
    )
    reasons: list[str] = Field(
        default_factory=list,
        description="Why a similar game matched, e.g. 'Same material: R+N vs R'.",
    )


class CoachingInput(BaseModel):
    """Everything the model is allowed to know about one critical position."""

    fen_before: str
    move_played: str = Field(description="The move the player made, in UCI.")
    evaluation_before: EngineEvaluation
    evaluation_after: EngineEvaluation
    centipawn_change: int | None = Field(
        description="Evaluation change for the mover; negative means it got worse."
    )
    best_move: str | None = Field(description="Stockfish's best move, in UCI.")
    principal_variation: list[str] = Field(
        description="Stockfish's best line from fen_before, in UCI."
    )
    refutation_line: list[str] = Field(
        default_factory=list,
        description="Stockfish's best line after the played move (from fen_after), "
        "in UCI. Shows how the opponent punishes the mistake.",
    )
    second_best_move: str | None = Field(
        default=None, description="Stockfish's second choice before the move, in UCI."
    )
    second_line: list[str] = Field(
        default_factory=list, description="Stockfish's line for its second choice."
    )
    second_evaluation: EngineEvaluation | None = None
    passages: list[Passage] = Field(default_factory=list)
    games: list[GameExample] = Field(default_factory=list)


class CoachingNote(BaseModel):
    """What the model must return for one critical position."""

    headline: str = Field(description="One short sentence a player can remember.")
    what_went_wrong: str = Field(
        description="Why the played move is worse, in plain language."
    )
    better_idea: str = Field(
        description="The idea behind the engine's best move, in plain language."
    )
    better_move: str | None = Field(
        description="The move recommended instead, in UCI. Must be the engine's best move."
    )
    key_line: list[str] = Field(
        description="Moves the explanation relies on, in UCI, starting from fen_before. "
        "Must be a prefix of the engine's principal variation."
    )
    themes: list[Theme] = Field(default_factory=list)
    citations: list[str] = Field(
        default_factory=list,
        description="IDs of passages (P...) and master games (G...) used. "
        "Must be empty when none are given.",
    )


class MoveExplanation(BaseModel):
    """What the model returns when explaining a move that wasn't a mistake."""

    headline: str = Field(description="One short sentence a player can remember.")
    idea: str = Field(
        description="What the played move does and why it works, in plain language."
    )
    what_next: str = Field(
        description="The plan from here, following the engine's line after the move."
    )
    key_line: list[str] = Field(
        description="Moves the explanation relies on, in UCI, starting after the "
        "played move. Must be a prefix of the engine's line after the move."
    )
    themes: list[Theme] = Field(default_factory=list)
    citations: list[str] = Field(
        default_factory=list,
        description="IDs of passages (P...) and master games (G...) used. "
        "Must be empty when none are given.",
    )
