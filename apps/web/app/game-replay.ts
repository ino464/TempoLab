import { Chess } from "chess.js";

import { moveMarks, type BoardMarks } from "./board-marks.ts";

/** One position of a replayed game: after `san` was played (none at the start). */
export type ReplayedPosition = {
  fen: string;
  san: string | null;
  /** Arrow for the move just played, like a last-move highlight. */
  marks: BoardMarks | undefined;
};

/**
 * Every position of a game given in SAN, starting with the initial one.
 * Stops at the first move that can't be played, so a damaged game still
 * shows everything up to that point.
 */
export function replayGame(moves: string[]): ReplayedPosition[] {
  const chess = new Chess();
  const positions: ReplayedPosition[] = [
    { fen: chess.fen(), san: null, marks: undefined },
  ];
  for (const san of moves) {
    const before = chess.fen();
    let move;
    try {
      move = chess.move(san);
    } catch {
      break;
    }
    positions.push({
      fen: chess.fen(),
      san: move.san,
      marks: moveMarks(before, move.lan),
    });
  }
  return positions;
}

/** "12. Nf3" for White's moves, "12... Nf6" for Black's (ply counts from 1). */
export function moveLabel(ply: number, san: string): string {
  const number = Math.ceil(ply / 2);
  return ply % 2 === 1 ? `${number}. ${san}` : `${number}... ${san}`;
}

type PgnGame = {
  white: string;
  black: string;
  white_elo: number;
  black_elo: number;
  event: string;
  year: string;
  result: string;
  moves: string[];
};

/** A cited master game as PGN text, ready to analyze like an uploaded game. */
export function gamePgn(game: PgnGame): string {
  const tag = (name: string, value: string) =>
    `[${name} "${value.replaceAll("\\", "").replaceAll('"', "'")}"]`;
  const year = /^\d{4}$/.test(game.year) ? game.year : "????";
  const headers = [
    tag("Event", game.event),
    tag("Date", `${year}.??.??`),
    tag("White", game.white),
    tag("Black", game.black),
    tag("Result", game.result),
    ...(game.white_elo > 0 ? [tag("WhiteElo", String(game.white_elo))] : []),
    ...(game.black_elo > 0 ? [tag("BlackElo", String(game.black_elo))] : []),
  ];
  const moves = game.moves.map((san, ply) =>
    ply % 2 === 0 ? `${ply / 2 + 1}. ${san}` : san,
  );
  return `${headers.join("\n")}\n\n${[...moves, game.result].join(" ")}\n`;
}
