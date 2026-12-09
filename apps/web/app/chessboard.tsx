"use client";

import { useId } from "react";

import { checkedKing, type BoardMarks } from "./board-marks";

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

export function Chessboard({
  fen,
  marks,
  small = false,
}: {
  fen: string;
  marks?: BoardMarks;
  /** A mini board, e.g. for stepping through a master game. */
  small?: boolean;
}) {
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
      className="relative grid aspect-square w-full grid-cols-8 grid-rows-8 overflow-hidden"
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
            className={`relative flex items-center justify-center text-black ${small ? "text-xl sm:text-2xl" : "text-3xl sm:text-5xl"} ${colour}`}
          >
            {square === check && (
              <span className="absolute inset-[6%] rounded-full bg-[radial-gradient(circle,rgba(239,68,68,0.95)_30%,rgba(239,68,68,0)_72%)]" />
            )}
            {column === 0 && (
              <span
                className={`absolute top-0.5 left-1 ${small ? "text-[7px]" : "text-[10px]"} font-semibold ${coordinate}`}
              >
                {8 - row}
              </span>
            )}
            {row === 7 && (
              <span
                className={`absolute right-1 bottom-0.5 ${small ? "text-[7px]" : "text-[10px]"} font-semibold ${coordinate}`}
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
