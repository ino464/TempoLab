import assert from "node:assert/strict";
import test from "node:test";

import {
  COACH_URL,
  coachingRequest,
  fetchCoaching,
  formatPuzzleTheme,
  formatTheme,
  loadRecentPassages,
  moverRating,
  numberedMoves,
  parseCoachingResponse,
  playerRatings,
  openingCode,
  rememberPassages,
  shownIds,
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
  const ok = {
    kind: "mistake",
    note,
    explanation: null,
    issues: [],
    attempts: 1,
    passages: [],
    games: [],
    puzzles: [],
  };
  assert.deepEqual(parseCoachingResponse(ok), ok);
  const withheld = {
    kind: "mistake",
    note: null,
    explanation: null,
    issues: [{ code: "unverified_move_in_text", detail: "x" }],
    attempts: 2,
    passages: [],
    games: [],
    puzzles: [],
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

const game = {
  id: "G7",
  white: "Magnus Carlsen",
  black: "Fabiano Caruana",
  white_elo: 2830,
  black_elo: 2800,
  event: "Norway Chess",
  year: "2019",
  result: "0-1",
  next_move: "d8h4",
  ply: 3,
  moves: ["f3", "e5", "g4", "Qh4#"],
};

test("parses cited master games and tolerates older replies without them", () => {
  const reply = { note, issues: [], attempts: 1, passages: [], games: [game] };
  assert.deepEqual(parseCoachingResponse(reply).games, [
    { ...game, match: "exact", similarity: null, reasons: [] },
  ]);
  const older = parseCoachingResponse({ note, issues: [], attempts: 1 });
  assert.deepEqual(older.games, []);
  assert.throws(() =>
    parseCoachingResponse({ ...reply, games: [{ ...game, ply: "3" }] }),
  );
});

test("numbers a game's moves and marks the master's move", () => {
  assert.deepEqual(numberedMoves(game.moves, game.ply), [
    { text: "1. f3", highlight: false },
    { text: "e5", highlight: false },
    { text: "2. g4", highlight: false },
    { text: "Qh4#", highlight: true },
  ]);
});

const puzzle = {
  id: "00abc",
  fen: "8/8/8/8/8/8/8/8 w - - 0 1",
  solution: ["d8h4"],
  rating: 1450,
  themes: ["mateIn1", "discoveredAttack"],
  url: "https://lichess.org/training/00abc",
  solver: "black",
};

test("parses practice puzzles and tolerates older replies without them", () => {
  const reply = { note, issues: [], attempts: 1, puzzles: [puzzle] };
  assert.deepEqual(parseCoachingResponse(reply).puzzles, [puzzle]);
  assert.deepEqual(
    parseCoachingResponse({ note, issues: [], attempts: 1 }).puzzles,
    [],
  );
  assert.throws(() =>
    parseCoachingResponse({ ...reply, puzzles: [{ ...puzzle, solver: "x" }] }),
  );
});

test("remembers cited sources and shown puzzles", () => {
  const result = parseCoachingResponse({
    note: { ...note, citations: ["P1", "G7"] },
    issues: [],
    attempts: 1,
    puzzles: [puzzle],
  });
  assert.deepEqual(shownIds(result), ["P1", "G7", "00abc"]);
});

test("formats Lichess puzzle themes", () => {
  assert.equal(formatPuzzleTheme("mateIn1"), "Mate in 1");
  assert.equal(formatPuzzleTheme("discoveredAttack"), "Discovered attack");
  assert.equal(formatPuzzleTheme("attackingF2F7"), "Attacking f2 f7");
});

test("parses an explanation of a good move", () => {
  const explanation = {
    headline: "1. e4 takes the center.",
    idea: "It frees your bishop and queen.",
    what_next: "After 1... e5 2. Nf3 you attack the pawn.",
    key_line: ["e7e5", "g1f3"],
    themes: ["development"],
    citations: ["G7"],
  };
  const result = parseCoachingResponse({
    kind: "explanation",
    note: null,
    explanation,
    issues: [],
    attempts: 1,
  });
  assert.equal(result.kind, "explanation");
  assert.deepEqual(result.explanation, explanation);
  assert.deepEqual(shownIds(result), ["G7"]);
  assert.throws(() =>
    parseCoachingResponse({
      kind: "explanation",
      explanation: { headline: "x" },
      issues: [],
      attempts: 1,
    }),
  );
});

test("older replies without a kind are mistakes", () => {
  const result = parseCoachingResponse({ note, issues: [], attempts: 1 });
  assert.equal(result.kind, "mistake");
  assert.equal(result.explanation, null);
});

test("reads player ratings from PGN headers", () => {
  const pgn = '[White "A"]\n[WhiteElo "1834"]\n[BlackElo "?"]\n\n1. e4 *';
  const ratings = playerRatings(pgn);
  assert.deepEqual(ratings, { white: 1834, black: null });
  assert.equal(moverRating(ratings, 1), 1834);
  assert.equal(moverRating(ratings, 2), null);
  assert.deepEqual(playerRatings("1. e4 e5 *"), { white: null, black: null });
});

test("sends the mover's rating for puzzle difficulty", () => {
  const body = coachingRequest(position, [], 1834);
  assert.equal(body.player_rating, 1834);
  assert.equal(coachingRequest(position).player_rating, null);
});

test("talks to the local backend unless NEXT_PUBLIC_API_URL is set", () => {
  assert.equal(
    COACH_URL,
    `${process.env.NEXT_PUBLIC_API_URL?.replace(/\/+$/, "") || "http://127.0.0.1:8000"}/api/v1/coach`,
  );
});

test("shows the backend's message when coaching is rate limited", async () => {
  const limited = async () =>
    new Response(JSON.stringify({ detail: "Try again later, please." }), {
      status: 429,
    });
  await assert.rejects(
    fetchCoaching(position, limited),
    /Try again later, please\./,
  );
  const bare = async () => new Response("oops", { status: 429 });
  await assert.rejects(fetchCoaching(position, bare), /coaching limit/);
});

test("parses similar-position games with their reasons", () => {
  const similar = {
    ...game,
    match: "similar",
    similarity: 0.72,
    reasons: ["Same material (R+2P vs R+P)", "Similar pawn structure"],
  };
  const reply = { note, issues: [], attempts: 1, games: [similar] };
  assert.deepEqual(parseCoachingResponse(reply).games, [similar]);
  assert.throws(() =>
    parseCoachingResponse({
      ...reply,
      games: [{ ...similar, match: "close" }],
    }),
  );
  assert.throws(() =>
    parseCoachingResponse({ ...reply, games: [{ ...similar, reasons: "x" }] }),
  );
});

test("sends the opening code from the ECO header", () => {
  assert.equal(openingCode('[ECO "C88"]\n\n1. e4 e5 *'), "C88");
  assert.equal(openingCode('[ECO "?"]\n\n1. e4 *'), null);
  assert.equal(openingCode("1. e4 *"), null);
  assert.equal(coachingRequest(position, [], null, "B12").eco, "B12");
  assert.equal(coachingRequest(position).eco, null);
});
