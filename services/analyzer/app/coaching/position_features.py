"""Describes a position for finding similar master games after the opening.

Openings are matched exactly (see master_games.lookup). Later on, exact
matches are rare, so positions are compared by what matters in each phase:

- early middlegame: pieces, then the situation, pawn structure and opening
- late middlegame: the situation first, then pieces and pawn structure
- endgame: the situation and the material (pieces and pawns) equally

Everything is computed from the side to move's point of view (the board is
flipped when Black is to move), so a position matches its mirror image too.
"""

from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

import chess

Phase = Literal["opening", "early_middlegame", "late_middlegame", "endgame"]
Situation = Literal[
    "fork",
    "pin",
    "skewer",
    "pawn_storm",
    "retreat",
    "check",
    "capture",
    "hanging_piece",
    "passed_pawn",
    "king_activity",
]

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 100,
}
NON_PAWN_TYPES = (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN)
# Material without pawns or kings: 62 at the start of the game.
LATE_MIDDLEGAME_MATERIAL = 40

# How much each criterion counts, per phase (in the order you ranked them).
WEIGHTS: dict[Phase, dict[str, float]] = {
    "early_middlegame": {
        "pieces": 0.4,
        "situation": 0.3,
        "pawns": 0.2,
        "opening": 0.1,
    },
    "late_middlegame": {"situation": 0.5, "pieces": 0.3, "pawns": 0.2},
    "endgame": {"situation": 0.5, "material": 0.5},
}
# In endgames, pieces and pawns count as one whole: mostly the material.
ENDGAME_MATERIAL = {"material": 0.5, "pieces": 0.25, "pawns": 0.25}


def non_pawn_material(board: chess.Board) -> int:
    return sum(
        PIECE_VALUES[piece_type] * len(board.pieces(piece_type, color))
        for piece_type in NON_PAWN_TYPES
        for color in chess.COLORS
    )


def is_endgame(board: chess.Board) -> bool:
    """No queens, and each side has at most two pieces besides the king."""
    if board.pieces(chess.QUEEN, chess.WHITE) or board.pieces(chess.QUEEN, chess.BLACK):
        return False
    return all(
        sum(len(board.pieces(t, color)) for t in NON_PAWN_TYPES) <= 2
        for color in chess.COLORS
    )


def game_phase(board: chess.Board) -> Phase:
    """The phase after the opening (the opening is decided by exact matches)."""
    if is_endgame(board):
        return "endgame"
    if non_pawn_material(board) <= LATE_MIDDLEGAME_MATERIAL:
        return "late_middlegame"
    return "early_middlegame"


def situations(board: chess.Board, move: chess.Move) -> frozenset[Situation]:
    """What is going on around `move`: tactics on the board and the move's kind."""
    mover = board.turn
    piece = board.piece_at(move.from_square)
    if piece is None:
        return frozenset()
    after = board.copy(stack=False)
    after.push(move)
    found: set[Situation] = set()

    if board.gives_check(move):
        found.add("check")
    if board.is_capture(move):
        found.add("capture")
    if _is_retreat(board, move, piece):
        found.add("retreat")
    if _is_fork(after, move.to_square, mover):
        found.add("fork")
    pins, skewers = _line_tactics(after)
    if pins:
        found.add("pin")
    if skewers:
        found.add("skewer")
    if piece.piece_type == chess.PAWN:
        if _is_pawn_storm(board, move, mover):
            found.add("pawn_storm")
        if _is_passed(after, move.to_square, mover):
            found.add("passed_pawn")
    if any(_hanging(after, color) for color in chess.COLORS):
        found.add("hanging_piece")
    if (
        piece.piece_type == chess.KING
        and not board.is_castling(move)
        and game_phase(board) != "early_middlegame"
        and _centre_distance(move.to_square) < _centre_distance(move.from_square)
    ):
        found.add("king_activity")
    return frozenset(found)


@dataclass(frozen=True)
class PositionFeatures:
    """A position seen from the side to move ("us" is always the mover)."""

    phase: Phase
    # (is_ours, piece type) -> squares, with the mover always playing up.
    pieces: dict[tuple[bool, int], frozenset[int]]
    situations: frozenset[Situation]
    eco: str | None = None

    def squares(self, ours: bool, piece_type: int) -> frozenset[int]:
        return self.pieces.get((ours, piece_type), frozenset())

    @property
    def material(self) -> tuple[int, ...]:
        """Counts of Q, R, B, N, P for us, then the same for them."""
        return tuple(
            len(self.squares(ours, piece_type))
            for ours in (True, False)
            for piece_type in (
                chess.QUEEN,
                chess.ROOK,
                chess.BISHOP,
                chess.KNIGHT,
                chess.PAWN,
            )
        )


