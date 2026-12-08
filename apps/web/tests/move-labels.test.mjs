import assert from "node:assert/strict";
import test from "node:test";

import {
  firstMoveToReview,
  isMoveLabel,
  labelCounts,
  labelOf,
} from "../app/move-labels.ts";

const moves = [
  { ply: 1, classification: "good" },
  { ply: 2, classification: "mistake" },
  { ply: 3, classification: "great" },
  { ply: 4, classification: "blunder" },
  { ply: 5 },
];

test("recognizes labels", () => {
  assert.ok(isMoveLabel("brilliant"));
  assert.ok(!isMoveLabel("inaccuracy"));
});

test("moves from older saved files count as good", () => {
  assert.equal(labelOf({ ply: 5 }), "good");
});

test("counts labels per player", () => {
  assert.deepEqual(labelCounts(moves, "white"), {
    brilliant: 0,
    great: 1,
    good: 2,
    mistake: 0,
    blunder: 0,
  });
  assert.equal(labelCounts(moves, "black").blunder, 1);
});

test("opens the first blunder, then the first mistake, then move 1", () => {
  assert.equal(firstMoveToReview(moves), 4);
  assert.equal(firstMoveToReview(moves.slice(0, 3)), 2);
  assert.equal(firstMoveToReview([{ ply: 1 }]), 1);
  assert.equal(firstMoveToReview([]), null);
});
