import { Chess, type Square } from "chess.js";

/** `via` is the corner of a knight's L, so its arrow bends like the move. */
export type Arrow = { from: string; to: string; via?: string };

export type BoardMarks = {
  /** Yellow arrows: the move, plus the rook's move when castling. */
  arrows: Arrow[];
  /** The square of the piece being taken (differs from `to` en passant). */
  captured: string | null;
};

const NO_MARKS: BoardMarks = { arrows: [], captured: null };

/** Arrows and capture square for a UCI move played from `fen`. */
export function moveMarks(fen: string, uci: string): BoardMarks {
  let move;
  try {
    move = new Chess(fen).move({
      from: uci.slice(0, 2),
      to: uci.slice(2, 4),
      ...(uci.length === 5 ? { promotion: uci[4] } : {}),
    });
  } catch {
    return NO_MARKS;
  }

  const arrows: Arrow[] = [
    move.piece === "n"
      ? { from: move.from, to: move.to, via: knightCorner(move.from, move.to) }
      : { from: move.from, to: move.to },
  ];
  const rank = move.from[1];
  if (move.isKingsideCastle())
    arrows.push({ from: `h${rank}`, to: `f${rank}` });
  if (move.isQueensideCastle())
    arrows.push({ from: `a${rank}`, to: `d${rank}` });

  let captured: string | null = null;
  if (move.isEnPassant()) captured = `${move.to[0]}${move.from[1]}`;
  else if (move.captured) captured = move.to;

  return { arrows, captured };
}

/** Where a knight's L turns: two squares along the long side, then one. */
function knightCorner(from: string, to: string): string {
  const fileDistance = Math.abs(from.charCodeAt(0) - to.charCodeAt(0));
  return fileDistance === 2 ? `${to[0]}${from[1]}` : `${from[0]}${to[1]}`;
}

/** The square of the king that is in check in `fen`, if any. */
export function checkedKing(fen: string): string | null {
  try {
    const board = new Chess(fen);
    if (!board.inCheck()) return null;
    const [square] = board.findPiece({ type: "k", color: board.turn() });
    return (square as Square | undefined) ?? null;
  } catch {
    return null;
  }
}
