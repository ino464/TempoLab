import type { CriticalPosition } from "./saved-analysis";

export const COACH_URL = "http://127.0.0.1:8000/api/v1/coach";

export type CoachingNote = {
  headline: string;
  what_went_wrong: string;
  better_idea: string;
  better_move: string | null;
  key_line: string[];
  themes: string[];
  citations: string[];
};

export type CoachingIssue = { code: string; detail: string };

/** A library passage the note cites, so the player can read the source. */
export type CitedPassage = { id: string; text: string; source: string | null };

/** A verified note, or `note: null` with the issues that blocked it. */
export type CoachingResponse = {
  note: CoachingNote | null;
  issues: CoachingIssue[];
  attempts: number;
  passages: CitedPassage[];
};

export type CoachingState =
  | { status: "loading" }
  | { status: "done"; result: CoachingResponse }
  | { status: "error"; message: string };

/** Request body for /api/v1/coach. Older saved files may lack the "after" line. */
export function coachingRequest(
  position: CriticalPosition,
  recentPassageIds: string[] = [],
) {
  return {
    ...position,
    best_move_after: position.best_move_after ?? null,
    principal_variation_after: position.principal_variation_after ?? [],
    recent_passage_ids: recentPassageIds,
  };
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

function isPassage(value: unknown): value is CitedPassage {
  return (
    isObject(value) &&
    typeof value.id === "string" &&
    typeof value.text === "string" &&
    (value.source === null || typeof value.source === "string")
  );
}

export function parseCoachingResponse(value: unknown): CoachingResponse {
  if (
    !isObject(value) ||
    !(value.note === null || isNote(value.note)) ||
    !Array.isArray(value.issues) ||
    !value.issues.every(
      (issue) =>
        isObject(issue) &&
        typeof issue.code === "string" &&
        typeof issue.detail === "string",
    ) ||
    typeof value.attempts !== "number" ||
    !(value.passages === undefined || Array.isArray(value.passages)) ||
    !(value.passages ?? []).every(isPassage)
  ) {
    throw new Error("The coaching service sent an unexpected response.");
  }
  return { ...(value as CoachingResponse), passages: value.passages ?? [] };
}

const STATUS_MESSAGES: Record<number, string> = {
  400: "This move can't be coached because the position data is invalid.",
  502: "The coaching service didn't respond. Try again in a moment.",
  503: "Coaching isn't set up yet: the backend needs DEEPSEEK_API_KEY.",
};

export async function fetchCoaching(
  position: CriticalPosition,
  fetchImpl: typeof fetch = fetch,
  recentPassageIds: string[] = [],
): Promise<CoachingResponse> {
  let response: Response;
  try {
    response = await fetchImpl(COACH_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(coachingRequest(position, recentPassageIds)),
    });
  } catch {
    throw new Error(
      "Could not connect to the analysis service. Check that the backend is running.",
    );
  }
  if (!response.ok) {
    throw new Error(
      STATUS_MESSAGES[response.status] ??
        `Coaching failed (HTTP ${response.status}).`,
    );
  }
  return parseCoachingResponse(await response.json());
}

export function formatTheme(theme: string): string {
  const words = theme.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}
