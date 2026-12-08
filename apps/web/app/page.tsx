"use client";

import Image from "next/image";
import { useEffect, useId, useMemo, useState, type ChangeEvent } from "react";

import {
  ANALYZE_STREAM_URL,
  readAnalysisStream,
  type AnalysisProgress,
} from "./analysis-stream";
import {
  fetchCoaching,
  shownIds,
  loadRecentPassages,
  moverRating,
  playerRatings,
  rememberPassages,
  saveRecentPassages,
  type CoachingState,
} from "./coaching";
import { checkedKing, moveMarks, type BoardMarks } from "./board-marks";
import { CoachingPanel } from "./coaching-panel";
import { API_BASE_URL } from "./config";
import { formatEvaluation } from "./evaluation";
import {
  firstMoveToReview,
  LABEL_STYLES,
  labelCounts,
  labelOf,
  MOVE_LABELS,
  type MoveLabel,
} from "./move-labels";
import {
  parseSavedAnalysis,
  type AnalysisResponse,
  type CriticalPosition,
  type EngineProvenance,
  type SavedAnalysis,
} from "./saved-analysis";
import { formatGameMove, replayVariation } from "./variation";

const pieces: Record<string, string> = {
  K: "♔",
  Q: "♕",
  R: "♖",
  B: "♗",
  N: "♘",
  P: "♙",
  k: "♚",
  q: "♛",
  r: "♜",
  b: "♝",
  n: "♞",
  p: "♟",
};

function SearchDetails({
  label,
  provenance,
}: {
  label: string;
  provenance: EngineProvenance;
}) {
  return (
    <div>
      <h4 className="font-semibold">{label}</h4>
      <p>Engine: {provenance.engine_name}</p>
      <p>Requested depth: {provenance.requested_depth}</p>
      <p>Reported depth: {provenance.reported_depth ?? "Not reported"}</p>
      <p>Search duration: {provenance.search_duration_ms} ms</p>
      <p>
        Search started:{" "}
        <time dateTime={provenance.search_started_at}>
          {provenance.search_started_at}
        </time>
      </p>
    </div>
  );
}

function MoveBadge({ label }: { label: MoveLabel }) {
  const style = LABEL_STYLES[label];
  return (
    <>
      {style.symbol && (
        <span
          aria-hidden="true"
          title={style.name}
          className={`ml-0.5 inline-block font-bold ${style.className}`}
        >
          {style.symbol}
        </span>
      )}
      <span className="sr-only"> ({style.name})</span>
    </>
  );
}

/** Board coordinates (0-8, White at the bottom) of a square's centre. */
function squareCentre(square: string): [number, number] {
  return ["abcdefgh".indexOf(square[0]) + 0.5, 8.5 - Number(square[1])];
}

function MoveArrows({ arrows }: { arrows: BoardMarks["arrows"] }) {
  const markerId = useId();
  return (
    <svg
      viewBox="0 0 8 8"
      className="pointer-events-none absolute inset-0 h-full w-full"
      aria-hidden="true"
    >
      <defs>
        <marker
          id={markerId}
          markerWidth="3"
          markerHeight="3"
          refX="1.5"
          refY="1.5"
          orient="auto"
        >
          <path d="M0,0 L3,1.5 L0,3 z" fill="#facc15" />
        </marker>
      </defs>
      {arrows.map(({ from, to, via }) => {
        const points = [from, ...(via ? [via] : []), to].map(squareCentre);
        // Stop short so the arrowhead's tip lands on the square's centre.
        const [x1, y1] = points[points.length - 2];
        const [x2, y2] = points[points.length - 1];
        const length = Math.hypot(x2 - x1, y2 - y1);
        const end = (length - 0.3) / length;
        points[points.length - 1] = [
          x1 + (x2 - x1) * end,
          y1 + (y2 - y1) * end,
        ];
        return (
          <polyline
            key={`${from}${to}`}
            points={points.map((point) => point.join(",")).join(" ")}
            fill="none"
            stroke="#facc15"
            strokeLinejoin="round"
            strokeWidth="0.2"
            strokeLinecap="round"
            opacity="0.9"
            markerEnd={`url(#${markerId})`}
          />
        );
      })}
    </svg>
  );
}

