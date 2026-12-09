import { API_BASE_URL } from "./config.ts";
import { isMoveLabel, type MoveLabel } from "./move-labels.ts";
import type { CriticalPosition } from "./saved-analysis";

export const COACH_URL = `${API_BASE_URL}/api/v1/coach`;

export type CoachingNote = {
  headline: string;
  what_went_wrong: string;
  better_idea: string;
  better_move: string | null;
  key_line: string[];
  themes: string[];
  citations: string[];
};

/** An explanation of a move that wasn't a mistake. */
export type MoveExplanation = {
  headline: string;
  idea: string;
  what_next: string;
  key_line: string[];
  themes: string[];
  citations: string[];
};

export type CoachingIssue = { code: string; detail: string };

/** A library passage the note cites, so the player can read the source. */
export type CitedPassage = { id: string; text: string; source: string | null };

/**
 * A master game: either one that reached this exact position (in the opening)
 * or one from a similar position later on, with the reasons it matched.
 */
export type CitedGame = {
  id: string;
  white: string;
  black: string;
  white_elo: number;
  black_elo: number;
  event: string;
  year: string;
  result: string;
  next_move: string;
  ply: number;
  moves: string[];
  /** "exact": the same position. "similar": a position like it. */
  match: "exact" | "similar";
  /** 0 to 1, only for similar positions. */
  similarity: number | null;
  /** Why a similar position matched, e.g. "Same material (R+2P vs R+P)". */
  reasons: string[];
};

/** A Lichess puzzle that trains the same theme as the mistake. */
export type PracticePuzzle = {
  id: string;
  fen: string;
  solution: string[];
  rating: number;
  themes: string[];
  url: string;
  solver: "white" | "black";
};

export const PUZZLES_CREDIT = "Puzzles from the Lichess puzzle database (CC0)";

export const MASTER_GAMES_CREDIT =
  "Master games from Lumbra's Gigabase (CC BY-NC 4.0)";

/**
 * A verified note on a mistake (`kind: "mistake"`, in `note`) or an
 * explanation of any other move (`kind: "explanation"`, in `explanation`).
 * When verification fails both are null and `issues` says why.
 */
export type CoachingResponse = {
  /** The move's label, as the coach saw it. Older backends don't send one. */
  label?: MoveLabel;
  kind: "mistake" | "explanation";
  note: CoachingNote | null;
  explanation: MoveExplanation | null;
  issues: CoachingIssue[];
  attempts: number;
  passages: CitedPassage[];
  games: CitedGame[];
  puzzles: PracticePuzzle[];
};

export type CoachingState =
  | { status: "loading" }
  | { status: "done"; result: CoachingResponse }
  | { status: "error"; message: string };

/** Request body for /api/v1/coach. Older saved files may lack the "after" line. */
export function coachingRequest(
  position: CriticalPosition,
  recentPassageIds: string[] = [],
  playerRating: number | null = null,
  eco: string | null = null,
) {
  return {
    ...position,
    best_move_after: position.best_move_after ?? null,
    principal_variation_after: position.principal_variation_after ?? [],
    recent_passage_ids: recentPassageIds,
    player_rating: playerRating,
    eco,
  };
}

export type PlayerRatings = { white: number | null; black: number | null };

/** WhiteElo / BlackElo from the PGN headers; missing or "?" means unknown. */
export function playerRatings(pgn: string): PlayerRatings {
  const rating = (tag: string) => {
    const match = new RegExp(`\\[${tag}\\s+"(\\d{3,4})"\\]`).exec(pgn);
    return match ? Number(match[1]) : null;
  };
  return { white: rating("WhiteElo"), black: rating("BlackElo") };
}

/** The opening code from the PGN's ECO header, e.g. "C88"; null if missing. */
export function openingCode(pgn: string): string | null {
  const match = /\[ECO\s+"([A-E]\d\d)"\]/.exec(pgn);
  return match ? match[1] : null;
}

