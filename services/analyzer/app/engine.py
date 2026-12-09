import os
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Self

import chess
import chess.engine

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_STOCKFISH_PATH = (
    REPOSITORY_ROOT / "tools" / "stockfish" / "stockfish-windows-x86-64-universal.exe"
)
# Set STOCKFISH_PATH to use another build, such as the Linux one in Docker.
STOCKFISH_PATH = Path(os.environ.get("STOCKFISH_PATH") or DEFAULT_STOCKFISH_PATH)


def _evaluation(info: chess.engine.InfoDict) -> dict[str, int | None]:
    score = info["score"].white()
    return {"centipawns": score.score(), "mate": score.mate()}


class StockfishSession:
    """One Stockfish process for many positions, started on first use.

    Starting Stockfish for every position is slow, and a running engine keeps
    its hash table, so neighbouring positions in a game search faster.
    """

    def __init__(self) -> None:
        self._engine: chess.engine.SimpleEngine | None = None

    def engine(self) -> chess.engine.SimpleEngine:
        if self._engine is None:
            if not STOCKFISH_PATH.is_file():
                raise FileNotFoundError("Stockfish executable not found")
            self._engine = chess.engine.SimpleEngine.popen_uci(str(STOCKFISH_PATH))
        return self._engine

    def close(self) -> None:
        if self._engine is not None:
            self._engine.quit()
            self._engine = None

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()


def analyze_position(
    fen: str, depth: int = 14, session: StockfishSession | None = None
) -> dict[str, object]:
    """Stockfish's best line, plus its second choice for judging "only moves".

    Pass a session to reuse one engine across positions; without one, a
    Stockfish process is started and closed just for this position.
    """
    if depth < 1:
        raise ValueError("Analysis Depth must be atleast 1.")

    try:
        board = chess.Board(fen)
    except ValueError as error:
        raise ValueError(f"Invalid FEN string: {error}")
    if not board.is_valid():
        raise ValueError("Invalid FEN string: The position is not valid.")

    if session is None:
        with StockfishSession() as own_session:
            return analyze_position(fen, depth, own_session)

    engine = session.engine()
    search_started_at = datetime.now(UTC).isoformat()
    search_start = perf_counter()
    infos = engine.analyse(board, chess.engine.Limit(depth=depth), multipv=2)
    search_duration_ms = (perf_counter() - search_start) * 1000
    engine_name = engine.id.get("name", "Stockfish")

    if isinstance(infos, dict):  # some engines ignore multipv
        infos = [infos]
    info = infos[0]
    principal_variation = info.get("pv", [])
    # With one legal move there is no second choice.
    second = infos[1] if len(infos) > 1 and infos[1].get("pv") else None

    return {
        "fen": board.fen(),
        "evaluation": _evaluation(info),
        "best_move": principal_variation[0].uci() if principal_variation else None,
        "principal_variation": [move.uci() for move in principal_variation],
        "second_best_move": second["pv"][0].uci() if second else None,
        "second_principal_variation": (
            [move.uci() for move in second["pv"]] if second else []
        ),
        "second_evaluation": _evaluation(second) if second else None,
        "depth": info.get("depth", depth),
        "engine": engine_name,
        "provenance": {
            "engine_name": engine_name,
            "requested_depth": depth,
            "reported_depth": info.get("depth"),
            "search_duration_ms": round(search_duration_ms, 2),
            "search_started_at": search_started_at,
        },
    }
