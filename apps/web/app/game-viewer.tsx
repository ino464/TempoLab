"use client";

import { useMemo, useState } from "react";

import { Chessboard } from "./chessboard";
import type { CitedGame } from "./coaching";
import { moveLabel, replayGame } from "./game-replay";

const BUTTON =
  "border border-neutral-300 px-2 py-1 text-sm text-neutral-700 hover:border-neutral-500 disabled:opacity-40";

/**
 * A mini board that steps through a master game. It opens on the position
 * that matched, one move before the master's move (highlighted in the list).
 */
export function GameViewer({ game }: { game: CitedGame }) {
  const positions = useMemo(() => replayGame(game.moves), [game.moves]);
  const last = positions.length - 1;
  const matched = Math.min(game.ply, last);
  const [index, setIndex] = useState(matched);
  const current = positions[index];
  const go = (next: number) => setIndex(Math.max(0, Math.min(last, next)));

  return (
    <div className="mt-2 flex flex-col gap-2">
      <div className="w-full max-w-64">
        <Chessboard fen={current.fen} marks={current.marks} small />
      </div>
      <div className="flex items-center gap-1">
        <button
          type="button"
          className={BUTTON}
          onClick={() => go(0)}
          disabled={index === 0}
          aria-label="Start of the game"
        >
          ⏮
        </button>
        <button
          type="button"
          className={BUTTON}
          onClick={() => go(index - 1)}
          disabled={index === 0}
          aria-label="Previous move"
        >
          ◀
        </button>
        <button
          type="button"
          className={BUTTON}
          onClick={() => go(index + 1)}
          disabled={index === last}
          aria-label="Next move"
        >
          ▶
        </button>
        <button
          type="button"
          className={BUTTON}
          onClick={() => go(last)}
          disabled={index === last}
          aria-label="End of the game"
        >
          ⏭
        </button>
        <span className="ml-2 text-xs text-neutral-600" aria-live="polite">
          {current.san ? moveLabel(index, current.san) : "Start"}
          {index === matched && " · the matched position"}
          {index === matched + 1 && " · the master's move"}
        </span>
      </div>
      <p className="font-mono text-xs leading-relaxed text-neutral-700">
        {positions.slice(1).map((position, offset) => {
          const ply = offset + 1;
          const selected = ply === index;
          const masters = ply === matched + 1;
          return (
            <span key={ply}>
              {ply % 2 === 1 && `${(ply + 1) / 2}. `}
              <button
                type="button"
                onClick={() => go(ply)}
                className={`px-0.5 ${
                  selected
                    ? "bg-neutral-900 text-white"
                    : masters
                      ? "bg-amber-100 font-semibold text-neutral-900"
                      : "hover:bg-neutral-100"
                }`}
              >
                {position.san}
              </button>{" "}
            </span>
          );
        })}
      </p>
    </div>
  );
}
