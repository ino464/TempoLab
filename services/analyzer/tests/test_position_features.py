import unittest

import chess

from app.coaching.position_features import (
    features,
    game_phase,
    material_bucket,
    material_code,
    material_from_code,
    material_similarity,
    piece_similarity,
    similarity,
    situation_bits,
    situations,
    situations_from_bits,
)


def board(fen):
    return chess.Board(fen)


def tags(fen, uci):
    position = board(fen)
    return situations(position, chess.Move.from_uci(uci))


class PhaseTests(unittest.TestCase):
    def test_full_board_is_early_middlegame(self):
        self.assertEqual(game_phase(chess.Board()), "early_middlegame")

    def test_traded_down_board_is_late_middlegame(self):
        # Queens and a rook each, plus a minor: 9+9+5+5+3+3 = 34
        fen = "r3k1n1/pppq1ppp/8/8/8/8/PPPQ1PPP/R3K1N1 w Qq - 0 20"
        self.assertEqual(game_phase(board(fen)), "late_middlegame")

    def test_rook_and_knight_each_is_endgame(self):
        fen = "4k3/r4n2/8/8/8/8/R4N2/4K3 w - - 0 40"
        self.assertEqual(game_phase(board(fen)), "endgame")


class SituationTests(unittest.TestCase):
    def test_knight_fork_of_king_and_rook(self):
        fen = "r3k3/8/8/1N6/8/8/8/4K3 w - - 0 1"
        self.assertIn("fork", tags(fen, "b5c7"))
        self.assertIn("check", tags(fen, "b5c7"))

    def test_pin_against_the_king(self):
        fen = "4k3/8/4n3/8/8/8/8/R5K1 w - - 0 1"
        self.assertIn("pin", tags(fen, "a1e1"))
        self.assertNotIn("pin", tags(fen, "a1b1"))

    def test_skewer_of_king_and_rook(self):
        fen = "8/1r6/8/3k4/8/8/8/4KB2 w - - 0 1"
        self.assertIn("skewer", tags(fen, "f1g2"))
        self.assertNotIn("skewer", tags(fen, "f1d3"))

    def test_capture_and_retreat(self):
        fen = "4k3/8/8/3p4/4N3/8/8/4K3 w - - 0 1"
        self.assertEqual(tags(fen, "e4c3") & {"retreat", "capture"}, {"retreat"})
        self.assertIn("capture", tags("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1", "e4d5"))

    def test_pawn_storm_towards_the_king(self):
        fen = "6k1/5ppp/8/8/6P1/8/5P1P/6K1 w - - 0 25"
        self.assertIn("pawn_storm", tags(fen, "g4g5"))
        self.assertNotIn("pawn_storm", tags(fen, "f2f3"))

    def test_passed_pawn_and_king_activity(self):
        fen = "8/8/4k3/8/1P6/8/8/4K3 w - - 0 50"
        self.assertIn("passed_pawn", tags(fen, "b4b5"))
        self.assertIn("king_activity", tags(fen, "e1e2"))


class SimilarityTests(unittest.TestCase):
    def test_a_position_matches_itself_perfectly(self):
        position = chess.Board()
        a = features(position, chess.Move.from_uci("e2e4"), eco="C20")
        self.assertAlmostEqual(similarity(a, a), 1.0)

    def test_mirror_image_matches_from_the_movers_side(self):
        white = board("4k3/r4n2/8/8/8/8/R4N2/4K3 w - - 0 40")
        black = white.mirror()
        a = features(white, chess.Move.from_uci("a2a3"))
        b = features(black, chess.Move.from_uci("a7a6"))
        self.assertAlmostEqual(piece_similarity(a, b), 1.0)

    def test_endgames_with_the_same_material_rank_higher(self):
        coached = features(
            board("4k3/4n3/8/8/3P4/8/4B3/4K3 w - - 0 50"),
            chess.Move.from_uci("e1d2"),
        )
        same_material = features(
            board("4k3/3n4/8/8/3P4/8/4B3/4K3 w - - 0 50"),
            chess.Move.from_uci("e1d2"),
        )
        other_material = features(
            board("4k3/4r3/8/8/3P4/8/4B3/4K3 w - - 0 50"),
            chess.Move.from_uci("e1d2"),
        )
        self.assertEqual(material_similarity(coached, same_material), 1.0)
        self.assertLess(material_similarity(coached, other_material), 1.0)
        self.assertGreater(
            similarity(coached, same_material), similarity(coached, other_material)
        )

    def test_early_middlegame_weights_pieces_most(self):
        start = chess.Board()
        coached = features(start, chess.Move.from_uci("g1f3"))
        moved_pawn = chess.Board()
        moved_pawn.push_san("a3")
        moved_pawn.push_san("a6")
        close = features(moved_pawn, chess.Move.from_uci("g1f3"))
        self.assertGreater(similarity(coached, close), 0.8)


class EncodingTests(unittest.TestCase):
    def test_situations_round_trip(self):
        found = frozenset({"fork", "check", "king_activity"})
        self.assertEqual(situations_from_bits(situation_bits(found)), found)

    def test_material_round_trips_and_buckets_ignore_pawns(self):
        start = features(chess.Board(), chess.Move.from_uci("e2e4"))
        self.assertEqual(material_from_code(material_code(start)), start.material)
        no_a_pawn = chess.Board()
        no_a_pawn.remove_piece_at(chess.A2)
        fewer = features(no_a_pawn, chess.Move.from_uci("e2e4"))
        self.assertEqual(material_bucket(start), material_bucket(fewer))
        self.assertNotEqual(material_code(start), material_code(fewer))


if __name__ == "__main__":
    unittest.main()
