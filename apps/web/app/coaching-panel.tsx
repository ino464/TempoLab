import { formatTheme, type CoachingState } from "./coaching";

export function CoachingPanel({
  state,
  onRequest,
}: {
  state: CoachingState | undefined;
  onRequest: () => void;
}) {
  if (!state || state.status === "error") {
    return (
      <div className="flex flex-col gap-2">
        <button
          type="button"
          onClick={onRequest}
          className="self-start border px-4 py-2"
        >
          {state ? "Try coaching again" : "Get coaching"}
        </button>
        {state && <p role="alert">{state.message}</p>}
      </div>
    );
  }

  if (state.status === "loading") {
    return <p role="status">Your coach is looking at this position...</p>;
  }

  const { note } = state.result;
  if (!note) {
    return (
      <p>
        The coach&apos;s explanation didn&apos;t match Stockfish&apos;s
        analysis, so it was not shown. Stockfish&apos;s best line below is still
        accurate.
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-2 border p-4">
      <p className="font-semibold">{note.headline}</p>
      <div>
        <h4 className="font-semibold">What went wrong</h4>
        <p>{note.what_went_wrong}</p>
      </div>
      <div>
        <h4 className="font-semibold">A better idea</h4>
        <p>{note.better_idea}</p>
      </div>
      {state.result.passages.length > 0 && (
        <div>
          <h4 className="font-semibold">Sources</h4>
          <ul className="mt-1 space-y-2 text-sm">
            {state.result.passages.map((passage) => (
              <li key={passage.id}>
                <blockquote className="border-l-2 pl-3 italic">
                  {passage.text}
                </blockquote>
                {passage.source && <p className="pl-3">— {passage.source}</p>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {note.themes.length > 0 && (
        <p className="text-sm">
          Themes: {note.themes.map(formatTheme).join(", ")}
        </p>
      )}
    </div>
  );
}
