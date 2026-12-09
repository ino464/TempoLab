"use client";

import Image from "next/image";
import {
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
} from "react";

import {
  ANALYZE_STREAM_URL,
  readAnalysisStream,
  type AnalysisProgress,
} from "./analysis-stream";
import { checkedKing, moveMarks, type BoardMarks } from "./board-marks";
import {
  fetchCoaching,
  loadRecentPassages,
  moverRating,
  playerRatings,
  rememberPassages,
  saveRecentPassages,
  shownIds,
  type CoachingState,
} from "./coaching";
import { CoachingPanel } from "./coaching-panel";
import { API_BASE_URL } from "./config";
import { shortEvaluation, whiteWinChance } from "./evaluation";
import { EXAMPLE_PGN } from "./example-game";
import {
  firstMoveToReview,
  LABEL_STYLES,
  labelCounts,
  labelOf,
  MOVE_LABELS,
  type MoveLabel,
} from "./move-labels";
import { players } from "./players";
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

const CARD = "rounded-xl border border-neutral-200 bg-white p-5";

type Tab = "moves" | "board";

/** "Nxf7+" from a played move, without the move number. */
function sanOf(position: CriticalPosition): string {
  return (
    replayVariation(position.fen_before, [position.move]).moves[0] ??
    position.move
  );
}

function moveNumberOf(ply: number): number {
  return Math.ceil(ply / 2);
}

function LabelPill({
  label,
  withName = false,
}: {
  label: MoveLabel;
  withName?: boolean;
}) {
  const style = LABEL_STYLES[label];
  const text = withName
    ? `${style.name} ${style.symbol}`.trim()
    : style.symbol || style.name;
  return (
    <span
      title={style.name}
      className={`inline-block rounded px-1.5 py-0.5 text-[11px] leading-none font-semibold ${style.pillClassName}`}
    >
      <span aria-hidden="true">{text}</span>
      <span className="sr-only">{style.name}</span>
    </span>
  );
}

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
      <p>
        {provenance.engine_name}, depth {provenance.reported_depth ?? "?"} of{" "}
        {provenance.requested_depth}, {provenance.search_duration_ms} ms
      </p>
    </div>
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
      className="relative grid aspect-square w-full grid-cols-8 grid-rows-8 overflow-hidden rounded-md"
    >
      {squares.map((piece, index) => {
        const row = Math.floor(index / 8);
        const column = index % 8;
        const dark = (row + column) % 2 === 1;
        const square = `${"abcdefgh"[column]}${8 - row}`;
        const colour =
          square === marks?.captured
            ? "bg-red-300"
            : dark
              ? "bg-[#b7bfcc]"
              : "bg-[#f1f3f6]";
        const coordinate = dark ? "text-[#f1f3f6]" : "text-[#8a93a3]";
        return (
          <div
            key={square}
            aria-hidden="true"
            className={`relative flex items-center justify-center text-3xl text-black sm:text-5xl ${colour}`}
          >
            {square === check && (
              <span className="absolute inset-[6%] rounded-full bg-[radial-gradient(circle,rgba(239,68,68,0.95)_30%,rgba(239,68,68,0)_72%)]" />
            )}
            {column === 0 && (
              <span
                className={`absolute top-0.5 left-1 text-[10px] font-semibold ${coordinate}`}
              >
                {8 - row}
              </span>
            )}
            {row === 7 && (
              <span
                className={`absolute right-1 bottom-0.5 text-[10px] font-semibold ${coordinate}`}
              >
                {"abcdefgh"[column]}
              </span>
            )}
            <span className="relative">{piece ? pieces[piece] : null}</span>
          </div>
        );
      })}
      {marks && marks.arrows.length > 0 && <MoveArrows arrows={marks.arrows} />}
    </div>
  );
}