/** The rating of whoever played this move (odd plies are White's). */
export function moverRating(ratings: PlayerRatings, ply: number) {
  return ply % 2 === 1 ? ratings.white : ratings.black;
}

export const RECENT_PASSAGES_KEY = "tempolab.recentPassages";
const MAX_RECENT = 30;

/** Add newly cited passages to the history, newest last, without duplicates. */
export function rememberPassages(
  previous: string[],
  cited: string[],
): string[] {
  const kept = previous.filter((id) => !cited.includes(id));
  return [...kept, ...cited].slice(-MAX_RECENT);
}

/** Read the history of cited passages; any problem just means no history. */
export function loadRecentPassages(
  storage?: Pick<Storage, "getItem">,
): string[] {
  try {
    const value: unknown = JSON.parse(
      storage?.getItem(RECENT_PASSAGES_KEY) ?? "[]",
    );
    return isStringArray(value) ? value.slice(-MAX_RECENT) : [];
  } catch {
    return [];
  }
}

export function saveRecentPassages(
  storage: Pick<Storage, "setItem"> | undefined,
  ids: string[],
) {
  try {
    storage?.setItem(RECENT_PASSAGES_KEY, JSON.stringify(ids));
  } catch {
    // Private browsing or a full quota: coaching still works without history.
  }
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isStringArray(value: unknown): value is string[] {
  return (
    Array.isArray(value) && value.every((item) => typeof item === "string")
  );
}

function isNote(value: unknown): value is CoachingNote {
  return (
    isObject(value) &&
    typeof value.headline === "string" &&
    typeof value.what_went_wrong === "string" &&
    typeof value.better_idea === "string" &&
    (value.better_move === null || typeof value.better_move === "string") &&
    isStringArray(value.key_line) &&
    isStringArray(value.themes) &&
    isStringArray(value.citations)
  );
}

function isExplanation(value: unknown): value is MoveExplanation {
  return (
    isObject(value) &&
    typeof value.headline === "string" &&
    typeof value.idea === "string" &&
    typeof value.what_next === "string" &&
    isStringArray(value.key_line) &&
    isStringArray(value.themes) &&
    isStringArray(value.citations)
  );
}

function isPassage(value: unknown): value is CitedPassage {
  return (
    isObject(value) &&
    typeof value.id === "string" &&
    typeof value.text === "string" &&
    (value.source === null || typeof value.source === "string")
  );
}

function isGame(value: unknown): value is CitedGame {
  return (
    isObject(value) &&
    ["id", "white", "black", "event", "year", "result", "next_move"].every(
      (key) => typeof value[key] === "string",
    ) &&
    typeof value.white_elo === "number" &&
    typeof value.black_elo === "number" &&
    typeof value.ply === "number" &&
    isStringArray(value.moves) &&
    (value.match === undefined ||
      value.match === "exact" ||
      value.match === "similar") &&
    (value.similarity === undefined ||
      value.similarity === null ||
      typeof value.similarity === "number") &&
    (value.reasons === undefined || isStringArray(value.reasons))
  );
}

/** Older backends only sent exact matches, without match details. */
function withMatch(game: CitedGame): CitedGame {
  return {
    ...game,
    match: game.match ?? "exact",
    similarity: game.similarity ?? null,
    reasons: game.reasons ?? [],
  };
}

function isPuzzle(value: unknown): value is PracticePuzzle {
  return (
    isObject(value) &&
    ["id", "fen", "url"].every((key) => typeof value[key] === "string") &&
    isStringArray(value.solution) &&
    isStringArray(value.themes) &&
    typeof value.rating === "number" &&
    (value.solver === "white" || value.solver === "black")
  );
}

export function parseCoachingResponse(value: unknown): CoachingResponse {
  if (
    !isObject(value) ||
    !(value.label === undefined || isMoveLabel(value.label)) ||
    !(
      value.kind === undefined ||
      value.kind === "mistake" ||
      value.kind === "explanation"
    ) ||
    !(value.note === null || value.note === undefined || isNote(value.note)) ||
    !(
      value.explanation === null ||
      value.explanation === undefined ||
      isExplanation(value.explanation)
    ) ||
    !Array.isArray(value.issues) ||
    !value.issues.every(
      (issue) =>
        isObject(issue) &&
        typeof issue.code === "string" &&
        typeof issue.detail === "string",
    ) ||
    typeof value.attempts !== "number" ||
    !(value.passages === undefined || Array.isArray(value.passages)) ||
    !(value.passages ?? []).every(isPassage) ||
    !(value.games === undefined || Array.isArray(value.games)) ||
    !(value.games ?? []).every(isGame) ||
    !(value.puzzles === undefined || Array.isArray(value.puzzles)) ||
    !(value.puzzles ?? []).every(isPuzzle)
  ) {
    throw new Error("The coaching service sent an unexpected response.");
  }
  return {
    ...(value as CoachingResponse),
    kind: (value.kind as CoachingResponse["kind"] | undefined) ?? "mistake",
    note: (value.note as CoachingNote | null | undefined) ?? null,
    explanation:
      (value.explanation as MoveExplanation | null | undefined) ?? null,
    passages: value.passages ?? [],
    games: ((value.games ?? []) as CitedGame[]).map(withMatch),
    puzzles: value.puzzles ?? [],
  };
}

/** Everything this reply showed the player, so the next lessons pick new ones. */
export function shownIds(result: CoachingResponse): string[] {
  return [
    ...(result.note?.citations ?? []),
    ...(result.explanation?.citations ?? []),
    ...result.puzzles.map((puzzle) => puzzle.id),
  ];
}

const STATUS_MESSAGES: Record<number, string> = {
  400: "This move can't be coached because the position data is invalid.",
  429: "You've reached the coaching limit. Try again later.",
  502: "The coaching service didn't respond. Try again in a moment.",
  503: "Coaching isn't set up yet: the backend needs DEEPSEEK_API_KEY.",
};

export async function fetchCoaching(
  position: CriticalPosition,
  fetchImpl: typeof fetch = fetch,
  recentPassageIds: string[] = [],
  playerRating: number | null = null,
  eco: string | null = null,
): Promise<CoachingResponse> {
  let response: Response;
  try {
    response = await fetchImpl(COACH_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(
        coachingRequest(position, recentPassageIds, playerRating, eco),
      ),
    });
  } catch {
    throw new Error(
      "Could not connect to the analysis service. Check that the backend is running.",
    );
  }
  if (response.status === 429) {
    // The backend says which limit was hit (per visitor or site-wide).
    const body: unknown = await response.json().catch(() => null);
    const detail =
      body && typeof body === "object" && "detail" in body ? body.detail : null;
    throw new Error(typeof detail === "string" ? detail : STATUS_MESSAGES[429]);
  }
  if (!response.ok) {
    throw new Error(
      STATUS_MESSAGES[response.status] ??
        `Coaching failed (HTTP ${response.status}).`,
    );
  }
  return parseCoachingResponse(await response.json());
}

/** A game's moves as numbered text, marking the move played from our position. */
export function numberedMoves(
  moves: string[],
  highlightPly: number,
): { text: string; highlight: boolean }[] {
  return moves.map((san, ply) => ({
    text: ply % 2 === 0 ? `${ply / 2 + 1}. ${san}` : san,
    highlight: ply === highlightPly,
  }));
}

/** "discoveredAttack" -> "Discovered attack", "mateIn2" -> "Mate in 2". */
export function formatPuzzleTheme(theme: string): string {
  return formatTheme(
    theme
      .replace(/([a-z])([A-Z0-9])/g, "$1_$2")
      .replace(/([0-9])([A-Z])/g, "$1_$2")
      .toLowerCase(),
  );
}

export function formatTheme(theme: string): string {
  const words = theme.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
