import unittest
import unittest.mock

import chess

from app.coaching.coach import coaching_input_from_analysis
from app.coaching.pipeline import gather_evidence, is_legal_move, run_coaching
from app.coaching.schemas import GameExample, Passage

E4 = {
    "centipawn": 0,
    "ply": 1,
    "move": "e2e4",
    "fen_before": chess.STARTING_FEN,
    "fen_after": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    "best_move_before": "e2e4",
    "principal_variation_before": ["e2e4", "e7e5"],
    "evaluation_before": {"centipawns": 30, "mate": None},
    "best_move_after": "e7e5",
    "principal_variation_after": ["e7e5", "g1f3"],
    "evaluation_after": {"centipawns": 30, "mate": None},
}
EXPLANATION = {
    "headline": "1. e4 takes the center.",
    "idea": "It frees your bishop and queen.",
    "what_next": "Develop your knights next.",
    "key_line": ["e7e5"],
    "themes": ["development"],
    "citations": ["P1"],
}
PASSAGES = [Passage(id="P1", text="Take the center."), Passage(id="P2", text="x")]
GAME = GameExample(
    id="G1",
    white="Magnus Carlsen",
    black="Fabiano Caruana",
    white_elo=2830,
    black_elo=2800,
    event="Norway Chess",
    year="2019",
    result="1-0",
    next_move="e2e4",
    ply=0,
    moves=["e4"],
)


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.mocks = {}
        for name, value in (("retrieve", PASSAGES), ("examples_for", []), ("pick", [])):
            patcher = unittest.mock.patch(
                f"app.coaching.pipeline.{name}", return_value=value
            )
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)
        self.position = coaching_input_from_analysis(E4)

    def test_legality(self):
        self.assertTrue(is_legal_move(E4))
        self.assertFalse(is_legal_move({**E4, "move": "e2e5"}))
        self.assertFalse(is_legal_move({**E4, "fen_before": "not a fen"}))

    def test_mistakes_get_puzzles_and_masters_with_the_better_move(self):
        gather_evidence(self.position, "blunder", ["G1"], player_rating=1700)
        self.assertIsNone(self.mocks["examples_for"].call_args.kwargs["move"])
        self.assertEqual(self.mocks["pick"].call_args.kwargs["rating"], 1700)
        self.assertEqual(self.mocks["retrieve"].call_args.kwargs["label"], "blunder")

    def test_good_moves_get_masters_with_your_move_and_no_puzzles(self):
        gather_evidence(self.position, "great")
        self.assertEqual(self.mocks["examples_for"].call_args.kwargs["move"], "e2e4")
        self.mocks["pick"].assert_not_called()

    def test_failed_lookups_are_skipped(self):
        self.mocks["retrieve"].side_effect = OSError("disk")
        with self.assertLogs("app.coaching.pipeline", level="ERROR"):
            evidence = gather_evidence(self.position, "good")
        self.assertEqual(evidence.passages, [])

    def test_run_coaching_keeps_cited_passages_and_all_games(self):
        self.mocks["examples_for"].return_value = [GAME]  # not cited below
        outcome = run_coaching(E4, lambda messages: EXPLANATION)
        self.assertEqual((outcome.label, outcome.kind), ("good", "explanation"))
        self.assertIsNone(outcome.note)
        self.assertEqual(outcome.explanation.headline, EXPLANATION["headline"])
        self.assertEqual([p.id for p in outcome.passages], ["P1"])
        self.assertEqual([g.id for g in outcome.games], ["G1"])
        self.assertEqual(outcome.attempts, 1)


if __name__ == "__main__":
    unittest.main()
