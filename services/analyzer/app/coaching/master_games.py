"""Index of master games by position, so the coach can cite real games.

Build once from Lumbra's Gigabase "OTB Elite - ELO > 2400" PGN (CC BY-NC 4.0):
    uv run python -m app.coaching.master_games data/raw/LumbrasGigabase_OTB_ELO2400.pgn

That writes data/raw/master_games.sqlite (git-ignored). Each game's first
moves are indexed by position, so a lookup answers "which masters reached this
exact position, and what did they play next?". Only moves are stored: the
database's evaluation marks ($2, $6, ...) count as annotations and are dropped.
"""

import re
import sqlite3
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import chess
import chess.polyglot

DB_PATH = Path(__file__).resolve().parents[2] / "data" / "raw" / "master_games.sqlite"
CREDIT = "Lumbra's Gigabase (CC BY-NC 4.0)"

_HEADER = re.compile(r'^\[(\w+) "(.*)"\]\s*$')
_FAST_CHESS = re.compile(
    r"blitz|bullet|rapid|armageddon|\b\d+\+\d+\b|\b\d+-0\b", re.IGNORECASE
)
_NOISE = re.compile(r"\{[^}]*\}|\([^()]*\)|\$\d+|\d+\.(?:\.\.)?|1-0|0-1|1/2-1/2|\*")


@dataclass(frozen=True)
class MasterGame:
    id: str  # citation ID, for example "G1834"
    white: str
    black: str
    white_elo: int
    black_elo: int
    event: str
    year: str
    result: str
    next_move: str  # UCI of the move played from the looked-up position
    moves: list[str]  # SAN of the whole game (up to MAX_STORED_PLIES)


MAX_STORED_PLIES = 120


def read_games(lines: Iterator[str]) -> Iterator[tuple[dict[str, str], str]]:
    """Yield (headers, movetext) for each game in a PGN text stream."""
    headers: dict[str, str] = {}
    movetext: list[str] = []
    for line in lines:
        match = _HEADER.match(line)
        if match:
            if movetext:
                yield headers, " ".join(movetext)
                headers, movetext = {}, []
            headers[match.group(1)] = match.group(2)
        elif line.strip():
            movetext.append(line.strip())
    if movetext:
        yield headers, " ".join(movetext)


def san_moves(movetext: str) -> list[str]:
    previous = None
    while previous != movetext:  # nested variations need several passes
        previous, movetext = movetext, _NOISE.sub(" ", movetext)
    return movetext.split()


def _elo(headers: dict[str, str], key: str) -> int:
    value = headers.get(key, "")
    return int(value) if value.isdigit() else 0


def _key(board: chess.Board) -> int:
    """Polyglot hash of the position, as a signed 64-bit int for SQLite."""
    value = chess.polyglot.zobrist_hash(board)
    return value - (1 << 64) if value >= (1 << 63) else value