function Chessboard({ fen, marks }: { fen: string; marks?: BoardMarks }) {
  const ranks = fen.split(" ")[0].split("/");
  const squares = ranks.flatMap((rank) =>
    Array.from(rank).flatMap((character) =>
      /^[1-8]$/.test(character)
        ? Array<string | null>(Number(character)).fill(null)
        : [character],
    ),
  );

  if (ranks.length !== 8 || squares.length !== 64) {
    return <p>Unable to display this position.</p>;
  }
  const check = checkedKing(fen);

  return (
    <div
      role="img"
      aria-label={`Chessboard, White at the bottom. Position: ${fen}`}
      className="relative grid aspect-square w-full max-w-sm grid-cols-8 grid-rows-8 border border-neutral-500"
    >
      {squares.map((piece, index) => {
        const dark = (Math.floor(index / 8) + (index % 8)) % 2 === 1;
        const square = `${"abcdefgh"[index % 8]}${8 - Math.floor(index / 8)}`;
        const colour =
          square === marks?.captured
            ? "bg-red-400"
            : dark
              ? "bg-neutral-400"
              : "bg-neutral-100";
        return (
          <div
            key={square}
            aria-hidden="true"
            className={`relative flex items-center justify-center text-3xl text-black sm:text-4xl ${colour}`}
          >
            {square === check && (
              <span className="absolute inset-[8%] rounded-full bg-[radial-gradient(circle,rgba(239,68,68,0.95)_30%,rgba(239,68,68,0)_72%)]" />
            )}
            <span className="relative">{piece ? pieces[piece] : null}</span>
          </div>
        );
      })}
      {marks && marks.arrows.length > 0 && <MoveArrows arrows={marks.arrows} />}
    </div>
  );
}

