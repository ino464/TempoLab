import {
  formatPuzzleTheme,
  formatTheme,
  MASTER_GAMES_CREDIT,
  numberedMoves,
  PUZZLES_CREDIT,
  type CitedGame,
  type CoachingState,
} from "./coaching";

function MasterGame({ game }: { game: CitedGame }) {
  return (
    <li>
      <p>
        {game.white} ({game.white_elo}) vs {game.black} ({game.black_elo}),{" "}
        {game.event}, {game.year}, {game.result}
      </p>
      <details className="pl-3">
        <summary className="cursor-pointer">Show the game</summary>
        <p className="mt-1 font-mono">
          {numberedMoves(game.moves, game.ply).map((move, ply) => (
            <span key={ply}>
              {move.highlight ? (
                <strong className="underline">{move.text}</strong>
              ) : (
                move.text
              )}{" "}
            </span>
          ))}
        </p>
      </details>
    </li>
  );
}

export function CoachingPanel({
  state,
  onRequest,
  critical = true,
}: {
  state: CoachingState | undefined;
  onRequest: () => void;
  /** Critical positions ask for coaching; other moves ask for an explanation. */
  critical?: boolean;
}) {
  const action = critical ? "Get coaching" : "Explain this move";
  if (!state || state.status === "error") {
    return (
      <div className="flex flex-col gap-2">
        <button
          type="button"
          onClick={onRequest}
          className="self-start border px-4 py-2"
        >
          {state ? "Try again" : action}
        </button>
        {state && <p role="alert">{state.message}</p>}
      </div>
    );
  }

  if (state.status === "loading") {
    return <p role="status">Your coach is looking at this position...</p>;
  }

  const { note, explanation, puzzles } = state.result;
  const practice = puzzles.length > 0 && (
    <div>
      <h4 className="font-semibold">Practice this pattern</h4>
      <ul className="mt-1 space-y-1 text-sm">
        {puzzles.map((puzzle) => (
          <li key={puzzle.id}>
            <a
              href={puzzle.url}
              target="_blank"
              rel="noreferrer"
              className="underline"
            >
              Puzzle {puzzle.id}
            </a>{" "}
            (rated {puzzle.rating}, you play {puzzle.solver}):{" "}
            {puzzle.themes.map(formatPuzzleTheme).join(", ")}
          </li>
        ))}
      </ul>
      <p className="mt-1 text-xs">{PUZZLES_CREDIT}</p>
    </div>
  );
  const sections = note
    ? [
        { title: "What went wrong", text: note.what_went_wrong },
        { title: "A better idea", text: note.better_idea },
      ]
    : explanation
      ? [
          { title: "What this move does", text: explanation.idea },
          { title: "What comes next", text: explanation.what_next },
        ]
      : null;
  const shown = note ?? explanation;
  if (!shown || !sections) {
    return (
      <div className="flex flex-col gap-2">
        <p>
          The coach&apos;s explanation didn&apos;t match Stockfish&apos;s
          analysis, so it was not shown. Stockfish&apos;s best line below is
          still accurate.
        </p>
        {practice}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2 border p-4">
      <p className="font-semibold">{shown.headline}</p>
      {sections.map((section) => (
        <div key={section.title}>
          <h4 className="font-semibold">{section.title}</h4>
          <p>{section.text}</p>
        </div>
      ))}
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
      {state.result.games.length > 0 && (
        <div>
          <h4 className="font-semibold">
            {note
              ? "Masters who found the better move"
              : "Masters who played this move too"}
          </h4>
          <ul className="mt-1 space-y-2 text-sm">
            {state.result.games.map((game) => (
              <MasterGame key={game.id} game={game} />
            ))}
          </ul>
          <p className="mt-1 text-xs">{MASTER_GAMES_CREDIT}</p>
        </div>
      )}
      {practice}
      {shown.themes.length > 0 && (
        <p className="text-sm">
          Themes: {shown.themes.map(formatTheme).join(", ")}
        </p>
      )}
    </div>
  );
}
