import assert from "node:assert/strict";
import { test } from "node:test";

import { checkedKing, moveMarks } from "../app/board-marks.ts";

const START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

test("an ordinary move gets one arrow and no capture", () => {
  assert.deepEqual(moveMarks(START, "e2e4"), {
    arrows: [{ from: "e2", to: "e4" }],
    captured: null,
  });
});

test("a capture marks the taken piece's square", () => {
  const fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2";
  assert.equal(moveMarks(fen, "e4d5").captured, "d5");
});

test("en passant marks the pawn beside, not the empty target square", () => {
  const fen = "rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3";
  assert.equal(moveMarks(fen, "e5f6").captured, "f5");
});

test("castling draws arrows for the king and the rook", () => {
  const fen = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1";
  assert.deepEqual(moveMarks(fen, "e1g1").arrows, [
    { from: "e1", to: "g1" },
    { from: "h1", to: "f1" },
  ]);
  assert.deepEqual(moveMarks(fen.replace(" w ", " b "), "e8c8").arrows, [
    { from: "e8", to: "c8" },
    { from: "a8", to: "d8" },
  ]);
});

test("knight arrows bend in an L, long side first", () => {
  assert.deepEqual(moveMarks(START, "g1f3").arrows, [
    { from: "g1", to: "f3", via: "g3" },
  ]);
  const fen = "rnbqkbnr/pppppppp/8/8/8/5N2/PPPPPPPP/RNBQKB1R w KQkq - 0 1";
  assert.deepEqual(moveMarks(fen, "f3h4").arrows, [
    { from: "f3", to: "h4", via: "h3" },
  ]);
});

test("illegal moves get no marks", () => {
  assert.deepEqual(moveMarks(START, "e2e5"), { arrows: [], captured: null });
});

test("finds the king in check", () => {
  const mated = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3";
  assert.equal(checkedKing(mated), "e1");
  assert.equal(checkedKing(START), null);
});
