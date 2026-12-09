import unittest

from app.coaching.prompt import build_messages, format_evaluation
from app.coaching.schemas import CoachingInput, GameExample, Passage
from app.schemas import EngineEvaluation

# After 1.f3 e5 2.g4, Black missed Qh4# and played Nc6.
FEN = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"


def position(**overrides):
    data = {
        "fen_before": FEN,
        "move_played": "b8c6",
        "evaluation_before": {"centipawns": None, "mate": -1},
        "evaluation_after": {"centipawns": -50, "mate": None},
        "centipawn_change": None,
        "best_move": "d8h4",
        "principal_variation": ["d8h4"],
        "refutation_line": ["f1g2", "g8f6"],
    }
    data.update(overrides)
    return CoachingInput.model_validate(data)


class PromptTests(unittest.TestCase):
    def test_messages_have_system_rules_and_schema(self):
        system, user = build_messages(position())
        self.assertEqual(system["role"], "system")
        self.assertIn("Only mention moves", system["content"])
        self.assertIn('"headline"', system["content"])
        self.assertEqual(user["role"], "user")

    def test_engine_lines_are_numbered_san(self):
        user = build_messages(position())[1]["content"]
        self.assertIn("Move played: 2... Nc6 (b8c6)", user)
        self.assertIn("Best move: 2... Qh4# (d8h4)", user)
        self.assertIn("Best line: 2... Qh4#", user)
        self.assertIn("Refutation after the played move: 3. Bg2 Nf6", user)
        self.assertIn("Eval before: mate in 1 for Black", user)

    def test_empty_rag_slot(self):
        user = build_messages(position())[1]["content"]
        self.assertIn("## Reference passages\n(none)", user)

    def test_master_games_render_with_ids_and_the_move_played(self):
        game = GameExample(
            id="G7",
            white="Magnus Carlsen",
            black="Fabiano Caruana",
            white_elo=2830,
            black_elo=2800,
            event="Norway Chess",
            year="2019",
            result="0-1",
            next_move="d8h4",
            ply=3,
            moves=["f3", "e5", "g4", "Qh4#"],
        )
        user = build_messages(position(games=[game]))[1]["content"]
        self.assertIn(
            "[G7] Magnus Carlsen (2830) vs Fabiano Caruana (2800), Norway Chess, "
            "2019, result 0-1. Fabiano Caruana played 2... Qh4# here.",
            user,
        )
        self.assertNotIn("e5 g4", user)  # the rest of the game stays out

    def test_similar_games_give_reasons_and_no_moves(self):
        game = GameExample(
            id="G9",
            white="Magnus Carlsen",
            black="Fabiano Caruana",
            white_elo=2830,
            black_elo=2800,
            event="Norway Chess",
            year="2019",
            result="1-0",
            next_move="a1a7",
            ply=70,
            moves=[],
            match="similar",
            similarity=0.8,
            reasons=["Same material: R+N vs R", "Also fork"],
        )
        user = build_messages(position(games=[game]))[1]["content"]
        self.assertIn(
            "result 1-0. Similar position, not this one "
            "(Same material: R+N vs R; Also fork).",
            user,
        )
        self.assertNotIn("played", user.split("[G9]")[1].split("\n")[0])

    def test_no_master_games(self):
        user = build_messages(position())[1]["content"]
        self.assertIn("## Master games from this position\n(none)", user)

    def test_passages_render_with_ids(self):
        passages = [Passage(id="P1", text="Checks first.", source="Coaching notes")]
        user = build_messages(position(passages=passages))[1]["content"]
        self.assertIn("[P1] (source: Coaching notes)\nChecks first.", user)

    def test_illegal_engine_moves_are_dropped(self):
        user = build_messages(position(principal_variation=["d8h4", "a1a8"]))[1][
            "content"
        ]
        self.assertIn("Best line: 2... Qh4#\n", user)

    def test_longer_line_numbers_each_white_move(self):
        user = build_messages(position(principal_variation=["d8h4"]))[1]["content"]
        self.assertIn("Refutation after the played move: 3. Bg2 Nf6", user)
        start = position(
            fen_before="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            move_played="e2e4",
            best_move="e2e4",
            principal_variation=["e2e4", "e7e5", "g1f3", "b8c6"],
            refutation_line=[],
        )
        self.assertIn(
            "Best line: 1. e4 e5 2. Nf3 Nc6", build_messages(start)[1]["content"]
        )

    def test_format_evaluation(self):
        self.assertEqual(
            format_evaluation(EngineEvaluation(centipawns=12, mate=None)),
            "+0.12 (about equal)",
        )
        self.assertEqual(
            format_evaluation(EngineEvaluation(centipawns=-250, mate=None)),
            "-2.50 (Black is better)",
        )
        self.assertEqual(
            format_evaluation(EngineEvaluation(centipawns=None, mate=3)),
            "mate in 3 for White",
        )


if __name__ == "__main__":
    unittest.main()
