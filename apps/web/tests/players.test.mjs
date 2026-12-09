import assert from "node:assert/strict";
import { test } from "node:test";

import { players } from "../app/players.ts";

test("reads names and ratings from the PGN headers", () => {
  const pgn =
    '[White "Garry Kasparov"]\n[Black "Veselin Topalov"]\n[WhiteElo "2812"]\n[BlackElo "2700"]\n\n1. e4 *';
  assert.deepEqual(players(pgn), {
    white: { name: "Garry Kasparov", elo: 2812 },
    black: { name: "Veselin Topalov", elo: 2700 },
  });
});

test("falls back to White and Black without headers", () => {
  assert.deepEqual(players('[White "?"]\n\n1. e4 *'), {
    white: { name: "White", elo: null },
    black: { name: "Black", elo: null },
  });
});
