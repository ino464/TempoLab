import assert from "node:assert/strict";
import test from "node:test";

import { formatEvaluation } from "../app/evaluation.ts";

const start = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";
const foolsMate =
  "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3";

test("formats positive, negative, zero, and unavailable scores", () => {
  assert.equal(
    formatEvaluation({ centipawns: 27, mate: null }, start),
    "+0.27",
  );
  assert.equal(
    formatEvaluation({ centipawns: -74, mate: null }, start),
    "-0.74",
  );
  assert.equal(formatEvaluation({ centipawns: 0, mate: null }, start), "0.00");
  assert.equal(
    formatEvaluation({ centipawns: null, mate: null }, start),
    "Unavailable",
  );
});

test("describes mate from White's perspective", () => {
  assert.equal(
    formatEvaluation({ centipawns: null, mate: 3 }, start),
    "White has mate in 3",
  );
  assert.equal(
    formatEvaluation({ centipawns: null, mate: -1 }, start),
    "Black has mate in 1",
  );
  assert.equal(
    formatEvaluation({ centipawns: null, mate: 0 }, foolsMate),
    "Black wins by checkmate",
  );
  assert.equal(
    formatEvaluation({ centipawns: null, mate: 0 }, start),
    "Checkmate (winner unavailable)",
  );
});

test("the eval bar leans towards whoever is winning", async () => {
  const { whiteWinChance, shortEvaluation } =
    await import("../app/evaluation.ts");
  assert.equal(whiteWinChance({ centipawns: 0, mate: null }, start), 50);
  assert.ok(whiteWinChance({ centipawns: 300, mate: null }, start) > 75);
  assert.ok(whiteWinChance({ centipawns: -300, mate: null }, start) < 25);
  assert.equal(whiteWinChance({ centipawns: null, mate: 3 }, start), 100);
  assert.equal(whiteWinChance({ centipawns: null, mate: -2 }, start), 0);
  assert.equal(whiteWinChance({ centipawns: null, mate: 0 }, foolsMate), 0);
  assert.equal(shortEvaluation({ centipawns: 40, mate: null }), "+0.4");
  assert.equal(shortEvaluation({ centipawns: -210, mate: null }), "-2.1");
  assert.equal(shortEvaluation({ centipawns: -3, mate: null }), "0.0");
  assert.equal(shortEvaluation({ centipawns: null, mate: -4 }), "M4");
});
