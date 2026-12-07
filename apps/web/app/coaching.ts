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

/** A verified note, or `note: null` with the issues that blocked it. */
export type CoachingResponse = {
  note: CoachingNote | null;
  issues: CoachingIssue[];
  attempts: number;
};

export type CoachingState =
  | { status: "loading" }
  | { status: "done"; result: CoachingResponse }
  | { status: "error"; message: string };

/** Request body for /api/v1/coach. Older saved files may lack the "after" line. */
export function coachingRequest(position: CriticalPosition) {
  return {
    ...position,
    best_move_after: position.best_move_after ?? null,
    principal_variation_after: position.principal_variation_after ?? [],
  };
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
    typeof value.attempts !== "number"
  ) {
    throw new Error("The coaching service sent an unexpected response.");
  }
  return value as CoachingResponse;
}

const STATUS_MESSAGES: Record<number, string> = {
  400: "This move can't be coached because the position data is invalid.",
  502: "The coaching service didn't respond. Try again in a moment.",
  503: "Coaching isn't set up yet: the backend needs DEEPSEEK_API_KEY.",
};

export async function fetchCoaching(
  position: CriticalPosition,
  fetchImpl: typeof fetch = fetch,
): Promise<CoachingResponse> {
  let response: Response;
  try {
    response = await fetchImpl(COACH_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(coachingRequest(position)),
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
