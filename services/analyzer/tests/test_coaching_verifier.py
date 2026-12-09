import unittest

from app.coaching.schemas import CoachingInput, CoachingNote, GameExample, Passage
from app.coaching.verifier import verify

# After 1.f3 e5 2.g4, Black can mate with Qh4#. Black played Nc6 instead.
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


def note(**overrides):
    data = {
        "headline": "Look for checks first: Qh4# was mate in one.",
        "what_went_wrong": "Nc6 develops, but after Bg2 White covers the weak squares.",
        "better_idea": "The pawn on e4 is irrelevant; the h4-e1 diagonal is open.",
        "better_move": "d8h4",
        "key_line": ["d8h4"],
        "themes": ["missed_mate"],
        "citations": [],
    }
    data.update(overrides)
    return CoachingNote.model_validate(data)


def codes(issues):
    return [issue.code for issue in issues]


class VerifierTests(unittest.TestCase):
    def test_consistent_note_has_no_issues(self):
        self.assertEqual(verify(note(), position()), [])

    def test_illegal_better_move(self):
        issues = verify(note(better_move="d8h5"), position())
        self.assertEqual(codes(issues), ["illegal_better_move"])

    def test_legal_but_not_engine_best(self):
        issues = verify(note(better_move="g8f6"), position())
        self.assertEqual(codes(issues), ["better_move_not_engine_best"])

    def test_key_line_with_illegal_move(self):
        issues = verify(note(key_line=["d8h4", "a1a8"]), position())
        self.assertEqual(codes(issues), ["illegal_key_line_move"])

    def test_key_line_that_leaves_the_engine_line(self):
        issues = verify(note(key_line=["g8f6"]), position())
        self.assertEqual(codes(issues), ["key_line_not_engine_line"])

    def test_text_mentions_a_move_engine_never_considered(self):
        issues = verify(note(better_idea="Bb4 was also strong."), position())
        self.assertEqual(codes(issues), ["unverified_move_in_text"])

    def test_numbered_pawn_move_is_checked(self):
        issues = verify(note(better_idea="Even 2...d5 is fine."), position())
        self.assertEqual(codes(issues), ["unverified_move_in_text"])

    def test_square_names_are_not_moves(self):
        text = "The e4 square and the h4-e1 diagonal matter."
        self.assertEqual(verify(note(better_idea=text), position()), [])

    def test_castling_and_check_suffixes(self):
        issues = verify(note(headline="Qh4+ wins; O-O was impossible."), position())
        self.assertEqual(codes(issues), ["unverified_move_in_text"])
        self.assertIn("O-O", issues[0].detail)

    def test_thinking_aloud_is_rejected(self):
        rambling = note(
            better_idea="The queen looks pinned by the bishop? No, it's on the "
            "other diagonal. Wait, actually the diagonal is open."
        )
        self.assertEqual(codes(verify(rambling, position())), ["thinking_aloud"])
        fine = note(better_idea="Why does Qh4 work? The h4-e1 diagonal is open.")
        self.assertEqual(verify(fine, position()), [])

    def test_citations_must_match_passages(self):
        self.assertEqual(
            codes(verify(note(citations=["P1"]), position())), ["unknown_citation"]
        )
        with_passage = position(passages=[Passage(id="P1", text="Check first.")])
        self.assertEqual(verify(note(citations=["P1"]), with_passage), [])

    def test_game_citations_must_match_games(self):
        game = GameExample(
            id="G7",
            white="A",
            black="B",
            white_elo=2700,
            black_elo=2700,
            event="E",
            year="2019",
            result="1-0",
            next_move="d8h4",
            ply=3,
            moves=["f3", "e5", "g4", "Qh4#"],
        )
        self.assertEqual(
            codes(verify(note(citations=["G7"]), position())), ["unknown_citation"]
        )
        self.assertEqual(verify(note(citations=["G7"]), position(games=[game])), [])

    def test_game_ids_in_text_must_be_real(self):
        issues = verify(note(better_idea="Same idea as in G99."), position())
        self.assertEqual(codes(issues), ["unknown_citation"])


if __name__ == "__main__":
    unittest.main()
