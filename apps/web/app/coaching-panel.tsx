"use client";

import { useState } from "react";

import {
  MASTER_GAMES_CREDIT,
  PUZZLES_CREDIT,
  formatPuzzleTheme,
  type CitedGame,
  type CoachingState,
} from "./coaching";
import { gamePgn } from "./game-replay";
import { GameViewer } from "./game-viewer";

function MasterGame({
  game,
  onOpenGame,
}: {
  game: CitedGame;
  onOpenGame?: (pgn: string) => void;
}) {
  // Replay the game only once someone opens it.
  const [open, setOpen] = useState(false);
  return (
    <li className="border border-neutral-200 p-3">
      <p className="font-medium text-neutral-900">
        {game.white} vs {game.black}
      </p>
      <p className="text-xs text-neutral-500">
        {game.event}, {game.year} · {game.result}
      </p>
      {game.match === "similar" && (
        <div className="mt-2">
          <p className="inline-block bg-neutral-100 px-1.5 py-0.5 text-xs font-medium text-neutral-700">
            Similar position
            {game.similarity !== null &&
              ` · ${Math.round(game.similarity * 100)}% match`}
          </p>
          {game.reasons.length > 0 && (
            <ul className="mt-1 list-disc pl-4 text-xs text-neutral-600">
              {game.reasons.map((reason) => (
                <li key={reason}>{reason}</li>
              ))}
            </ul>
          )}
        </div>
      )}
      <details
        className="mt-1"
        onToggle={(event) => setOpen(event.currentTarget.open)}
      >
        <summary className="cursor-pointer text-sm text-neutral-700 underline-offset-2 hover:underline">
          Show the game
        </summary>
        {open && <GameViewer game={game} />}
        {open && onOpenGame && (
          <button
            type="button"
            onClick={() => onOpenGame(gamePgn(game))}
            className="mt-2 border border-neutral-300 px-3 py-1.5 text-sm font-medium text-neutral-800 hover:border-neutral-500"
          >
            Open in analyzer
          </button>
        )}
      </details>
    </li>
  );
}

export function CoachingPanel({
  state,
  onRequest,
  moveNumber,
  onOpenGame,
}: {
  state: CoachingState | undefined;
  onRequest: () => void;
  moveNumber: number;
  /** Analyze a master game as the main game. */
  onOpenGame?: (pgn: string) => void;
}) {
  if (!state || state.status === "error") {
    return (
      <div className="flex flex-col gap-2">
        <button
          type="button"
          onClick={onRequest}
          className="self-start bg-neutral-900 px-4 py-2 text-sm font-medium text-white hover:bg-neutral-700"
        >
          {state ? "Try again" : "Get coaching"}
        </button>
        {state && (
          <p role="alert" className="text-sm text-red-700">
            {state.message}
          </p>
        )}
      </div>
    );
  }

  if (state.status === "loading") {
    return (
      <p role="status" className="text-sm text-neutral-600">
        Your coach is looking at this position...
      </p>
    );
  }

  const { note, explanation, games, puzzles, passages } = state.result;
  const shown = note ?? explanation;
  const idea = note
    ? [note.what_went_wrong, note.better_idea]
    : explanation
      ? [explanation.idea, explanation.what_next]
      : [];

  const examples = (games.length > 0 ||
    puzzles.length > 0 ||
    passages.length > 0) && (
    <div className="flex flex-col gap-3">
      <h4 className="font-semibold text-neutral-900">See it in action</h4>
      {games.length > 0 && (
        <div>
          <ul className="grid gap-2 sm:grid-cols-2">
            {games.map((game) => (
              <MasterGame key={game.id} game={game} onOpenGame={onOpenGame} />
            ))}
          </ul>
          <p className="mt-1 text-xs text-neutral-400">{MASTER_GAMES_CREDIT}</p>
        </div>
      )}
      {puzzles.length > 0 && (
        <div>
          <ul className="flex flex-wrap gap-2">
            {puzzles.map((puzzle) => (
              <li key={puzzle.id}>
                <a
                  href={puzzle.url}
                  target="_blank"
                  rel="noreferrer"
                  className="block border border-neutral-200 px-3 py-2 text-sm hover:border-neutral-400"
                >
                  <span className="font-medium text-neutral-900">
                    Practice: {puzzle.themes.map(formatPuzzleTheme)[0]}
                  </span>
                  <span className="block text-xs text-neutral-500">
                    Rated {puzzle.rating} · you play {puzzle.solver}
                  </span>
                </a>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs text-neutral-400">{PUZZLES_CREDIT}</p>
        </div>
      )}
      {passages.length > 0 && (
        <ol className="space-y-1 text-xs text-neutral-500">
          {passages.map((passage, index) => (
            <li key={passage.id}>
              [{index + 1}] “{passage.text}”
              {passage.source && <span> — {passage.source}</span>}
            </li>
          ))}
        </ol>
      )}
    </div>
  );

  if (!shown) {
    return (
      <div className="flex flex-col gap-3 text-sm text-neutral-700">
        <p>
          The coach&apos;s explanation didn&apos;t match Stockfish&apos;s
          analysis, so it was not shown. Stockfish&apos;s suggested line is
          still accurate.
        </p>
        {examples}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <h3 className="text-xl font-semibold text-neutral-900">
        Move {moveNumber} – {shown.headline}
      </h3>
      <div>
        <h4 className="font-semibold text-neutral-900">The idea</h4>
        {idea.map((text) => (
          <p key={text} className="mt-1 text-neutral-700">
            {text}
          </p>
        ))}
      </div>
      {examples}
    </div>
  );
}
