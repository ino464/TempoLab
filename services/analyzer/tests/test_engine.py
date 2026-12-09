import unittest
from datetime import datetime, timedelta
from unittest.mock import MagicMock, patch

import chess
import chess.engine

from app.engine import StockfishSession, analyze_position


class EngineProvenanceTests(unittest.TestCase):
    def test_records_actual_search_details_and_closes_engine(self):
        engine = MagicMock()
        engine.id = {"name": "Stockfish test version"}
        engine.analyse.return_value = {
            "score": chess.engine.PovScore(chess.engine.Cp(25), chess.WHITE),
            "pv": [chess.Move.from_uci("e2e4")],
            "depth": 7,
        }
        with (
            patch("app.engine.STOCKFISH_PATH") as path,
            patch(
                "app.engine.chess.engine.SimpleEngine.popen_uci", return_value=engine
            ),
            patch("app.engine.perf_counter", side_effect=[10.0, 10.125]),
        ):
            path.is_file.return_value = True
            result = analyze_position(chess.STARTING_FEN, depth=8)

        provenance = result["provenance"]
        self.assertEqual(provenance["engine_name"], "Stockfish test version")
        self.assertEqual(provenance["requested_depth"], 8)
        self.assertEqual(provenance["reported_depth"], 7)
        self.assertEqual(provenance["search_duration_ms"], 125.0)
        self.assertEqual(
            datetime.fromisoformat(provenance["search_started_at"]).utcoffset(),
            timedelta(0),
        )
        engine.quit.assert_called_once()

    def test_missing_reported_depth_is_not_assumed(self):
        engine = MagicMock()
        engine.id = {"name": "Stockfish"}
        engine.analyse.return_value = {
            "score": chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE),
        }
        with (
            patch("app.engine.STOCKFISH_PATH") as path,
            patch(
                "app.engine.chess.engine.SimpleEngine.popen_uci", return_value=engine
            ),
        ):
            path.is_file.return_value = True
            result = analyze_position(chess.STARTING_FEN, depth=8)
        self.assertIsNone(result["provenance"]["reported_depth"])

    def test_reports_the_second_choice(self):
        engine = MagicMock()
        engine.id = {"name": "Stockfish"}
        engine.analyse.return_value = [
            {
                "score": chess.engine.PovScore(chess.engine.Cp(40), chess.WHITE),
                "pv": [chess.Move.from_uci("e2e4"), chess.Move.from_uci("e7e5")],
                "depth": 8,
            },
            {
                "score": chess.engine.PovScore(chess.engine.Cp(-20), chess.WHITE),
                "pv": [chess.Move.from_uci("a2a3")],
                "depth": 8,
            },
        ]
        with (
            patch("app.engine.STOCKFISH_PATH") as path,
            patch(
                "app.engine.chess.engine.SimpleEngine.popen_uci", return_value=engine
            ),
        ):
            path.is_file.return_value = True
            result = analyze_position(chess.STARTING_FEN, depth=8)
        self.assertEqual(engine.analyse.call_args.kwargs["multipv"], 2)
        self.assertEqual(result["best_move"], "e2e4")
        self.assertEqual(result["second_best_move"], "a2a3")
        self.assertEqual(result["second_principal_variation"], ["a2a3"])
        self.assertEqual(result["second_evaluation"], {"centipawns": -20, "mate": None})

    def test_a_single_legal_move_has_no_second_choice(self):
        engine = MagicMock()
        engine.id = {"name": "Stockfish"}
        engine.analyse.return_value = [
            {
                "score": chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE),
                "pv": [chess.Move.from_uci("e2e4")],
            }
        ]
        with (
            patch("app.engine.STOCKFISH_PATH") as path,
            patch(
                "app.engine.chess.engine.SimpleEngine.popen_uci", return_value=engine
            ),
        ):
            path.is_file.return_value = True
            result = analyze_position(chess.STARTING_FEN, depth=8)
        self.assertIsNone(result["second_best_move"])
        self.assertIsNone(result["second_evaluation"])

    def test_a_session_reuses_one_engine_and_closes_it(self):
        engine = MagicMock()
        engine.id = {"name": "Stockfish"}
        engine.analyse.return_value = {
            "score": chess.engine.PovScore(chess.engine.Cp(0), chess.WHITE),
            "pv": [chess.Move.from_uci("e2e4")],
        }
        with (
            patch("app.engine.STOCKFISH_PATH") as path,
            patch(
                "app.engine.chess.engine.SimpleEngine.popen_uci", return_value=engine
            ) as popen,
        ):
            path.is_file.return_value = True
            with StockfishSession() as session:
                analyze_position(chess.STARTING_FEN, depth=8, session=session)
                analyze_position(chess.STARTING_FEN, depth=8, session=session)
                engine.quit.assert_not_called()
        popen.assert_called_once()
        self.assertEqual(engine.analyse.call_count, 2)
        engine.quit.assert_called_once()

    def test_a_session_that_is_never_used_starts_no_engine(self):
        with (
            patch("app.engine.chess.engine.SimpleEngine.popen_uci") as popen,
            StockfishSession(),
        ):
            pass
        popen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
