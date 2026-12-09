"""Checks an LLM coaching note against the board and the Stockfish lines.

The model may only talk about moves the engine actually considered:
the played move, Stockfish's best line before it, and Stockfish's best line
after it (the refutation). Anything else is reported as an issue.
"""

import re
from dataclasses import dataclass

import chess

from app.coaching.schemas import CoachingInput, CoachingNote, MoveExplanation

# SAN moves that can't be confused with a plain square name: piece moves,
# captures, castling and promotions. Bare pawn pushes ("e4") are only matched
# when written with a move number ("12.e4", "12...e5"), so "the pawn on e4"
# is not treated as a move.
_SAN_PATTERN = re.compile(
    r"(?<![\w-])("
    r"O-O(?:-O)?"
    r"|[KQRBN][a-h]?[1-8]?x?[a-h][1-8]"
    r"|[a-h]x[a-h][1-8](?:=[QRBN])?"
    r"|[a-h][18]=[QRBN]"
    r")[+#]?"
    r"|\d+\.(?:\.\.)?\s*([a-h][1-8])\b"
)


_GAME_ID = re.compile(r"\bG\d+\b")
# Signs the model left its reasoning in the text: "Wait, actually..." or
# "pinned by the bishop on f8? No, ...".
_THINKING_ALOUD = re.compile(r"\b(Wait|Hmm)\b[,.!]|\?\s+(No|Wait)\b")


@dataclass(frozen=True)
class Issue:
    code: str
    detail: str


def verify(note: CoachingNote, position: CoachingInput) -> list[Issue]:
    """Return every problem found. An empty list means the note is consistent."""
    issues: list[Issue] = []
    board = chess.Board(position.fen_before)

    if note.better_move is not None:
        if not _is_legal(board, note.better_move):
            issues.append(Issue("illegal_better_move", note.better_move))
        elif note.better_move != position.best_move:
            issues.append(
                Issue(
                    "better_move_not_engine_best",
                    f"{note.better_move} (engine: {position.best_move})",
                )
            )

    issues.extend(_check_key_line(board, note.key_line, position.principal_variation))
    issues.extend(
        _check_text(note, position, ("headline", "what_went_wrong", "better_idea"))
    )
    return issues


def verify_explanation(note: MoveExplanation, position: CoachingInput) -> list[Issue]:
    """Check a note on a move that wasn't a mistake.

    Its key line starts after the played move, so it must follow Stockfish's
    line from the position after it.
    """
    board = chess.Board(position.fen_before)
    if not _is_legal(board, position.move_played):
        return [Issue("illegal_played_move", position.move_played)]
    board.push_uci(position.move_played)
    issues = _check_key_line(board, note.key_line, position.refutation_line)
    issues.extend(_check_text(note, position, ("headline", "idea", "what_next")))
    return issues


def _check_text(
    note: CoachingNote | MoveExplanation,
    position: CoachingInput,
    fields: tuple[str, ...],
) -> list[Issue]:
    """Citations must be known, and moves in the prose must come from the engine."""
    issues: list[Issue] = []
    known_ids = {passage.id for passage in position.passages}
    known_ids |= {game.id for game in position.games}
    for citation in note.citations:
        if citation not in known_ids:
            issues.append(Issue("unknown_citation", citation))

    allowed = _allowed_san(position)
    for field in fields:
        text = getattr(note, field)
        if _THINKING_ALOUD.search(text):
            issues.append(Issue("thinking_aloud", field))
        for san in _mentioned_san(text):
            if san not in allowed:
                issues.append(Issue("unverified_move_in_text", f"{field}: {san}"))
        for game_id in _GAME_ID.findall(text):
            if game_id not in known_ids:
                issues.append(Issue("unknown_citation", f"{field}: {game_id}"))

    return issues


def _is_legal(board: chess.Board, uci: str) -> bool:
    try:
        return chess.Move.from_uci(uci) in board.legal_moves
    except ValueError:
        return False


def _check_key_line(
    board: chess.Board, key_line: list[str], engine_line: list[str]
) -> list[Issue]:
    board = board.copy()
    for index, uci in enumerate(key_line):
        if not _is_legal(board, uci):
            return [Issue("illegal_key_line_move", f"move {index + 1}: {uci}")]
        board.push_uci(uci)
    if key_line != engine_line[: len(key_line)]:
        return [Issue("key_line_not_engine_line", " ".join(key_line))]
    return []


def _san_along(fen: str, line: list[str]) -> set[str]:
    """SAN for each move of a UCI line, stopping at the first illegal move."""
    board = chess.Board(fen)
    sans = set()
    for uci in line:
        if not _is_legal(board, uci):
            break
        move = chess.Move.from_uci(uci)
        sans.add(_normalize(board.san(move)))
        board.push(move)
    return sans


def _allowed_san(position: CoachingInput) -> set[str]:
    board = chess.Board(position.fen_before)
    allowed = _san_along(position.fen_before, [position.move_played])
    allowed |= _san_along(position.fen_before, position.principal_variation)
    allowed |= _san_along(position.fen_before, position.second_line)
    if _is_legal(board, position.move_played):
        board.push_uci(position.move_played)
        allowed |= _san_along(board.fen(), position.refutation_line)
    return allowed


def _mentioned_san(text: str) -> list[str]:
    return [_normalize(m.group(1) or m.group(2)) for m in _SAN_PATTERN.finditer(text)]


def _normalize(san: str) -> str:
    return san.rstrip("+#!?")
