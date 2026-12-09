import assert from "node:assert/strict";
import { test } from "node:test";

import { gamePgn, moveLabel, replayGame } from "../app/game-replay.ts";

test("replays a game from the start, with an arrow for each move", () => {
  const positions = replayGame(["f3", "e5", "g4", "Qh4#"]);
  assert.equal(positions.length, 5);
  assert.equal(positions[0].san, null);
  assert.equal(positions[0].marks, undefined);
  assert.equal(positions[4].san, "Qh4#");
  assert.deepEqual(positions[4].marks.arrows, [{ from: "d8", to: "h4" }]);
  assert.equal(
    positions[4].fen,
    "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
  );
});

test("knight moves bend and captures mark the square", () => {
  const positions = replayGame(["e4", "d5", "exd5", "Nf6"]);
  assert.equal(positions[3].marks.captured, "d5");
  assert.equal(positions[4].marks.arrows[0].via, "g6");
});

test("stops at a move that can't be played", () => {
  assert.equal(replayGame(["e4", "Ke3", "e5"]).length, 2);
});

test("labels White's and Black's moves", () => {
  assert.equal(moveLabel(1, "e4"), "1. e4");
  assert.equal(moveLabel(2, "e5"), "1... e5");
  assert.equal(moveLabel(23, "O-O-O"), "12. O-O-O");
});

test("turns a cited game into PGN the analyzer can read", () => {
  const pgn = gamePgn({
    white: "Magnus Carlsen",
    black: 'Fabiano "Fab" Caruana',
    white_elo: 2830,
    black_elo: 0,
    event: "Norway Chess",
    year: "2019",
    result: "0-1",
    moves: ["f3", "e5", "g4", "Qh4#"],
  });
  assert.equal(
    pgn,
    [
      '[Event "Norway Chess"]',
      '[Date "2019.??.??"]',
      '[White "Magnus Carlsen"]',
      "[Black \"Fabiano 'Fab' Caruana\"]",
      '[Result "0-1"]',
      '[WhiteElo "2830"]',
      "",
      "1. f3 e5 2. g4 Qh4# 0-1",
      "",
    ].join("\n"),
  );
});
