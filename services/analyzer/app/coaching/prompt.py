"""Builds the chat messages sent to DeepSeek for one critical position.

Code converts every engine line to numbered SAN before the model sees it, so
the model never has to work out move notation itself.
"""

import json

import chess

from app.coaching.schemas import CoachingInput, CoachingNote, GameExample, Passage
from app.schemas import EngineEvaluation

SYSTEM_PROMPT = """\
You are a friendly, encouraging chess coach reviewing a student's game.
Write the way a strong club coach talks: plain words, second person ("you"),
short sentences, no jargon without a quick explanation. Be honest about the
mistake without being harsh.

Ground rules:
- Stockfish's analysis below is the truth. Never contradict it, and never
  calculate your own variations.
- Only mention moves that appear in the played move, the best line or the
  refutation line. Do not invent alternatives.
- In prose, write moves in SAN. Always put a move number before pawn moves,
  for example "12. e4" or "12... e5".
- In better_move and key_line, use UCI (for example "d8h4"). better_move must
  be Stockfish's best move, and key_line must be the start of the best line.
- Reference passages are teaching texts, some from old books. When one
  supports your explanation, put its ID in citations and explain its idea in
  your own modern words. Never copy moves or old notation from a passage.
  Skip passages that don't fit this position; citing none is fine.
- Master games are real games where a strong player reached this exact
  position and played Stockfish's best move. When one helps, cite its ID and
  mention it as proof, for example "Carlsen chose the same move against Ding
  in 2020". Use only the names, years and events given. Never invent games or
  players, and don't describe what happened later in the game.
- Only cite passages and games by the IDs given. If none are given,
  citations must be an empty list.
- Reply with a single JSON object that matches this JSON schema, and nothing
  else:
{schema}
"""


def build_messages(position: CoachingInput) -> list[dict[str, str]]:
    schema = json.dumps(CoachingNote.model_json_schema(), indent=2)
    return [
        {"role": "system", "content": SYSTEM_PROMPT.format(schema=schema)},
        {"role": "user", "content": _position_block(position)},
    ]


def _position_block(position: CoachingInput) -> str:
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
        f"Refutation after the played move: {_san_line(after, position.refutation_line)}",
        "",
        "## Reference passages",
        _passages_block(position.passages),
        "",
        "## Master games from this position",
        _games_block(board, position.games),
    ]
    return "\n".join(lines)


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
        mover = game.white if board.turn == chess.WHITE else game.black
        blocks.append(
            f"[{game.id}] {game.white} ({game.white_elo}) vs {game.black} "
            f"({game.black_elo}), {game.event}, {game.year}, result {game.result}. "
            f"{mover} played {_san_line(board, [game.next_move])} here."
        )
    return "\n".join(blocks)
