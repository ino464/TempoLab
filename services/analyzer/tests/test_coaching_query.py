import unittest

import chess

from app.coaching.query import position_themes
from app.coaching.schemas import CoachingInput


def position(fen, move, before=None, after=None, refutation=(), best=None):
    return CoachingInput.model_validate(
        {
            "fen_before": fen,
            "move_played": move,
            "evaluation_before": before or {"centipawns": 0, "mate": None},
            "evaluation_after": after or {"centipawns": 0, "mate": None},
            "centipawn_change": None,
            "best_move": best,
            "principal_variation": [best] if best else [],
            "refutation_line": list(refutation),
        }
    )


class PositionThemeTests(unittest.TestCase):
    def test_missed_mate_in_one(self):
        # After 1.f3 e5 2.g4, Black played Nc6 instead of Qh4#.
        fen = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
        themes = position_themes(
            position(fen, "b8c6", before={"centipawns": None, "mate": -1})
        )
        self.assertIn("missed_mate", themes)
        self.assertIn("development", themes)

    def test_allowed_mate_with_a_pawn_push(self):
        # After 1.f3 e5, White plays 2.g4?? and Black mates with Qh4#.
        fen = "rnbqkbnr/pppp1ppp/8/4p3/8/5P2/PPPPP1PP/RNBQKBNR w KQkq - 0 2"
        themes = position_themes(
            position(
                fen,
                "g2g4",
                after={"centipawns": None, "mate": -1},
                refutation=["d8h4"],
            )
        )
        self.assertTrue(
            {"allowed_mate", "pawn_structure", "king_safety", "tactics"} <= themes
        )

    def test_hanging_piece(self):
        # After 1.e4 e5 2.Nf3 Nc6, Ng5 leaves the knight attacked by the queen
        # on d8 with nothing defending it.
        board = chess.Board()
        for uci in ("e2e4", "e7e5", "g1f3", "b8c6"):
            board.push_uci(uci)
        themes = position_themes(position(board.fen(), "f3g5", refutation=["d8g5"]))
        self.assertIn("hanging_piece", themes)
        self.assertIn("tactics", themes)

    def test_quiet_endgame_move(self):
        fen = "8/5k2/8/3R4/8/8/5PPP/6K1 w - - 0 40"
        themes = position_themes(position(fen, "g1f1"))
        self.assertEqual(themes, {"endgame_technique"})

    def test_falls_back_to_other(self):
        board = chess.Board()
        board.push_uci("e2e4")
        board.push_uci("e7e5")
        for uci in ("g1f3", "b8c6", "f1c4", "g8f6", "b1c3", "f8c5"):
            board.push_uci(uci)
        themes = position_themes(position(board.fen(), "e1g1"))
        self.assertEqual(themes, {"other"})


if __name__ == "__main__":
    unittest.main()