/** Half white, half black; leans towards whoever is winning. */
function EvalBar({ position }: { position: CriticalPosition }) {
  const white = whiteWinChance(position.evaluation_after, position.fen_after);
  const score = shortEvaluation(position.evaluation_after);
  // Keep the number on the bar even when one side is winning outright.
  const labelAt = Math.min(92, Math.max(8, white));
  return (
    <div
      className="flex items-stretch gap-1.5"
      aria-label={`Evaluation ${score}`}
    >
      <div className="relative w-10 text-right">
        <span
          className="absolute right-0 -translate-y-1/2 text-xs font-semibold text-neutral-700 tabular-nums"
          style={{ bottom: `calc(${labelAt}% - 0.5rem)` }}
        >
          {score}
        </span>
      </div>
      <div className="relative w-5 overflow-hidden rounded bg-neutral-900">
        <div
          className="absolute inset-x-0 bottom-0 bg-white shadow-[inset_0_0_0_1px_#e5e7eb] transition-[height] duration-500 ease-out"
          style={{ height: `${white}%` }}
        />
      </div>
    </div>
  );
}

function MoveCarousel({
  moves,
  selectedPly,
  onSelect,
}: {
  moves: CriticalPosition[];
  selectedPly: number;
  onSelect: (ply: number) => void;
}) {
  const selected = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    selected.current?.scrollIntoView({
      behavior: "smooth",
      block: "nearest",
      inline: "center",
    });
  }, [selectedPly]);

  return (
    <div className="-mx-1 overflow-x-auto px-1 pb-1">
      <ol className="flex gap-1.5">
        {moves.map((position) => {
          const active = position.ply === selectedPly;
          return (
            <li key={position.ply}>
              <button
                type="button"
                ref={active ? selected : undefined}
                onClick={() => onSelect(position.ply)}
                aria-pressed={active}
                className={`flex items-center gap-1 rounded-md border px-2 py-1 text-xs whitespace-nowrap ${active ? "border-amber-400 bg-amber-50 font-semibold" : "border-neutral-200 bg-white hover:border-neutral-400"}`}
              >
                <span className="text-neutral-500">
                  {moveNumberOf(position.ply)}
                  {position.ply % 2 === 1 ? "." : "..."}
                </span>
                <span className="font-mono">{sanOf(position)}</span>
                {labelOf(position) !== "good" && (
                  <LabelPill label={labelOf(position)} />
                )}
              </button>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function PlayerSummary({
  pgn,
  moves,
}: {
  pgn: string;
  moves: CriticalPosition[];
}) {
  const info = players(pgn);
  return (
    <section className={CARD} aria-labelledby="summary-title">
      <h2 id="summary-title" className="text-lg font-semibold">
        Player summary
      </h2>
      <ul className="mt-3 divide-y divide-neutral-100">
        {(["white", "black"] as const).map((side) => {
          const counts = labelCounts(moves, side);
          return (
            <li key={side} className="flex flex-wrap items-center gap-3 py-3">
              <span
                aria-hidden="true"
                className={`h-8 w-8 rounded border border-neutral-200 ${side === "white" ? "bg-neutral-50" : "bg-neutral-900"}`}
              />
              <div className="mr-auto">
                <p className="font-medium">{info[side].name}</p>
                <p className="text-xs text-neutral-500 capitalize">
                  {side}
                  {info[side].elo ? ` · ${info[side].elo} Elo` : ""}
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {[...MOVE_LABELS].reverse().map((label) => (
                  <span
                    key={label}
                    className={`rounded px-1.5 py-1 text-xs font-semibold ${LABEL_STYLES[label].pillClassName}`}
                  >
                    {counts[label]} {LABEL_STYLES[label].symbol || "Good"}
                    <span className="sr-only"> {LABEL_STYLES[label].name}</span>
                  </span>
                ))}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function MoveList({
  moves,
  selectedPly,
  onSelect,
}: {
  moves: CriticalPosition[];
  selectedPly: number | null;
  onSelect: (ply: number) => void;
}) {
  const rows: [CriticalPosition | undefined, CriticalPosition | undefined][] =
    [];
  for (const position of moves) {
    const index = moveNumberOf(position.ply) - moveNumberOf(moves[0].ply);
    rows[index] ??= [undefined, undefined];
    rows[index][position.ply % 2 === 1 ? 0 : 1] = position;
  }

  const cell = (position: CriticalPosition | undefined) =>
    position ? (
      <button
        type="button"
        onClick={() => onSelect(position.ply)}
        aria-pressed={selectedPly === position.ply}
        className={`flex w-full items-center gap-2 rounded px-2 py-1.5 text-left ${selectedPly === position.ply ? "bg-amber-50 font-semibold" : "hover:bg-neutral-50"}`}
      >
        <span className="font-mono">{sanOf(position)}</span>
        <LabelPill label={labelOf(position)} />
      </button>
    ) : null;

  return (
    <section className={CARD} aria-labelledby="moves-title">
      <div className="flex items-baseline justify-between">
        <h2 id="moves-title" className="text-lg font-semibold">
          Move list
        </h2>
        <p className="text-xs text-neutral-500">
          {moves.length} plies · click a move to see it on the board
        </p>
      </div>
      <div className="mt-3 max-h-[28rem] overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-neutral-50 text-left text-xs text-neutral-500 uppercase">
            <tr>
              <th className="w-12 px-2 py-2 font-medium">#</th>
              <th className="px-2 py-2 font-medium">White</th>
              <th className="px-2 py-2 font-medium">Black</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([white, black], index) => {
              const number = moveNumberOf((white ?? black)!.ply);
              return (
                <tr
                  key={number}
                  className={index % 2 ? "bg-neutral-50/60" : ""}
                >
                  <td className="px-2 text-neutral-400">{number}</td>
                  <td className="py-0.5">{cell(white)}</td>
                  <td className="py-0.5">{cell(black)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex flex-wrap gap-1.5 border-t border-neutral-100 pt-3">
        {MOVE_LABELS.map((label) => (
          <LabelPill key={label} label={label} withName />
        ))}
      </div>
    </section>
  );
}

export default function Home() {
  const [pgn, setPgn] = useState("");
  const [positions, setPositions] = useState<CriticalPosition[] | null>(null);
  const [gameMoves, setGameMoves] = useState<CriticalPosition[] | null>(null);
  const [selectedPly, setSelectedPly] = useState<number | null>(null);
  const [replayIndex, setReplayIndex] = useState(0);
  const [tab, setTab] = useState<Tab>("moves");
  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState<AnalysisProgress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [imported, setImported] = useState(false);
  const [coaching, setCoaching] = useState<Record<number, CoachingState>>({});

  // The backend stops when idle; wake it now so the first analysis is fast.
  useEffect(() => {
    fetch(`${API_BASE_URL}/health`, { mode: "no-cors" }).catch(() => {});
  }, []);

  const selectedIndex =
    gameMoves?.findIndex((position) => position.ply === selectedPly) ?? -1;
  const selectedPosition =
    selectedIndex >= 0 ? gameMoves?.[selectedIndex] : undefined;

  function selectMove(ply: number) {
    setSelectedPly(ply);
    setReplayIndex(0);
  }

  function stepMove(offset: number) {
    const next = gameMoves?.[selectedIndex + offset];
    if (next) selectMove(next.ply);
  }

  // Left and right arrow keys step through the game on the Board tab.
  useEffect(() => {
    if (tab !== "board") return;
    function onKey(event: KeyboardEvent) {
      const target = event.target as HTMLElement;
      if (target.tagName === "TEXTAREA" || target.tagName === "INPUT") return;
      if (event.key === "ArrowLeft") stepMove(-1);
      if (event.key === "ArrowRight") stepMove(1);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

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
    setTab("moves");
  }

  function clearResult() {
    setPositions(null);
    setGameMoves(null);
    setSelectedPly(null);
    setReplayIndex(0);
    setError(null);
    setImported(false);
    setCoaching({});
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

  async function analyze(text: string) {
    clearResult();
    setLoading(true);
    setProgress(null);

    try {
      const response = await fetch(ANALYZE_STREAM_URL, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pgn: text }),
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

  function tryExample() {
    setPgn(EXAMPLE_PGN);
    void analyze(EXAMPLE_PGN);
  }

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
  const percent =
    progress && progress.total > 0
      ? Math.round((progress.done / progress.total) * 100)
      : 0;

  return (
    <main className="mx-auto flex w-full max-w-3xl flex-col gap-4 px-4 py-8">
      <h1>
        <Image
          src="/wordmark.svg"
          alt="TempoLab"
          width={146}
          height={36}
          priority
        />
      </h1>

      <section className={CARD} aria-labelledby="input-title">
        <div className="flex items-center justify-between">
          <h2 id="input-title" className="font-semibold">
            Game input
          </h2>
          <span className="rounded bg-neutral-100 px-1.5 py-0.5 text-[10px] font-semibold text-neutral-500">
            PGN
          </span>
        </div>
        <label htmlFor="pgn" className="sr-only">
          Game PGN
        </label>
        <textarea
          id="pgn"
          value={pgn}
          onChange={(event) => {
            setPgn(event.target.value);
            clearResult();
          }}
          placeholder="Paste a PGN"
          rows={gameMoves ? 3 : 6}
          disabled={loading}
          className="mt-3 w-full resize-y rounded-md border border-neutral-200 bg-neutral-50 p-3 font-mono text-sm outline-none focus:border-neutral-400"
        />
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void analyze(pgn)}
            disabled={loading || !pgn.trim()}
            className="rounded-md bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-700 disabled:opacity-50"
          >
            {loading ? "Analyzing..." : "Analyze game"}
          </button>
          <button
            type="button"
            onClick={tryExample}
            disabled={loading}
            className="rounded-md border border-neutral-200 px-4 py-2 text-sm font-medium hover:border-neutral-400 disabled:opacity-50"
          >
            Try an example game
          </button>
          <div className="ml-auto flex items-center gap-4 text-sm text-neutral-700">
            <label
              htmlFor="saved-analysis"
              className="cursor-pointer hover:underline"
            >
              Open saved analysis
            </label>
            <input
              id="saved-analysis"
              type="file"
              accept=".json,application/json"
              onChange={openAnalysis}
              disabled={loading}
              className="sr-only"
            />
            <button
              type="button"
              onClick={saveAnalysis}
              disabled={loading || !gameMoves}
              className="hover:underline disabled:text-neutral-400 disabled:no-underline"
            >
              Save analysis
            </button>
          </div>
        </div>
        {imported && (
          <p className="mt-3 text-xs text-neutral-500">
            Opened from a file. Imported results have not been rechecked by
            Stockfish.
          </p>
        )}
      </section>

      {loading && (
        <section role="status" className={CARD}>
          <div className="flex items-center justify-between text-sm">
            <p className="flex items-center gap-2">
              <span className="h-2 w-2 bg-amber-500" aria-hidden="true" />
              {progress && progress.total > 0
                ? `Analyzing move ${Math.min(progress.done + 1, progress.total)} of ${progress.total}`
                : "Analyzing"}
            </p>
            <p className="text-neutral-500 tabular-nums">{percent}%</p>
          </div>
          <div className="mt-2 h-1 overflow-hidden rounded bg-neutral-100">
            <div
              className="h-full bg-amber-500 transition-[width] duration-300"
              style={{ width: `${percent}%` }}
            />
          </div>
        </section>
      )}
      {error && (
        <p
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700"
        >
          {error}
        </p>
      )}

      {gameMoves !== null && (
        <>
          <div
            role="tablist"
            aria-label="Analysis views"
            className="flex gap-1 self-start rounded-lg bg-neutral-200/60 p-1"
          >
            {(["moves", "board"] as const).map((name) => (
              <button
                key={name}
                type="button"
                role="tab"
                aria-selected={tab === name}
                onClick={() => setTab(name)}
                className={`rounded-md px-4 py-1.5 text-sm font-medium capitalize ${tab === name ? "bg-white shadow-sm" : "text-neutral-600 hover:text-neutral-900"}`}
              >
                {name}
              </button>
            ))}
          </div>

          {tab === "moves" && (
            <>
              <PlayerSummary pgn={pgn} moves={gameMoves} />
              <MoveList
                moves={gameMoves}
                selectedPly={selectedPly}
                onSelect={(ply) => {
                  selectMove(ply);
                  setTab("board");
                }}
              />
            </>
          )}

          {tab === "board" && selectedPosition && (
            <>
              <section className={CARD} aria-labelledby="board-title">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <h2 id="board-title" className="text-xl font-semibold">
                    {formatGameMove(
                      selectedPosition.fen_before,
                      selectedPosition.move,
                    )}
                  </h2>
                  <span className="text-sm text-neutral-500">
                    {selectedPosition.ply % 2 === 1 ? "White" : "Black"} played
                  </span>
                  <LabelPill label={labelOf(selectedPosition)} withName />
                </div>

                <div className="mt-3">
                  <MoveCarousel
                    moves={gameMoves}
                    selectedPly={selectedPosition.ply}
                    onSelect={selectMove}
                  />
                </div>

                <div className="mt-3 flex items-stretch gap-2">
                  <EvalBar position={selectedPosition} />
                  <div className="flex-1">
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
                  </div>
                </div>

                <div className="mt-3 flex justify-center gap-2">
                  <button
                    type="button"
                    onClick={() => stepMove(-1)}
                    disabled={selectedIndex <= 0}
                    aria-label="Previous move"
                    className="rounded-md border border-neutral-200 px-5 py-2 text-lg leading-none hover:border-neutral-400 disabled:opacity-40"
                  >
                    ‹
                  </button>
                  <button
                    type="button"
                    onClick={() => stepMove(1)}
                    disabled={selectedIndex >= gameMoves.length - 1}
                    aria-label="Next move"
                    className="rounded-md border border-neutral-200 px-5 py-2 text-lg leading-none hover:border-neutral-400 disabled:opacity-40"
                  >
                    ›
                  </button>
                </div>

                {replay && (
                  <div className="mt-5 border-t border-neutral-100 pt-4">
                    <div className="flex items-center justify-between">
                      <h3 className="font-semibold">
                        Stockfish&apos;s suggested line
                      </h3>
                      <div className="flex gap-1 text-xs">
                        <button
                          type="button"
                          onClick={() =>
                            setReplayIndex((index) => Math.max(0, index - 1))
                          }
                          disabled={replayIndex === 0}
                          className="rounded border border-neutral-200 px-2 py-1 disabled:opacity-40"
                        >
                          ‹ Previous
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            setReplayIndex((index) =>
                              Math.min(replay.moves.length, index + 1),
                            )
                          }
                          disabled={replayIndex >= replay.moves.length}
                          className="rounded border border-neutral-200 px-2 py-1 disabled:opacity-40"
                        >
                          Next ›
                        </button>
                      </div>
                    </div>
                    <p className="mt-2 rounded-md bg-neutral-50 px-3 py-2 font-mono text-sm break-words">
                      {replay.moves.length > 0
                        ? replay.moves.map((move, index) => (
                            <span
                              key={index}
                              className={
                                index === replayIndex - 1
                                  ? "rounded bg-amber-100 font-semibold"
                                  : ""
                              }
                            >
                              {move}{" "}
                            </span>
                          ))
                        : "No line available for this position."}
                    </p>
                    {replay.error && (
                      <p role="alert" className="mt-1 text-sm text-red-700">
                        {replay.error}
                      </p>
                    )}
                  </div>
                )}
              </section>

              <section className={CARD} aria-label="Coaching">
                <CoachingPanel
                  state={coaching[selectedPosition.ply]}
                  onRequest={() => requestCoaching(selectedPosition)}
                  moveNumber={moveNumberOf(selectedPosition.ply)}
                />
              </section>

              <details className="px-1 text-xs text-neutral-500">
                <summary className="cursor-pointer">Engine details</summary>
                <div className="mt-2 space-y-2">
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
            </>
          )}
        </>
      )}
    </main>
  );
}
