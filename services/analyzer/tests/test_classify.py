import unittest

import chess

from app.classify import classify, is_sacrifice, win_chance

START = chess.STARTING_FEN
AFTER_E4 = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
# White to move; the bishop on d3 can take on h7 with check.
GREEK_GIFT = "rnbq1rk1/ppppbppp/4pn2/8/3P4/3B1N2/PPP2PPP/RNBQK2R w KQ - 0 1"


def cp(value):
    return {"centipawns": value, "mate": None}


def move(played="e2e4", before=30, after=30, best="e2e4", second=None, **extra):
    return {
        "move": played,
        "fen_before": START,
        "fen_after": AFTER_E4,
        "best_move_before": best,
        "evaluation_before": cp(before),
        "evaluation_after": cp(after),
        "second_evaluation_before": cp(second) if second is not None else None,
        **extra,
    }


class WinChanceTests(unittest.TestCase):
    def test_level_position_is_fifty_percent(self):
        self.assertAlmostEqual(win_chance(cp(0), chess.WHITE, START), 50.0)

    def test_scores_are_turned_to_the_movers_side(self):
        white = win_chance(cp(300), chess.WHITE, START)
        black = win_chance(cp(300), chess.BLACK, START)
        self.assertGreater(white, 75)
        self.assertAlmostEqual(white + black, 100.0)

    def test_mate_scores(self):
        self.assertEqual(
            win_chance({"centipawns": None, "mate": 3}, chess.WHITE, START), 100
        )
        self.assertEqual(
            win_chance({"centipawns": None, "mate": -2}, chess.WHITE, START), 0
        )

    def test_missing_score(self):
        self.assertIsNone(win_chance(None, chess.WHITE, START))
        self.assertIsNone(win_chance(cp(None), chess.WHITE, START))


class ClassifyTests(unittest.TestCase):
    def test_blunder_mistake_and_good_by_lost_chances(self):
        self.assertEqual(classify(move("d2d4", 30, -400)), "blunder")
        self.assertEqual(classify(move("d2d4", 30, -150)), "mistake")
        self.assertEqual(classify(move("d2d4", 30, -20)), "good")

    def test_the_same_drop_matters_less_when_already_winning(self):
        self.assertEqual(classify(move("d2d4", 900, 700)), "good")
        self.assertEqual(classify(move("d2d4", 100, -100)), "mistake")

    def test_allowing_mate_is_a_blunder(self):
        allowed = move("d2d4", 30, 0)
        allowed["evaluation_after"] = {"centipawns": None, "mate": -2}
        self.assertEqual(classify(allowed), "blunder")

    def test_only_move_is_great(self):
        self.assertEqual(classify(move(before=30, after=30, second=-200)), "great")

    def test_best_move_with_a_close_alternative_is_good(self):
        self.assertEqual(classify(move(before=30, after=30, second=10)), "good")

    def test_old_analysis_without_a_second_choice_is_good(self):
        self.assertEqual(classify(move(before=30, after=30)), "good")

    def test_winning_capture_is_not_great(self):
        # 1. e4 d5: taking the pawn back is obvious even if it's the only move.
        fen = "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
        capture = move("e4d5", 0, 0, best="e4d5", second=-200, fen_before=fen)
        self.assertEqual(classify(capture), "good")

    def test_sound_sacrifice_is_brilliant(self):
        sac = move(
            "d3h7",
            150,
            150,
            best="d3h7",
            fen_before=GREEK_GIFT,
            fen_after="rnbq1rk1/ppppbppB/4pn2/8/3P4/5N2/PPP2PPP/RNBQK2R b KQ - 0 1",
        )
        self.assertEqual(classify(sac), "brilliant")

    def test_unsound_sacrifice_is_judged_by_the_eval(self):
        sac = move("d3h7", 150, -300, best="e1g1", fen_before=GREEK_GIFT)
        self.assertEqual(classify(sac), "blunder")


class SacrificeTests(unittest.TestCase):
    def test_piece_left_where_it_can_be_taken(self):
        board = chess.Board(GREEK_GIFT)
        self.assertTrue(is_sacrifice(board, chess.Move.from_uci("d3h7")))

    def test_quiet_developing_move_is_not(self):
        self.assertFalse(is_sacrifice(chess.Board(), chess.Move.from_uci("g1f3")))

    def test_pawn_moves_are_not(self):
        board = chess.Board(
            "rnbqkbnr/ppp1pppp/8/3p4/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 2"
        )
        self.assertFalse(is_sacrifice(board, chess.Move.from_uci("e2e4")))

    def test_piece_on_a_safe_square_is_not(self):
        # 1. e4 e5 2. Nf3 Nc6: nothing can take a bishop on c4.
        board = chess.Board(
            "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"
        )
        self.assertFalse(is_sacrifice(board, chess.Move.from_uci("f1c4")))


if __name__ == "__main__":
    unittest.main()
