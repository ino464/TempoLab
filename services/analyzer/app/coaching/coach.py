"""Turns one critical position into a verified coaching note.

Flow: build prompt -> ask DeepSeek -> validate the schema -> verify moves.
If anything fails, the problems are sent back once for a corrected reply.
A note that still fails is not returned, so players never see unverified moves.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import ValidationError

from app.classify import MoveLabel
from app.coaching.deepseek import CompleteJSON
from app.coaching.prompt import build_explanation_messages, build_messages
from app.coaching.schemas import CoachingInput, CoachingNote, MoveExplanation, Passage
from app.coaching.verifier import Issue, verify, verify_explanation

NoteKind = Literal["mistake", "explanation"]

# Blunders and mistakes get a note on what went wrong; every other label gets
# an explanation of what the move does.
NOTE_KINDS: dict[MoveLabel, NoteKind] = {
    "blunder": "mistake",
    "mistake": "mistake",
    "good": "explanation",
    "great": "explanation",
    "brilliant": "explanation",
}


@dataclass
class CoachingResult:
    note: CoachingNote | MoveExplanation | None
    issues: list[Issue] = field(default_factory=list)
    attempts: int = 0


def coaching_input_from_analysis(
    move: dict[str, Any], passages: list[Passage] | None = None
) -> CoachingInput:
    """Build the model's input from one MoveAnalysis dict (see app.schemas)."""
    return CoachingInput(
        fen_before=move["fen_before"],
        move_played=move["move"],
        evaluation_before=move["evaluation_before"],
        evaluation_after=move["evaluation_after"],
        centipawn_change=move["centipawn"],
        best_move=move["best_move_before"],
        principal_variation=move["principal_variation_before"],
        refutation_line=move["principal_variation_after"],
        second_best_move=move.get("second_best_move_before"),
        second_line=move.get("second_principal_variation_before") or [],
        second_evaluation=move.get("second_evaluation_before"),
        passages=passages or [],
    )


def coach_for_label(
    position: CoachingInput, label: MoveLabel, complete_json: CompleteJSON
) -> CoachingResult:
    """The right note for the move's label: a mistake note or an explanation."""
    if NOTE_KINDS[label] == "mistake":
        return coach_position(position, complete_json, label=label)
    return explain_position(position, complete_json, label=label)


def coach_position(
    position: CoachingInput,
    complete_json: CompleteJSON,
    max_attempts: int = 2,
    label: MoveLabel = "mistake",
) -> CoachingResult:
    """A verified CoachingNote on a blunder or mistake."""
    return _ask(
        build_messages(position, label),
        CoachingNote,
        verify,
        position,
        complete_json,
        max_attempts,
    )


def explain_position(
    position: CoachingInput,
    complete_json: CompleteJSON,
    max_attempts: int = 2,
    label: MoveLabel = "good",
) -> CoachingResult:
    """A verified MoveExplanation on a good, great or brilliant move."""
    return _ask(
        build_explanation_messages(position, label),
        MoveExplanation,
        verify_explanation,
        position,
        complete_json,
        max_attempts,
    )


def _ask[Note: CoachingNote | MoveExplanation](
    messages: list[dict[str, str]],
    note_type: type[Note],
    check: Callable[[Note, CoachingInput], list[Issue]],
    position: CoachingInput,
    complete_json: CompleteJSON,
    max_attempts: int,
) -> CoachingResult:
    issues: list[Issue] = []

    for attempt in range(1, max_attempts + 1):
        reply = complete_json(messages)
        try:
            note = note_type.model_validate(reply)
            issues = check(note, position)
        except ValidationError as error:
            note = None
            issues = [
                Issue("schema_invalid", f"{'.'.join(map(str, e['loc']))}: {e['msg']}")
                for e in error.errors()
            ]

        if not issues:
            return CoachingResult(note=note, attempts=attempt)

        messages = [
            *messages,
            {"role": "assistant", "content": json.dumps(reply)},
            {"role": "user", "content": _correction_request(issues)},
        ]

    return CoachingResult(note=None, issues=issues, attempts=max_attempts)


def _correction_request(issues: list[Issue]) -> str:
    problems = "\n".join(f"- {issue.code}: {issue.detail}" for issue in issues)
    return (
        "Your reply broke the ground rules:\n"
        f"{problems}\n"
        "Fix these problems and reply with the full corrected JSON object only. "
        "Only mention moves from the played move, the best line or the "
        "line after the played move."
    )
