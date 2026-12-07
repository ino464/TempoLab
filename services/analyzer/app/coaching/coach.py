"""Turns one critical position into a verified coaching note.

Flow: build prompt -> ask DeepSeek -> validate the schema -> verify moves.
If anything fails, the problems are sent back once for a corrected reply.
A note that still fails is not returned, so players never see unverified moves.
"""

import json
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app.coaching.deepseek import CompleteJSON
from app.coaching.prompt import build_messages
from app.coaching.schemas import CoachingInput, CoachingNote, Passage
from app.coaching.verifier import Issue, verify


@dataclass
class CoachingResult:
    note: CoachingNote | None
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
        passages=passages or [],
    )


def coach_position(
    position: CoachingInput, complete_json: CompleteJSON, max_attempts: int = 2
) -> CoachingResult:
    messages = build_messages(position)
    issues: list[Issue] = []

    for attempt in range(1, max_attempts + 1):
        reply = complete_json(messages)
        try:
            note = CoachingNote.model_validate(reply)
            issues = verify(note, position)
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
        "refutation line."
    )
