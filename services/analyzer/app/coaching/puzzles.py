"""Practice puzzles from the Lichess puzzle database (CC0), picked by theme.

Download lichess_db_puzzle.csv.zst from https://database.lichess.org/#puzzles
into data/raw/, then build the index once:
    uv run python -m app.coaching.puzzles data/raw/lichess_db_puzzle.csv.zst

That writes data/raw/puzzles.sqlite (git-ignored). After a mistake, the coach
offers a couple of puzzles that train the same theme, near the player's level.
Puzzles never go to the LLM: they're picked by code and shown as they are.
"""

import csv
import io
import random
import sqlite3
import sys
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

import chess
from pydantic import BaseModel

from app.coaching.schemas import Theme

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "raw" / "puzzles.sqlite"
CREDIT = "Puzzles from the Lichess puzzle database (CC0)"

# Which Lichess puzzle themes train each of our themes. Themes with no good
# match (pawn structure, piece activity, other) get no puzzles.
LICHESS_THEMES: dict[Theme, tuple[str, ...]] = {
    "missed_mate": ("mateIn1", "mateIn2", "mateIn3"),
    "allowed_mate": ("mateIn1", "mateIn2", "backRankMate"),
    "hanging_piece": ("hangingPiece",),
    "tactics": (
        "fork",
        "pin",
        "skewer",
        "discoveredAttack",
        "doubleCheck",
        "deflection",
        "attraction",
    ),
    "king_safety": ("kingsideAttack", "exposedKing", "attackingF2F7"),
    "development": ("opening",),
    "endgame_technique": ("endgame", "rookEndgame", "pawnEndgame"),
}


class Puzzle(BaseModel):
    id: str  # Lichess puzzle ID
    fen: str  # the position the solver faces (after the opponent's move)
    solution: list[str]  # UCI, solver's move first
    rating: int
    themes: list[str]  # Lichess theme names
    url: str
    solver: str  # "white" or "black"


def read_rows(path: Path) -> Iterator[dict[str, str]]:
    """Rows of the puzzle CSV, read straight from .csv.zst or plain .csv."""
    with _open_text(path) as file:
        yield from csv.DictReader(file)


@contextmanager
def _open_text(path: Path) -> Iterator[io.TextIOBase]:
    if path.suffix != ".zst":
        with path.open(encoding="utf-8", newline="") as file:
            yield file
        return
    import zstandard  # only needed to build the index

    with path.open("rb") as raw:
        reader = zstandard.ZstdDecompressor().stream_reader(raw)
        yield io.TextIOWrapper(reader, encoding="utf-8", newline="")


def build_index(
    csv_path: Path,
    db_path: Path = DB_PATH,
    min_popularity: int = 85,
    min_plays: int = 1000,
    per_band: int = 300,
) -> int:
    """Keep well-liked, often-played puzzles. Returns how many were kept.

    For each theme and 100-point rating band, up to per_band puzzles are kept
    (most played first), so every level has plenty of variety without storing
    all ~5 million puzzles.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    db = sqlite3.connect(db_path)
    db.executescript(
        """
        CREATE TABLE puzzles (
            id TEXT PRIMARY KEY, fen TEXT, moves TEXT, rating INTEGER,
            plays INTEGER, themes TEXT
        );
        CREATE TEMP TABLE all_themes (theme TEXT, puzzle_id TEXT, rating INTEGER,
                                      plays INTEGER);
        """
    )
    wanted: dict[str, set[Theme]] = {}  # a Lichess theme can train several of ours
    for theme, lichess_names in LICHESS_THEMES.items():
        for name in lichess_names:
            wanted.setdefault(name, set()).add(theme)
    for row in read_rows(csv_path):
        try:
            rating, plays = int(row["Rating"]), int(row["NbPlays"])
            popularity = int(row["Popularity"])
        except (KeyError, ValueError):
            continue
        if popularity < min_popularity or plays < min_plays:
            continue
        names = row["Themes"].split()
        ours = set().union(*(wanted.get(name, set()) for name in names))
        if not ours:
            continue
        db.execute(
            "INSERT OR IGNORE INTO puzzles VALUES (?, ?, ?, ?, ?, ?)",
            (row["PuzzleId"], row["FEN"], row["Moves"], rating, plays, " ".join(names)),
        )
        db.executemany(
            "INSERT INTO all_themes VALUES (?, ?, ?, ?)",
            [(theme, row["PuzzleId"], rating, plays) for theme in ours],
        )
    db.executescript(
        f"""
        CREATE TABLE puzzle_themes AS
        SELECT theme, puzzle_id, rating FROM (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY theme, rating / 100 ORDER BY plays DESC
            ) AS rank
            FROM all_themes
        )
        WHERE rank <= {int(per_band)};
        CREATE INDEX puzzle_themes_lookup ON puzzle_themes (theme, rating);
        DELETE FROM puzzles WHERE id NOT IN (SELECT puzzle_id FROM puzzle_themes);
        """
    )
    kept = db.execute("SELECT COUNT(*) FROM puzzles").fetchone()[0]
    db.commit()
    db.execute("VACUUM")
    db.close()
    return kept


def pick(
    themes: Iterable[Theme],
    rating: int = 1500,
    limit: int = 2,
    recent_ids: Iterable[str] = (),
    db_path: Path = DB_PATH,
    rng: random.Random | None = None,
) -> list[Puzzle]:
    """Random puzzles for these themes within 150 points of the rating.

    Takes one puzzle per theme in turn, so two themes give one of each, and
    skips puzzles shown recently. Random on purpose: every lesson gets new ones.
    """
    themes = [theme for theme in sorted(set(themes)) if theme in LICHESS_THEMES]
    if not themes or not db_path.exists():
        return []
    rng = rng or random.Random()
    recent = set(recent_ids)
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        pools = []
        for theme in themes:
            rows = db.execute(
                """
                SELECT p.id, p.fen, p.moves, p.rating, p.themes
                FROM puzzle_themes t JOIN puzzles p ON p.id = t.puzzle_id
                WHERE t.theme = ? AND t.rating BETWEEN ? AND ?
                """,
                (theme, rating - 150, rating + 150),
            ).fetchall()
            fresh = [row for row in rows if row[0] not in recent]
            rng.shuffle(fresh)
            pools.append(fresh)
    finally:
        db.close()

    picked: dict[str, Puzzle] = {}
    while len(picked) < limit and any(pools):
        for pool in pools:
            while pool and pool[-1][0] in picked:
                pool.pop()
            if pool and len(picked) < limit:
                row = pool.pop()
                picked[row[0]] = _puzzle(row)
    return list(picked.values())


def _puzzle(row: tuple) -> Puzzle:
    puzzle_id, fen, moves, rating, themes = row
    # In the database, the FEN is before the opponent's move, which is the
    # first move listed. The solver starts after it.
    board = chess.Board(fen)
    first, *solution = moves.split()
    board.push_uci(first)
    return Puzzle(
        id=puzzle_id,
        fen=board.fen(),
        solution=solution,
        rating=rating,
        themes=themes.split(),
        url=f"https://lichess.org/training/{puzzle_id}",
        solver="white" if board.turn == chess.WHITE else "black",
    )


if __name__ == "__main__":
    kept = build_index(Path(sys.argv[1]))
    print(f"done: {kept} puzzles kept in {DB_PATH}")
