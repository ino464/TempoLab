import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ANALYZE_STREAM_URL,
  readAnalysisStream,
} from "../app/analysis-stream.ts";

function streamOf(chunks) {
  const encoder = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

const lines = (...events) => events.map((e) => JSON.stringify(e) + "\n");

test("collects moves and reports progress until done", async () => {
  const progress = [];
  const result = await readAnalysisStream(
    streamOf(
      lines(
        { type: "start", total: 2 },
        { type: "move", move: { ply: 1 } },
        { type: "move", move: { ply: 2 } },
        { type: "done", critical_positions: [{ ply: 2 }] },
      ),
    ),
    (p) => progress.push(p),
  );
  assert.deepEqual(result, {
    analysis: [{ ply: 1 }, { ply: 2 }],
    critical_positions: [{ ply: 2 }],
  });
  assert.deepEqual(progress, [
    { done: 0, total: 2 },
    { done: 1, total: 2 },
    { done: 2, total: 2 },
  ]);
});

test("handles lines split across chunks", async () => {
  const text = lines(
    { type: "start", total: 1 },
    { type: "move", move: { ply: 1 } },
    { type: "done", critical_positions: [] },
  ).join("");
  const chunks = [text.slice(0, 7), text.slice(7, 40), text.slice(40)];
  const result = await readAnalysisStream(streamOf(chunks));
  assert.equal(result.analysis.length, 1);
});

test("throws the server's error detail", async () => {
  await assert.rejects(
    readAnalysisStream(
      streamOf(
        lines(
          { type: "start", total: 3 },
          { type: "error", detail: "Analysis failed partway." },
        ),
      ),
    ),
    /Analysis failed partway/,
  );
});

test("throws if the stream ends without finishing", async () => {
  await assert.rejects(
    readAnalysisStream(streamOf(lines({ type: "start", total: 3 }))),
    /closed before the analysis finished/,
  );
});

test("streams from the configured backend", () => {
  assert.match(ANALYZE_STREAM_URL, /\/api\/v1\/analyze\/stream$/);
});