export default function Home() {
  const [pgn, setPgn] = useState("");

  // The backend stops when idle; wake it now so the first analysis is fast.
  useEffect(() => {
    fetch(`${API_BASE_URL}/health`, { mode: "no-cors" }).catch(() => {});
  }, []);
  const [positions, setPositions] = useState<CriticalPosition[] | null>(null);
  const [gameMoves, setGameMoves] = useState<CriticalPosition[] | null>(null);
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [replayIndex, setReplayIndex] = useState(0);
  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState<AnalysisProgress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [imported, setImported] = useState(false);
  const [coaching, setCoaching] = useState<Record<number, CoachingState>>({});

  async function requestCoaching(position: CriticalPosition) {
    const ply = position.ply;
    setCoaching((current) => ({ ...current, [ply]: { status: "loading" } }));
    let next: CoachingState;
    try {
      const recent = loadRecentPassages(window.localStorage);
      const rating = moverRating(playerRatings(pgn), position.ply);
      const result = await fetchCoaching(position, fetch, recent, rating);
      saveRecentPassages(
        window.localStorage,
        rememberPassages(recent, shownIds(result)),
      );
      next = { status: "done", result };
    } catch (error) {
      next = {
        status: "error",
        message:
          error instanceof Error
            ? error.message
            : "Coaching failed unexpectedly.",
      };
    }
    setCoaching((current) => ({ ...current, [ply]: next }));
  }

  function showResult(result: AnalysisResponse) {
    setGameMoves(result.analysis);
    setPositions(result.critical_positions);
    setCoaching({});
    setSelectedPly(firstMoveToReview(result.analysis));
    setReplayIndex(0);
  }

  function saveAnalysis() {
    if (!gameMoves || !positions) return;
    const saved: SavedAnalysis = {
      format: "tempolab-analysis",
      version: 1,
      pgn,
      result: { analysis: gameMoves, critical_positions: positions },
    };
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(saved, null, 2)], { type: "application/json" }),
    );
    const link = document.createElement("a");
    link.href = url;
    link.download = "tempolab-analysis.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function openAnalysis(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    try {
      if (file.size > 5 * 1024 * 1024)
        throw new Error("Analysis file must be 5 MB or smaller.");
      const saved = parseSavedAnalysis(await file.text());
      setPgn(saved.pgn);
      showResult(saved.result);
      setImported(true);
      setError(null);
    } catch (error) {
      setError(
        error instanceof Error
          ? error.message
          : "Could not open the analysis file.",
      );
    }
  }

  async function handleAnalyze() {
    setLoading(true);
    setProgress(null);
    setError(null);
    setPositions(null);
    setGameMoves(null);
    setSelectedPly(null);
    setReplayIndex(0);
    setImported(false);

    try {
      const response = await fetch(ANALYZE_STREAM_URL, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ pgn }),
      });

      if (!response.ok) {
        const body: unknown = await response.json().catch(() => null);
        const detail =
          body && typeof body === "object" && "detail" in body
            ? body.detail
            : null;
        throw new Error(
          typeof detail === "string"
            ? detail
            : `Analysis failed (HTTP ${response.status}).`,
        );
      }

      if (!response.body) {
        throw new Error("The analysis service sent no data.");
      }
      showResult(await readAnalysisStream(response.body, setProgress));
    } catch (error) {
      setError(
        error instanceof TypeError
          ? "Could not connect to the analysis service. Check that the backend is running."
          : error instanceof Error
            ? error.message
            : "An unexpected error occurred.",
      );
    } finally {
      setLoading(false);
    }
  }

  const selectedPosition = gameMoves?.find(
    (position) => position.ply === selectedPly,
  );
  const replay = useMemo(
    () =>
      selectedPosition
        ? replayVariation(
            selectedPosition.fen_before,
            selectedPosition.principal_variation_before,
          )
        : null,
    [selectedPosition],
  );

  return (
    <main className="mx-auto flex w-full max-w-2xl flex-col gap-4 p-6">
      <h1>
        <Image
          src="/wordmark.svg"
          alt="TempoLab"
          width={195}
          height={48}
          priority
        />
      </h1>

      <label htmlFor="pgn">Game PGN</label>
      <textarea
        id="pgn"
        value={pgn}
        onChange={(event) => {
          setPgn(event.target.value);
          setPositions(null);
          setGameMoves(null);
          setSelectedPly(null);
          setReplayIndex(0);
          setError(null);
          setImported(false);
          setCoaching({});
        }}
        placeholder="Paste your PGN here..."
        rows={10}
        disabled={loading}
        className="w-full resize-y border p-3"
      />

      <button
        type="button"
        onClick={handleAnalyze}
        disabled={loading}
        className="self-start border px-4 py-2 disabled:opacity-50"
      >
        {loading ? "Analyzing..." : "Analyze game"}
      </button>

      <div className="flex flex-wrap items-center gap-4">
        <button
          type="button"
          onClick={saveAnalysis}
          disabled={loading || !gameMoves}
          className="border px-4 py-2 disabled:opacity-50"
        >
          Save analysis
        </button>
        <label htmlFor="saved-analysis">Open saved analysis</label>
        <input
          id="saved-analysis"
          type="file"
          accept=".json,application/json"
          onChange={openAnalysis}
          disabled={loading}
        />
      </div>
      {imported && (
        <p>
          Opened from a file. Imported results have not been rechecked by
          Stockfish.
        </p>
      )}

      {loading && (
        <div role="status" className="flex flex-col gap-1">
          <p>
            {progress && progress.total > 0
              ? `Analyzing move ${Math.min(progress.done + 1, progress.total)} of ${progress.total} with Stockfish...`
              : "Analyzing your game with Stockfish..."}
          </p>
          {progress && progress.total > 0 && (
            <progress
              className="w-full"
              max={progress.total}
              value={progress.done}
            />
          )}
        </div>
      )}
      {error && <p role="alert">{error}</p>}

      {gameMoves !== null && (
        <section aria-labelledby="game-moves">
          <h2 id="game-moves" className="text-xl font-semibold">
            Game moves
          </h2>
          <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 text-sm">
            {(["white", "black"] as const).map((player) => {
              const counts = labelCounts(gameMoves, player);
              return (
                <div key={player} className="contents">
                  <dt className="font-semibold capitalize">{player}</dt>
                  <dd>
                    {MOVE_LABELS.filter((label) => counts[label] > 0)
                      .map(
                        (label) =>
                          `${counts[label]} ${LABEL_STYLES[label].name.toLowerCase()}`,
                      )
                      .join(", ")}
                  </dd>
                </div>
              );
            })}
          </dl>
          <ol className="mt-2 flex flex-wrap gap-x-4 gap-y-2">
            {gameMoves.map((position) => (
              <li key={position.ply}>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedPly(position.ply);
                    setReplayIndex(0);
                  }}
                  aria-pressed={selectedPly === position.ply}
                  className="underline focus-visible:outline-2 focus-visible:outline-offset-2"
                >
                  {formatGameMove(position.fen_before, position.move)}
                  <MoveBadge label={labelOf(position)} />
                </button>
              </li>
            ))}
          </ol>
        </section>
      )}

      {selectedPosition && (
        <section aria-labelledby="board-title" className="flex flex-col gap-3">
          <div>
            <h2 className="text-xl font-semibold">Selected move</h2>
            <p>
              {formatGameMove(
                selectedPosition.fen_before,
                selectedPosition.move,
              )}{" "}
              <span
                className={`font-semibold ${LABEL_STYLES[labelOf(selectedPosition)].className}`}
              >
                {LABEL_STYLES[labelOf(selectedPosition)].name}
              </span>
            </p>
            <p>
              Before:{" "}
              {formatEvaluation(
                selectedPosition.evaluation_before,
                selectedPosition.fen_before,
              )}
            </p>
            <p>
              After:{" "}
              {formatEvaluation(
                selectedPosition.evaluation_after,
                selectedPosition.fen_after,
              )}
            </p>
            <p>Position evaluations are from White’s perspective.</p>
            <p>
              {selectedPosition.centipawn === null
                ? "Evaluation change: mate score involved"
                : `Change for the moving player: ${selectedPosition.centipawn > 0 ? "+" : ""}${selectedPosition.centipawn} centipawns`}
            </p>
          </div>
          <div>
            <h3 className="text-lg font-semibold">Coaching</h3>
            <CoachingPanel
              state={coaching[selectedPosition.ply]}
              onRequest={() => requestCoaching(selectedPosition)}
              label={labelOf(selectedPosition)}
            />
          </div>
          <details>
            <summary>Analysis details</summary>
            <div className="mt-2 space-y-3">
              <SearchDetails
                label="Before the move"
                provenance={selectedPosition.provenance_before}
              />
              <SearchDetails
                label="After the move"
                provenance={selectedPosition.provenance_after}
              />
            </div>
          </details>
          <h2 id="board-title" className="text-xl font-semibold">
            {replayIndex === 0
              ? "The move played"
              : "Stockfish’s suggested line"}
          </h2>
          {replay?.positions[replayIndex] && (
            <Chessboard
              fen={replay.positions[replayIndex]}
              marks={
                replayIndex === 0
                  ? moveMarks(
                      selectedPosition.fen_before,
                      selectedPosition.move,
                    )
                  : undefined
              }
            />
          )}
          <p>White is at the bottom.</p>
          <div>
            <h3 className="font-semibold">Stockfish’s best line</h3>
            <p className="mt-1 break-words">
              {replay && replay.moves.length > 0
                ? replay.moves.join(" ")
                : "No line available for this position."}
            </p>
          </div>
          {replay && (
            <>
              <div className="flex gap-3">
                <button
                  type="button"
                  onClick={() =>
                    setReplayIndex((index) => Math.max(0, index - 1))
                  }
                  disabled={replayIndex === 0}
                  className="border px-4 py-2 disabled:opacity-50"
                >
                  Previous
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setReplayIndex((index) =>
                      Math.min(replay.moves.length, index + 1),
                    )
                  }
                  disabled={replayIndex >= replay.moves.length}
                  className="border px-4 py-2 disabled:opacity-50"
                >
                  Next
                </button>
              </div>
              <p role="status">
                Line move {replayIndex} of {replay.moves.length}
                {replayIndex > 0 ? `: ${replay.moves[replayIndex - 1]}` : ""}
              </p>
              {replay.error && <p role="alert">{replay.error}</p>}
            </>
          )}
        </section>
      )}
    </main>
  );
}
