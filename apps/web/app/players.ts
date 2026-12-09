export type Player = { name: string; elo: number | null };

/** Player names and ratings from a PGN's headers, for the summary card. */
export function players(pgn: string): { white: Player; black: Player } {
  const tag = (name: string) =>
    new RegExp(`\\[${name}\\s+"([^"]*)"\\]`).exec(pgn)?.[1]?.trim() ?? "";
  const player = (side: "White" | "Black"): Player => {
    const name = tag(side);
    const elo = /^\d{3,4}$/.test(tag(`${side}Elo`))
      ? Number(tag(`${side}Elo`))
      : null;
    return { name: name && name !== "?" ? name : side, elo };
  };
  return { white: player("White"), black: player("Black") };
}
