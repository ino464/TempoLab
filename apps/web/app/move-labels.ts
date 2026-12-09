/** Move labels from the analyzer (see services/analyzer/app/classify.py). */
export const MOVE_LABELS = [
  "brilliant",
  "great",
  "good",
  "mistake",
  "blunder",
] as const;

export type MoveLabel = (typeof MOVE_LABELS)[number];

type LabelStyle = {
  name: string;
  symbol: string;
  className: string;
  /** Background and text colours for the small label pills. */
  pillClassName: string;
};

/** Standard annotation symbols; "good" moves get no symbol. */
export const LABEL_STYLES: Record<MoveLabel, LabelStyle> = {
  brilliant: {
    name: "Brilliant",
    symbol: "!!",
    className: "text-emerald-700",
    pillClassName: "bg-emerald-50 text-emerald-700",
  },
  great: {
    name: "Great",
    symbol: "!",
    className: "text-blue-700",
    pillClassName: "bg-blue-50 text-blue-700",
  },
  good: {
    name: "Good",
    symbol: "",
    className: "text-neutral-600",
    pillClassName: "bg-neutral-100 text-neutral-600",
  },
  mistake: {
    name: "Mistake",
    symbol: "?",
    className: "text-orange-600",
    pillClassName: "bg-orange-50 text-orange-700",
  },
  blunder: {
    name: "Blunder",
    symbol: "??",
    className: "text-red-700",
    pillClassName: "bg-red-50 text-red-700",
  },
};

export function isMoveLabel(value: unknown): value is MoveLabel {
  return MOVE_LABELS.includes(value as MoveLabel);
}

/** Saved files from before move labels have none: treat those moves as good. */
export function labelOf(move: { classification?: MoveLabel }): MoveLabel {
  return move.classification ?? "good";
}

/** How many of each label a player made, for the summary above the moves. */
export function labelCounts(
  moves: { ply: number; classification?: MoveLabel }[],
  player: "white" | "black",
): Record<MoveLabel, number> {
  const counts = Object.fromEntries(
    MOVE_LABELS.map((label) => [label, 0]),
  ) as Record<MoveLabel, number>;
  for (const move of moves) {
    const white = move.ply % 2 === 1;
    if (white === (player === "white")) counts[labelOf(move)] += 1;
  }
  return counts;
}

/** The move to open first: the first blunder, else the first mistake, else move 1. */
export function firstMoveToReview(
  moves: { ply: number; classification?: MoveLabel }[],
): number | null {
  for (const label of ["blunder", "mistake"] as const) {
    const found = moves.find((move) => labelOf(move) === label);
    if (found) return found.ply;
  }
  return moves[0]?.ply ?? null;
}
