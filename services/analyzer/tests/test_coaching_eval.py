import json
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app, get_complete_json
from evaluation.coaching import coach_moves, format_summary, load_moves, summarize

FEN = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
PROVENANCE = {
    "engine_name": "Stockfish 19",
    "requested_depth": 14,
    "reported_depth": 14,
    "search_duration_ms": 5.0,
    "search_started_at": "2026-12-07T00:00:00+00:00",
}
MOVE = {
    "centipawn": None,
    "ply": 4,
    "move": "b8c6",
    "fen_before": FEN,
    "fen_after": "r1bqkbnr/pppp1ppp/2n5/4p3/6P1/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
    "best_move_before": "d8h4",
    "principal_variation_before": ["d8h4"],
    "evaluation_before": {"centipawns": None, "mate": -1},
    "provenance_before": PROVENANCE,
    "best_move_after": "f1g2",
    "principal_variation_after": ["f1g2", "g8f6"],
    "evaluation_after": {"centipawns": -50, "mate": None},
    "provenance_after": PROVENANCE,
}
NOTE = {
    "headline": "Look for checks first: 2... Qh4# was mate in one.",
    "what_went_wrong": "2... Nc6 develops, but after 3. Bg2 the chance is gone.",
    "better_idea": "White's pawn moves opened the h4-e1 diagonal to the king.",
    "better_move": "d8h4",
    "key_line": ["d8h4"],
    "themes": ["missed_mate"],
    "citations": [],
}

MATE_IN_ONE = {
    **MOVE,
    "ply": 5,
    "move": "d8h4",
    "fen_after": "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
    "evaluation_after": {"centipawns": None, "mate": 0},
    "principal_variation_after": [],
}
EXPLANATION = {
    "headline": "2... Qh4# is checkmate.",
    "idea": "The open diagonal leaves White's king with no escape.",
    "what_next": "The game is over.",
    "key_line": [],
    "themes": ["missed_mate"],
    "citations": [],
}


def fake_deepseek(messages):
    """A note that passes for mistakes, and one that fails for explanations."""
    if "This move was fine" in messages[0]["content"]:
        return {**EXPLANATION, "idea": "Bb4 was also strong."}
    return NOTE


class CoachingEvalTests(unittest.TestCase):
    def setUp(self):
        app.dependency_overrides[get_complete_json] = lambda: fake_deepseek
        self.addCleanup(app.dependency_overrides.clear)
        for name in ("examples_for", "pick", "retrieve"):
            patcher = unittest.mock.patch(
                f"app.coaching.pipeline.{name}", return_value=[]
            )
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(app, raise_server_exceptions=False)

    def test_counts_passes_and_failures_per_label(self):
        results = coach_moves([MOVE, MATE_IN_ONE], self.client)
        self.assertEqual([r.label for r in results], ["blunder", "good"])
        self.assertEqual([r.passed for r in results], [True, False])
        self.assertEqual(results[1].attempts, 2)
        self.assertIn("unverified_move_in_text", results[1].issues)

        summary = summarize(results)
        self.assertEqual(summary["overall"]["passed"], 1)
        self.assertEqual(summary["overall"]["pass_rate"], 0.5)
        self.assertEqual(list(summary["by_label"]), ["blunder", "good"])
        self.assertEqual(summary["by_label"]["good"]["pass_rate"], 0.0)
        table = format_summary(summary)
        self.assertIn("blunder", table)
        self.assertIn("unverified_move_in_text: 1", table)

    def test_http_errors_are_counted_separately(self):
        illegal = {**MOVE, "move": "e1e8"}
        summary = summarize(coach_moves([illegal], self.client))
        self.assertEqual(summary["overall"]["errors"], 1)
        self.assertIsNone(summary["overall"]["pass_rate"])

    def test_loads_moves_from_a_saved_analysis(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "game.json"
        saved = {
            "format": "tempolab-analysis",
            "version": 1,
            "pgn": "",
            "result": {"analysis": [MOVE], "critical_positions": []},
        }
        path.write_text(json.dumps(saved))
        self.assertEqual(load_moves(path)[0]["move"], "b8c6")
        path.write_text("{}")
        with self.assertRaises(ValueError):
            load_moves(path)


if __name__ == "__main__":
    unittest.main()