def features(
    board: chess.Board, move: chess.Move, eco: str | None = None
) -> PositionFeatures:
    """Describe the position before `move`, from the mover's point of view."""
    mover = board.turn
    flipped = board if mover == chess.WHITE else board.mirror()
    pieces: dict[tuple[bool, int], frozenset[int]] = {}
    for piece_type in chess.PIECE_TYPES:
        for ours in (True, False):
            squares = flipped.pieces(piece_type, chess.WHITE if ours else chess.BLACK)
            if squares:
                pieces[(ours, piece_type)] = frozenset(squares)
    return PositionFeatures(
        phase=game_phase(board),
        pieces=pieces,
        situations=situations(board, move),
        eco=eco,
    )


def piece_similarity(a: PositionFeatures, b: PositionFeatures) -> float:
    """How many king, queen, rook, bishop and knight squares line up."""
    scores = []
    for ours in (True, False):
        for piece_type in (
            chess.KING,
            chess.QUEEN,
            chess.ROOK,
            chess.BISHOP,
            chess.KNIGHT,
        ):
            first, second = a.squares(ours, piece_type), b.squares(ours, piece_type)
            if first or second:
                scores.append(_square_overlap(first, second))
    return sum(scores) / len(scores) if scores else 1.0


Pawns = tuple[frozenset[int], frozenset[int]]  # ours, theirs


def pawns_of(position: PositionFeatures) -> Pawns:
    return position.squares(True, chess.PAWN), position.squares(False, chess.PAWN)


def pawn_similarity(a: PositionFeatures, b: PositionFeatures) -> float:
    return pawn_score(pawns_of(a), pawns_of(b))


def pawn_score(a: Pawns, b: Pawns) -> float:
    """Same pawns on the same squares, plus the same shape of structure."""
    overlap = (_jaccard(a[0], b[0]) + _jaccard(a[1], b[1])) / 2
    shape_a, shape_b = _pawn_shape(a), _pawn_shape(b)
    shape = sum(x == y for x, y in zip(shape_a, shape_b)) / len(shape_a)
    return 0.7 * overlap + 0.3 * shape


def material_similarity(a: PositionFeatures, b: PositionFeatures) -> float:
    return material_score(a.material, b.material)


def material_score(a: tuple[int, ...], b: tuple[int, ...]) -> float:
    """1 for the same material (say R+N vs R); less for each piece or pawn off."""
    if a == b:
        return 1.0
    values = (9, 5, 3, 3, 1) * 2
    difference = sum(value * abs(x - y) for value, x, y in zip(values, a, b))
    return max(0.0, 0.8 - difference / 10)


def situation_similarity(a: PositionFeatures, b: PositionFeatures) -> float:
    return situation_score(a.situations, b.situations)


def situation_score(a: frozenset[Situation], b: frozenset[Situation]) -> float:
    if not a and not b:
        return 1.0  # both quiet positions
    return _jaccard(a, b)


def opening_similarity(a: PositionFeatures, b: PositionFeatures) -> float:
    """Same ECO code: 1. Same family (B90 and B92): 0.5."""
    if not a.eco or not b.eco:
        return 0.0
    if a.eco == b.eco:
        return 1.0
    return 0.5 if a.eco[:2] == b.eco[:2] else 0.0


def similarity(a: PositionFeatures, b: PositionFeatures) -> float:
    """0 to 1, weighted for the phase of `a` (the position being coached)."""
    phase = "early_middlegame" if a.phase == "opening" else a.phase
    parts = {
        "pieces": piece_similarity(a, b),
        "situation": situation_similarity(a, b),
        "pawns": pawn_similarity(a, b),
        "opening": opening_similarity(a, b),
    }
    if phase == "endgame":
        parts["material"] = sum(
            weight * (material_similarity(a, b) if name == "material" else parts[name])
            for name, weight in ENDGAME_MATERIAL.items()
        )
    weights = WEIGHTS[phase]
    if not a.eco:  # the student's opening is unknown: leave it out
        weights = {name: w for name, w in weights.items() if name != "opening"}
    total = sum(weights.values())
    return sum(weight * parts[name] for name, weight in weights.items()) / total


