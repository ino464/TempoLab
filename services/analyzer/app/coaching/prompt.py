"""Builds the chat messages sent to DeepSeek for one critical position.

Code converts every engine line to numbered SAN before the model sees it, so
the model never has to work out move notation itself.
"""

import json

import chess

from app.classify import MoveLabel
from app.coaching.schemas import (
    CoachingInput,
    CoachingNote,
    GameExample,
    MoveExplanation,
    Passage,
)
from app.schemas import EngineEvaluation

SYSTEM_PROMPT = """\
You are a friendly, encouraging chess coach reviewing a student's game.
Write the way a strong club coach talks: plain words, second person ("you"),
short sentences, no jargon without a quick explanation.
{task}

Ground rules:
- Stockfish's analysis below is the truth. Never contradict it, and never
  calculate your own variations.
- Only mention moves that appear in the played move, the best line, the
  second choice's line or the line after the played move. Do not invent
  alternatives.
- In prose, write moves in SAN. Always put a move number before pawn moves,
  for example "12. e4" or "12... e5".
{uci_rule}
- Reference passages are teaching texts, some from old books. When one
  supports your explanation, put its ID in citations and explain its idea in
  your own modern words. Never copy moves or old notation from a passage.
  Skip passages that don't fit this position; citing none is fine.
- Master games are real games where a strong player reached this exact
  position and {games_rule}.
  When one helps, cite its ID and mention it as proof, for example
  "Carlsen chose the same move against Ding in 2020". Use only the names,
  years and events given. Never invent games or players, and don't describe
  what happened later in the game.
- Games marked "similar" reached a different position that is like this one
  (the reasons are given). Call it a similar position, use it to show the
  idea, and never write moves from it: its moves don't exist in this game.
- Write only your final explanation. Never think aloud, question yourself or
  correct yourself mid-text (no "Wait", no "? No, ..."): work it out first.
- Only cite passages and games by the IDs given. If none are given,
  citations must be an empty list.
- Reply with a single JSON object that matches this JSON schema, and nothing
  else:
{schema}
"""


# One preset per move label (see app.classify): what the coach should focus on.
TASKS: dict[MoveLabel, str] = {
    "blunder": """\
This move was a blunder: it threw away a large part of the student's chances.
Be clear about how serious it is and show exactly how the opponent punishes
it, using the refutation line. Stay kind: everyone blunders.""",
    "mistake": """\
This move was a mistake: it made the position noticeably worse, but it
wasn't a disaster. Be honest about it without being harsh, and focus on the
idea the student missed.""",
    "good": """\
This move was fine. Explain what it does and why it works, then what the
plan is from here. If Stockfish preferred a different move, say so briefly
and kindly; don't invent problems with the move.""",
    "great": """\
This move was great: it was the only good move. Stockfish's second choice
would have been clearly worse. Explain why this move was necessary, and you
may show briefly what goes wrong with the second choice using its line.""",
    "brilliant": """\
This move was brilliant: the student sacrificed material on purpose, and it
works. Explain what the sacrifice achieves, using Stockfish's line after the
move, and why the material doesn't matter.""",
}
MISTAKE_UCI_RULE = """\
- In better_move and key_line, use UCI (for example "d8h4"). better_move must
  be Stockfish's best move, and key_line must be the start of the best line."""

EXPLAIN_UCI_RULE = """\
- In key_line, use UCI (for example "g1f3"). key_line starts after the played
  move and must be the start of Stockfish's line after the played move."""


def build_messages(
    position: CoachingInput, label: MoveLabel = "mistake"
) -> list[dict[str, str]]:
    """Messages asking for a CoachingNote on a blunder or mistake."""
    system = SYSTEM_PROMPT.format(
        task=TASKS[label],
        uci_rule=MISTAKE_UCI_RULE,
        games_rule="played Stockfish's best move",
        schema=json.dumps(CoachingNote.model_json_schema(), indent=2),
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": _position_block(position, label)},
    ]


