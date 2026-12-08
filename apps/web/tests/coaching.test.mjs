import assert from "node:assert/strict";
import test from "node:test";

import {
  coachingRequest,
  fetchCoaching,
  formatTheme,
  loadRecentPassages,
  parseCoachingResponse,
  rememberPassages,
  saveRecentPassages,
} from "../app/coaching.ts";

const provenance = {
  engine_name: "Stockfish 19",
  requested_depth: 14,
  reported_depth: 14,
  search_duration_ms: 5,
  search_started_at: "2026-12-07T00:00:00+00:00",
};
const position = {
  ply: 4,
  move: "b8c6",
  fen_before: "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2",
  fen_after: "r1bqkbnr/pppp1ppp/2n5/4p3/6P1/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
  best_move_before: "d8h4",
  principal_variation_before: ["d8h4"],
  centipawn: null,
  evaluation_before: { centipawns: null, mate: -1 },
  evaluation_after: { centipawns: -50, mate: null },
  provenance_before: provenance,
  provenance_after: provenance,
};
const note = {
  headline: "Look for checks first.",
  what_went_wrong: "2... Nc6 missed mate.",
  better_idea: "2... Qh4# ends the game.",
  better_move: "d8h4",
  key_line: ["d8h4"],
  themes: ["missed_mate"],
  citations: [],
};

test("fills in the after-move line missing from older saved files", () => {
  const body = coachingRequest(position);
  assert.equal(body.best_move_after, null);
  assert.deepEqual(body.principal_variation_after, []);
  const full = coachingRequest({
    ...position,
    principal_variation_after: ["f1g2"],
  });
  assert.deepEqual(full.principal_variation_after, ["f1g2"]);
});

test("accepts a verified note or a withheld one", () => {
  const ok = { note, issues: [], attempts: 1, passages: [] };
  assert.deepEqual(parseCoachingResponse(ok), ok);
  const withheld = {
    note: null,
    issues: [{ code: "unverified_move_in_text", detail: "x" }],
    attempts: 2,
    passages: [],
  };
  assert.deepEqual(parseCoachingResponse(withheld), withheld);
});

test("rejects malformed responses", () => {
  assert.throws(() => parseCoachingResponse({ note: { headline: 1 } }));
  assert.throws(() => parseCoachingResponse(null));
});

test("explains a missing API key", async () => {
  const fakeFetch = async () => new Response("{}", { status: 503 });
  await assert.rejects(fetchCoaching(position, fakeFetch), /DEEPSEEK_API_KEY/);
});

test("posts the position and parses the reply", async () => {
  let sent;
  const fakeFetch = async (url, init) => {
    sent = { url, body: JSON.parse(init.body) };
    return Response.json({ note, issues: [], attempts: 1, passages: [] });
  };
  const result = await fetchCoaching(position, fakeFetch, ["P1"]);
  assert.equal(result.note.better_move, "d8h4");
  assert.match(sent.url, /\/api\/v1\/coach$/);
  assert.equal(sent.body.move, "b8c6");
  assert.deepEqual(sent.body.recent_passage_ids, ["P1"]);
});

test("formats theme names", () => {
  assert.equal(formatTheme("missed_mate"), "Missed mate");
});

test("parses cited passages and tolerates older replies without them", () => {
  const passages = [
    { id: "P1", text: "Checks first.", source: "TempoLab notes" },
  ];
  const parsed = parseCoachingResponse({
    note,
    issues: [],
    attempts: 1,
    passages,
  });
  assert.deepEqual(parsed.passages, passages);
  const older = parseCoachingResponse({ note, issues: [], attempts: 1 });
  assert.deepEqual(older.passages, []);
  assert.throws(() =>
    parseCoachingResponse({
      note,
      issues: [],
      attempts: 1,
      passages: [{ id: 1 }],
    }),
  );
});

test("remembers recently cited passages, newest last, capped at 30", () => {
  assert.deepEqual(rememberPassages(["a", "b"], ["b", "c"]), ["a", "b", "c"]);
  const many = Array.from({ length: 40 }, (_, i) => `p${i}`);
  const kept = rememberPassages(many, ["new"]);
  assert.equal(kept.length, 30);
  assert.equal(kept.at(-1), "new");
});

test("stores history in localStorage-like storage and survives bad data", () => {
  const data = new Map();
  const storage = {
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
  };
  assert.deepEqual(loadRecentPassages(storage), []);
  saveRecentPassages(storage, ["P1", "P2"]);
  assert.deepEqual(loadRecentPassages(storage), ["P1", "P2"]);
  data.set("tempolab.recentPassages", "{not json");
  assert.deepEqual(loadRecentPassages(storage), []);
  assert.deepEqual(loadRecentPassages(undefined), []);
});