def _square_overlap(first: frozenset[int], second: frozenset[int]) -> float:
    """Matching squares count 1, neighbouring squares 0.5."""
    if not first or not second:
        return 0.0
    score = 0.0
    for square in first:
        if square in second:
            score += 1
        elif any(chess.square_distance(square, other) == 1 for other in second):
            score += 0.5
    return score / max(len(first), len(second))


def _jaccard(first: frozenset, second: frozenset) -> float:
    if not first and not second:
        return 1.0
    return len(first & second) / len(first | second)


@lru_cache(maxsize=65536)
def _pawn_shape(both: Pawns) -> tuple[int, ...]:
    """Isolated, doubled and passed pawns for us, then for them."""
    shape = []
    for ours in (True, False):
        pawns, theirs = both if ours else both[::-1]
        files = [chess.square_file(square) for square in pawns]
        isolated = sum(
            1 for file in files if file - 1 not in files and file + 1 not in files
        )
        doubled = len(files) - len(set(files))
        passed = sum(1 for square in pawns if _passed_for(square, theirs, up=ours))
        shape += [isolated, doubled, passed]
    return tuple(shape)


def _passed_for(square: int, enemy_pawns: frozenset[int], up: bool) -> bool:
    file, rank = chess.square_file(square), chess.square_rank(square)
    for enemy in enemy_pawns:
        if abs(chess.square_file(enemy) - file) <= 1:
            enemy_rank = chess.square_rank(enemy)
            if (enemy_rank > rank) if up else (enemy_rank < rank):
                return False
    return True


def _is_passed(board: chess.Board, square: int, color: chess.Color) -> bool:
    enemy = frozenset(board.pieces(chess.PAWN, not color))
    return _passed_for(square, enemy, up=color == chess.WHITE)


def _is_retreat(board: chess.Board, move: chess.Move, piece: chess.Piece) -> bool:
    """A piece (not a pawn or king) stepping back towards its own side."""
    if piece.piece_type in (chess.PAWN, chess.KING) or board.is_capture(move):
        return False
    step = chess.square_rank(move.to_square) - chess.square_rank(move.from_square)
    return step < 0 if piece.color == chess.WHITE else step > 0


def _is_fork(after: chess.Board, square: int, mover: chess.Color) -> bool:
    """The moved piece attacks two targets worth more than it or undefended."""
    attacker = after.piece_at(square)
    if attacker is None:
        return False
    targets = 0
    for target in after.attacks(square):
        piece = after.piece_at(target)
        if piece is None or piece.color == mover:
            continue
        valuable = PIECE_VALUES[piece.piece_type] > PIECE_VALUES[attacker.piece_type]
        undefended = not after.is_attacked_by(not mover, target)
        if valuable or (undefended and piece.piece_type != chess.PAWN):
            targets += 1
    return targets >= 2


def _line_tactics(board: chess.Board) -> tuple[int, int]:
    """Count pins (incl. to the queen) and skewers by bishops, rooks and queens."""
    pins = skewers = 0
    directions = {
        chess.BISHOP: ((1, 1), (1, -1), (-1, 1), (-1, -1)),
        chess.ROOK: ((1, 0), (-1, 0), (0, 1), (0, -1)),
    }
    directions[chess.QUEEN] = directions[chess.BISHOP] + directions[chess.ROOK]
    for square, slider in board.piece_map().items():
        if slider.piece_type not in directions:
            continue
        for file_step, rank_step in directions[slider.piece_type]:
            hits = _first_two(board, square, file_step, rank_step)
            if len(hits) < 2 or any(p.color == slider.color for p in hits):
                continue
            front, back = (PIECE_VALUES[p.piece_type] for p in hits)
            if back > front and front < PIECE_VALUES[slider.piece_type] + 100:
                pins += 1
            elif front > back and front >= PIECE_VALUES[chess.QUEEN]:
                skewers += 1
    return pins, skewers


def _first_two(
    board: chess.Board, square: int, file_step: int, rank_step: int
) -> list[chess.Piece]:
    hits = []
    file, rank = chess.square_file(square), chess.square_rank(square)
    while len(hits) < 2:
        file, rank = file + file_step, rank + rank_step
        if not (0 <= file < 8 and 0 <= rank < 8):
            break
        piece = board.piece_at(chess.square(file, rank))
        if piece:
            hits.append(piece)
    return hits