def build_index(
    pgn_path: Path,
    db_path: Path = DB_PATH,
    min_elo: int = 2550,
    max_ply: int = 24,
    max_examples: int = 12,
) -> int:
    """Index games where both players are rated min_elo+. Returns games indexed.

    Only positions reached by at least two games are kept, with up to
    max_examples games each (highest-rated first), which keeps the file small.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db_path.unlink(missing_ok=True)
    db = sqlite3.connect(db_path)
    db.executescript(
        """
        CREATE TABLE games (
            id INTEGER PRIMARY KEY, white TEXT, black TEXT, white_elo INTEGER,
            black_elo INTEGER, event TEXT, date TEXT, result TEXT, moves TEXT
        );
        CREATE TEMP TABLE all_positions (key INTEGER, game_id INTEGER, next_uci TEXT);
        """
    )
    count, started = 0, time.monotonic()
    seen: set[tuple[str, str, str]] = set()
    with pgn_path.open(encoding="utf-8", errors="ignore") as file:
        for headers, movetext in read_games(file):
            white_elo, black_elo = _elo(headers, "WhiteElo"), _elo(headers, "BlackElo")
            if min(white_elo, black_elo) < min_elo:
                continue
            if headers.get("Source", "").startswith("Lichess"):
                continue  # Lichess broadcasts carry a different license (CC BY-SA)
            if headers.get("SetUp") == "1":
                continue  # games from a custom starting position
            if _FAST_CHESS.search(headers.get("Event", "")):
                continue  # keep classical games: better examples
            if not (headers.get("WhiteFideId") and headers.get("BlackFideId")):
                continue  # drops engine games, "NN" and unidentified players
            if not headers.get("Date", "")[:4].isdigit():
                continue  # a citation needs a year

            moves = san_moves(movetext)
            board = chess.Board()
            rows = []
            try:
                for san in moves[:max_ply]:
                    move = board.parse_san(san)
                    rows.append((_key(board), move.uci()))
                    board.push(move)
            except ValueError:
                continue  # skip games with broken movetext
            # The same game often arrives from several sources.
            fingerprint = (
                headers["WhiteFideId"],
                headers["BlackFideId"],
                " ".join(moves[:80]),
            )
            if fingerprint in seen:
                continue
            seen.add(fingerprint)
            count += 1
            db.execute(
                "INSERT INTO games VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    count,
                    headers.get("White", "?"),
                    headers.get("Black", "?"),
                    white_elo,
                    black_elo,
                    headers.get("Event", "?"),
                    headers.get("Date", "?"),
                    headers.get("Result", "*"),
                    " ".join(moves[:MAX_STORED_PLIES]),
                ),
            )
            db.executemany(
                "INSERT INTO all_positions VALUES (?, ?, ?)",
                [(key, count, uci) for key, uci in rows],
            )
            if count % 20000 == 0:
                print(f"{count} games indexed ({time.monotonic() - started:.0f}s)")

    db.executescript(
        f"""
        CREATE TABLE positions AS
        SELECT key, game_id, next_uci FROM (
            SELECT p.key, p.game_id, p.next_uci,
                   COUNT(*) OVER (PARTITION BY p.key) AS reached,
                   ROW_NUMBER() OVER (
                       PARTITION BY p.key
                       ORDER BY g.white_elo + g.black_elo DESC, g.date DESC
                   ) AS rank
            FROM all_positions p JOIN games g ON g.id = p.game_id
        )
        WHERE reached >= 2 AND rank <= {int(max_examples)};
        CREATE INDEX positions_key ON positions (key);
        DELETE FROM games WHERE id NOT IN (SELECT game_id FROM positions);
        """
    )
    db.commit()
    db.execute("VACUUM")
    db.close()
    return count


def lookup(fen: str, limit: int = 12, db_path: Path = DB_PATH) -> list[MasterGame]:
    """Master games that reached this position, highest-rated first.

    Keeps one game per pair of players, so the examples come from
    different matchups instead of one rivalry over and over.
    """
    if not db_path.exists():
        return []
    db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        rows = db.execute(
            """
            SELECT g.id, g.white, g.black, g.white_elo, g.black_elo, g.event,
                   g.date, g.result, p.next_uci, g.moves
            FROM positions p JOIN games g ON g.id = p.game_id
            WHERE p.key = ?
            ORDER BY g.white_elo + g.black_elo DESC
            """,
            (_key(chess.Board(fen)),),
        ).fetchall()
    finally:
        db.close()
    pairs: set[frozenset[str]] = set()
    games: list[MasterGame] = []
    for row in rows:
        pair = frozenset((row[1], row[2]))
        if pair in pairs:
            continue
        pairs.add(pair)
        games.append(_to_game(row))
        if len(games) == limit:
            break
    return games


def _to_game(row: tuple) -> MasterGame:
    return MasterGame(
        id=f"G{row[0]}",
        white=row[1],
        black=row[2],
        white_elo=row[3],
        black_elo=row[4],
        event=row[5],
        year=row[6][:4],
        result=row[7],
        next_move=row[8],
        moves=row[9].split(),
    )


if __name__ == "__main__":
    games = build_index(Path(sys.argv[1]))
    print(f"done: {games} games indexed into {DB_PATH}")