def build_explanation_messages(
    position: CoachingInput, label: MoveLabel = "good"
) -> list[dict[str, str]]:
    """Messages asking for a MoveExplanation on a good, great or brilliant move."""
    system = SYSTEM_PROMPT.format(
        task=TASKS[label],
        uci_rule=EXPLAIN_UCI_RULE,
        games_rule="played the same move as the student",
        schema=json.dumps(MoveExplanation.model_json_schema(), indent=2),
    )
    user = _position_block(
        position, label, after_label="Stockfish's line after the played move"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _position_block(
    position: CoachingInput,
    label: MoveLabel,
    after_label: str = "Refutation after the played move",
) -> str:
    board = chess.Board(position.fen_before)
    mover = "White" if board.turn == chess.WHITE else "Black"
    played = chess.Move.from_uci(position.move_played)
    after = board.copy()
    after.push(played)

    best_san = _san_line(board, [position.best_move] if position.best_move else None)
    lines = [
        "## Position",
        f"FEN: {position.fen_before}",
        f"Side to move: {mover}",
        "",
        "## What happened",
        f"Move played: {_san_line(board, [position.move_played])} ({position.move_played})",
        f"Label: {label}",
        f"Eval before: {format_evaluation(position.evaluation_before)}",
        f"Eval after: {format_evaluation(position.evaluation_after)}",
    ]
    if position.centipawn_change is not None:
        lines.append(
            f"Change for {mover}: {position.centipawn_change / 100:+.2f} pawns"
        )
    lines += [
        "",
        "## Stockfish",
        f"Best move: {best_san} ({position.best_move or 'none'})",
        f"Best line: {_san_line(board, position.principal_variation)}",
        f"UCI: {' '.join(position.principal_variation) or 'none'}",
        *_second_choice(board, position),
        f"{after_label}: {_san_line(after, position.refutation_line)}",
        "",
        "## Reference passages",
        _passages_block(position.passages),
        "",
        "## Master games from this position",
        _games_block(board, position.games),
    ]
    return "\n".join(lines)


def _second_choice(board: chess.Board, position: CoachingInput) -> list[str]:
    if not position.second_best_move:
        return []
    evaluation = (
        f" ({format_evaluation(position.second_evaluation)})"
        if position.second_evaluation
        else ""
    )
    return [
        f"Second choice: {_san_line(board, [position.second_best_move])}{evaluation}",
        f"Second choice's line: {_san_line(board, position.second_line)}",
    ]


def format_evaluation(evaluation: EngineEvaluation) -> str:
    """Describe a White-perspective engine score in words."""
    if evaluation.mate is not None:
        if evaluation.mate == 0:
            return "checkmate on the board"
        side = "White" if evaluation.mate > 0 else "Black"
        return f"mate in {abs(evaluation.mate)} for {side}"
    if evaluation.centipawns is None:
        return "unknown"
    pawns = evaluation.centipawns / 100
    if abs(pawns) < 0.3:
        return f"{pawns:+.2f} (about equal)"
    side = "White" if pawns > 0 else "Black"
    return f"{pawns:+.2f} ({side} is better)"


def _san_line(board: chess.Board, line: list[str] | None) -> str:
    """Numbered SAN for a UCI line, stopping at the first illegal move."""
    if not line:
        return "none"
    board = board.copy()
    parts = []
    for uci in line:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        # Numbered by hand ("2. e4", "2... e5") so the output is the same in
        # every python-chess version.
        if board.turn == chess.WHITE:
            parts.append(f"{board.fullmove_number}. {board.san(move)}")
        elif not parts:
            parts.append(f"{board.fullmove_number}... {board.san(move)}")
        else:
            parts.append(board.san(move))
        board.push(move)
    return " ".join(parts) if parts else "none"


def _passages_block(passages: list[Passage]) -> str:
    # RAG slot: retrieved passages are rendered here with their citation IDs.
    if not passages:
        return "(none)"
    blocks = []
    for passage in passages:
        source = f" (source: {passage.source})" if passage.source else ""
        blocks.append(f"[{passage.id}]{source}\n{passage.text}")
    return "\n\n".join(blocks)


def _games_block(board: chess.Board, games: list[GameExample]) -> str:
    if not games:
        return "(none)"
    blocks = []
    for game in games:
        players = (
            f"[{game.id}] {game.white} ({game.white_elo}) vs {game.black} "
            f"({game.black_elo}), {game.event}, {game.year}, result {game.result}."
        )
        if game.match == "similar":
            why = "; ".join(game.reasons) or "a similar position"
            blocks.append(f"{players} Similar position, not this one ({why}).")
            continue
        mover = game.white if board.turn == chess.WHITE else game.black
        blocks.append(
            f"{players} {mover} played {_san_line(board, [game.next_move])} here."
        )
    return "\n".join(blocks)
