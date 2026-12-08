import { API_BASE_URL } from "./config.ts";
import type { AnalysisResponse, CriticalPosition } from "./saved-analysis.ts";

/**
 * The analyzer sends one JSON line per move as Stockfish finishes it, so long
 * games aren't cut off by hosts that close silent requests (Fly.io: 60s).
 */
export const ANALYZE_STREAM_URL = `${API_BASE_URL}/api/v1/analyze/stream`;

export type AnalysisProgress = { done: number; total: number };

type AnalysisEvent =
  | { type: "start"; total: number }
  | { type: "move"; move: CriticalPosition }
  | { type: "done"; critical_positions: CriticalPosition[] }
  | { type: "error"; detail: string };

function parseEvent(line: string): AnalysisEvent {
  const event: unknown = JSON.parse(line);
  if (!event || typeof event !== "object" || !("type" in event)) {
    throw new Error("The analysis service sent an unexpected reply.");
  }
  return event as AnalysisEvent;
}

/** Reads the analysis stream, reporting progress, until the last move. */
export async function readAnalysisStream(
  body: ReadableStream<Uint8Array>,
  onProgress: (progress: AnalysisProgress) => void = () => {},
): Promise<AnalysisResponse> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const analysis: CriticalPosition[] = [];
  let total = 0;
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const lines = buffer.split("\n");
    buffer = done ? "" : (lines.pop() ?? "");

    for (const line of lines) {
      if (!line.trim()) continue;
      const event = parseEvent(line);
      if (event.type === "start") {
        total = event.total;
        onProgress({ done: 0, total });
      } else if (event.type === "move") {
        analysis.push(event.move);
        onProgress({ done: analysis.length, total });
      } else if (event.type === "done") {
        return { analysis, critical_positions: event.critical_positions };
      } else if (event.type === "error") {
        throw new Error(event.detail);
      }
    }
    if (done) break;
  }
  throw new Error("The connection closed before the analysis finished.");
}