def _is_pawn_storm(board: chess.Board, move: chess.Move, mover: chess.Color) -> bool:
    """A pawn advancing past the middle towards the enemy king's wing."""
    king = board.king(not mover)
    if king is None:
        return False
    rank = chess.square_rank(move.to_square)
    relative_rank = rank if mover == chess.WHITE else 7 - rank
    near_king = abs(chess.square_file(move.to_square) - chess.square_file(king)) <= 2
    return relative_rank >= 4 and near_king and not board.is_capture(move)


def _hanging(board: chess.Board, color: chess.Color) -> bool:
    for square, piece in board.piece_map().items():
        if piece.color != color or piece.piece_type in (chess.KING, chess.PAWN):
            continue
        if board.is_attacked_by(not color, square) and not board.is_attacked_by(
            color, square
        ):
            return True
    return False


def _centre_distance(square: int) -> int:
    return min(
        chess.square_distance(square, centre)
        for centre in (chess.D4, chess.E4, chess.D5, chess.E5)
    )


# Compact encodings, so the index can store millions of positions cheaply.
PHASE_CODES: dict[Phase, int] = {
    "early_middlegame": 1,
    "late_middlegame": 2,
    "endgame": 3,
}
SITUATIONS: tuple[Situation, ...] = (
    "fork",
    "pin",
    "skewer",
    "pawn_storm",
    "retreat",
    "check",
    "capture",
    "hanging_piece",
    "passed_pawn",
    "king_activity",
)


def situation_bits(found: frozenset[Situation]) -> int:
    return sum(1 << index for index, name in enumerate(SITUATIONS) if name in found)


@lru_cache(maxsize=65536)
def situations_from_bits(bits: int) -> frozenset[Situation]:
    return frozenset(
        name for index, name in enumerate(SITUATIONS) if bits & (1 << index)
    )


def material_code(position: PositionFeatures) -> int:
    """The ten counts (Q, R, B, N, P for us, then them), four bits each."""
    code = 0
    for count in position.material:
        code = (code << 4) | min(count, 15)
    return code


@lru_cache(maxsize=65536)
def material_from_code(code: int) -> tuple[int, ...]:
    return tuple((code >> (4 * shift)) & 15 for shift in range(9, -1, -1))


def material_bucket(position: PositionFeatures) -> int:
    """Queens, rooks and minor pieces per side: the first-pass filter."""
    q, r, b, n, _, tq, tr, tb, tn, _ = position.material
    code = 0
    for count in (q, tq, r, tr, b + n, tb + tn):
        code = (code << 3) | min(count, 7)
    return code


def pawn_bits(position: PositionFeatures, ours: bool) -> int:
    return sum(1 << square for square in position.squares(ours, chess.PAWN))


PIECE_LETTERS = "QRBNP"


def material_text(material: tuple[int, ...]) -> str:
    """'R+N+3P vs R+2P': the mover's material, then the opponent's."""

    def side(counts: tuple[int, ...]) -> str:
        parts = [
            (letter if count == 1 else f"{count}{letter}")
            for letter, count in zip(PIECE_LETTERS, counts)
            for _ in [None]
            if count
        ]
        return "+".join(parts) or "K"

    return f"{side(material[:5])} vs {side(material[5:])}"


def match_reasons(a: PositionFeatures, b: PositionFeatures) -> list[str]:
    """Why b is like a, in words for the coaching card."""
    reasons = []
    if a.phase == "endgame" and a.material == b.material:
        reasons.append(f"Same material: {material_text(a.material)}")
    shared = sorted(a.situations & b.situations, key=SITUATIONS.index)
    if shared:
        reasons.append("Also " + ", ".join(name.replace("_", " ") for name in shared))
    if pawn_similarity(a, b) >= 0.75:
        reasons.append("Similar pawn structure")
    if piece_similarity(a, b) >= 0.6:
        reasons.append("Pieces on similar squares")
    if a.eco and a.eco == b.eco:
        reasons.append(f"Same opening ({a.eco})")
    return reasons


@lru_cache(maxsize=65536)
def pawns_from_bits(ours: int, theirs: int) -> Pawns:
    def squares(bits: int) -> frozenset[int]:
        bits %= 1 << 64  # stored as signed 64-bit
        return frozenset(square for square in range(64) if bits >> square & 1)

    return squares(ours), squares(theirs)
