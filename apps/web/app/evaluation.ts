import { Chess } from "chess.js";

export type EngineEvaluation = {
  centipawns: number | null;
  mate: number | null;
};

/** Describe an engine score, which is always from White's perspective. */
export function formatEvaluation(score: EngineEvaluation, fen: string): string {
  if (score.mate !== null) {
    if (score.mate === 0) {
      try {
        const board = new Chess(fen);
        if (board.isCheckmate()) {
          return `${board.turn() === "w" ? "Black" : "White"} wins by checkmate`;
        }
      } catch {
        // An invalid FEN cannot establish which side won.
      }
      return "Checkmate (winner unavailable)";
    }

    const side = score.mate > 0 ? "White" : "Black";
    return `${side} has mate in ${Math.abs(score.mate)}`;
  }

  if (score.centipawns === null) return "Unavailable";
  const pawns = (score.centipawns / 100).toFixed(2);
  return score.centipawns > 0 ? `+${pawns}` : pawns;
}

/** White's winning chances from 0 to 100 (Lichess's formula), for the eval bar. */
export function whiteWinChance(score: EngineEvaluation, fen: string): number {
  if (score.mate !== null) {
    if (score.mate === 0) {
      try {
        const board = new Chess(fen);
        if (board.isCheckmate()) return board.turn() === "w" ? 0 : 100;
      } catch {
        // An invalid FEN cannot establish which side won.
      }
      return 50;
    }
    return score.mate > 0 ? 100 : 0;
  }
  if (score.centipawns === null) return 50;
  return 50 + 50 * (2 / (1 + Math.exp(-0.00368208 * score.centipawns)) - 1);
}

/** A short score for the eval bar, from White's side: "+0.4", "-2.1", "M3". */
export function shortEvaluation(score: EngineEvaluation): string {
  if (score.mate !== null) {
    return score.mate === 0 ? "#" : `M${Math.abs(score.mate)}`;
  }
  if (score.centipawns === null) return "–";
  if (Math.abs(score.centipawns) < 5) return "0.0";
  const pawns = (score.centipawns / 100).toFixed(1);
  return score.centipawns > 0 ? `+${pawns}` : pawns;
}
