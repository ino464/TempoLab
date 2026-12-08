"""Works out which themes a critical position is about, for passage retrieval.

Themes come from the board and Stockfish's lines, never from the LLM, so the
model can't fetch passages that support its own mistake. The rules are simple
on purpose: a wrong theme only means a less relevant passage is fetched.
"""

import chess

from app.coaching.schemas import CoachingInput, Theme

MINOR_PIECES = (chess.KNIGHT, chess.BISHOP)
STARTING_MINORS = {
    chess.WHITE: {chess.B1, chess.G1, chess.C1, chess.F1},
    chess.BLACK: {chess.B8, chess.G8, chess.C8, chess.F8},
}


def position_themes(position: CoachingInput) -> set[Theme]:
    board = chess.Board(position.fen_before)
    mover = board.turn
    opponent = not mover
    played = chess.Move.from_uci(position.move_played)
    after = board.copy()
    after.push(played)
    refutation = _legal_prefix(after, position.refutation_line)
    themes: set[Theme] = set()

    if _mate_for(position.evaluation_before.mate, mover):
        themes.add("missed_mate")
    if _mate_for(position.evaluation_after.mate, opponent):
        themes.add("allowed_mate")

    if board.piece_type_at(played.from_square) == chess.PAWN:
        themes.add("pawn_structure")

    if refutation:
        first = refutation[0]
        if after.is_capture(first) or after.gives_check(first):
            themes.add("tactics")
        if _line_has_check(after, refutation):
            themes.add("king_safety")

    if _has_hanging_piece(after, mover):
        themes.add("hanging_piece")

    if board.fullmove_number <= 12 and _undeveloped_minors(board, mover) >= 2:
        themes.add("development")

    if _is_endgame(board):
        themes.add("endgame_technique")

    return themes or {"other"}


def _mate_for(mate: int | None, color: chess.Color) -> bool:
    return mate is not None and mate != 0 and (mate > 0) == (color == chess.WHITE)


def _legal_prefix(board: chess.Board, line: list[str]) -> list[chess.Move]:
    board = board.copy()
    moves = []
    for uci in line:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in board.legal_moves:
            break
        moves.append(move)
        board.push(move)
    return moves


def _line_has_check(board: chess.Board, line: list[chess.Move]) -> bool:
    board = board.copy()
    for move in line:
        if board.gives_check(move):
            return True
        board.push(move)
    return False


def _has_hanging_piece(board: chess.Board, color: chess.Color) -> bool:
    """A non-king, non-pawn piece of `color` that is attacked and undefended."""
    for square, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type in (chess.KING, chess.PAWN):
            continue
        if board.is_attacked_by(not color, square) and not board.is_attacked_by(
            color, square
        ):
            return True
    return False


def _undeveloped_minors(board: chess.Board, color: chess.Color) -> int:
    count = 0
    for square in STARTING_MINORS[color]:
        piece = board.piece_at(square)
        if piece and piece.color == color and piece.piece_type in MINOR_PIECES:
            count += 1
    return count


def _is_endgame(board: chess.Board) -> bool:
    if board.pieces(chess.QUEEN, chess.WHITE) or board.pieces(chess.QUEEN, chess.BLACK):
        return False
    for color in (chess.WHITE, chess.BLACK):
        others = sum(
            len(board.pieces(piece_type, color))
            for piece_type in (chess.ROOK, chess.BISHOP, chess.KNIGHT)
        )
        if others > 2:
            return False
    return True
