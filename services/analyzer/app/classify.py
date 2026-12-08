"""Labels every move: blunder, mistake, good, great or brilliant.

Labels come from Stockfish's numbers, never from the LLM. Evaluations are
turned into the mover's winning chances (0-100%, the curve Lichess uses), so
losing 100 centipawns in a level position counts for more than losing 100
when already a rook up.

- blunder:   the move throws away 30%+ of your winning chances
- mistake:   it throws away 15-30%
- good:      anything smaller, including most engine moves
- great:     Stockfish's move, and its second choice would have cost 15%+
             (an "only move"), not counting obvious captures or forced replies
- brilliant: a (near) best move that sacrifices a piece, when the position
             afterwards is at least roughly level for you
"""

import math
from typing import Any, Literal

import chess

MoveLabel = Literal["blunder", "mistake", "good", "great", "brilliant"]

BLUNDER_LOSS = 30.0
MISTAKE_LOSS = 15.0
ONLY_MOVE_GAP = 15.0
NEAR_BEST_LOSS = 2.0
BRILLIANT_MIN_AFTER = 45.0

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}


def win_chance(
    evaluation: dict[str, int | None] | None, mover: chess.Color, fen: str
) -> float | None:
    """The mover's winning chances in percent, from a White-perspective score."""
    if evaluation is None:
        return None
    mate, centipawns = evaluation.get("mate"), evaluation.get("centipawns")
    if mate is not None:
        if mate == 0:  # checkmate on the board: the side to move is mated
            board = chess.Board(fen)
            if not board.is_checkmate():
                return 50.0
            winner = not board.turn
        else:
            winner = chess.WHITE if mate > 0 else chess.BLACK
        return 100.0 if winner == mover else 0.0
    if centipawns is None:
        return None
    for_mover = centipawns if mover == chess.WHITE else -centipawns
    return 50 + 50 * (2 / (1 + math.exp(-0.00368208 * for_mover)) - 1)


def classify(move: dict[str, Any]) -> MoveLabel:
    """Label one MoveAnalysis dict (see app.schemas)."""
    board = chess.Board(move["fen_before"])
    mover = board.turn
    before = win_chance(move["evaluation_before"], mover, move["fen_before"])
    after = win_chance(move["evaluation_after"], mover, move["fen_after"])
    if before is None or after is None:
        return "good"

    loss = max(0.0, before - after)
    if loss >= BLUNDER_LOSS:
        return "blunder"
    if loss >= MISTAKE_LOSS:
        return "mistake"

    played = chess.Move.from_uci(move["move"])
    is_best = move["move"] == move.get("best_move_before")
    near_best = is_best or loss < NEAR_BEST_LOSS
    if near_best and after >= BRILLIANT_MIN_AFTER and is_sacrifice(board, played):
        return "brilliant"
    if is_best and not _obvious(board, played):
        second = win_chance(
            move.get("second_evaluation_before"), mover, move["fen_before"]
        )
        if second is not None and before - second >= ONLY_MOVE_GAP:
            return "great"
    return "good"


def is_sacrifice(board: chess.Board, move: chess.Move) -> bool:
    """True when the moved piece can be taken and the trade loses material.

    Pawns and kings don't count (pawn gambits are routine), nor do promotions.
    The piece counts as sacrificed when a legal capture of it exists and either
    nothing defends it or a cheaper piece can take it.
    """
    piece = board.piece_at(move.from_square)
    if piece is None or piece.piece_type in (chess.PAWN, chess.KING) or move.promotion:
        return False
    captured = board.piece_at(move.to_square)
    given = PIECE_VALUES[piece.piece_type] - (
        PIECE_VALUES[captured.piece_type] if captured else 0
    )
    if given < 2:
        return False

    after = board.copy()
    after.push(move)
    takers = [
        after.piece_at(reply.from_square)
        for reply in after.legal_moves
        if reply.to_square == move.to_square
    ]
    if not takers:
        return False
    defended = after.is_attacked_by(piece.color, move.to_square)
    cheapest = min(PIECE_VALUES[taker.piece_type] for taker in takers if taker)
    return not defended or cheapest < PIECE_VALUES[piece.piece_type]


def _obvious(board: chess.Board, move: chess.Move) -> bool:
    """Captures that win material outright, and replies forced by check."""
    if board.is_check() and board.legal_moves.count() <= 2:
        return True
    captured = board.piece_at(move.to_square)
    moved = board.piece_at(move.from_square)
    return bool(
        captured
        and moved
        and PIECE_VALUES[captured.piece_type] >= PIECE_VALUES[moved.piece_type]
    )
