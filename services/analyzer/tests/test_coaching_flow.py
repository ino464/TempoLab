import unittest

from app.coaching.coach import coach_position, coaching_input_from_analysis

# After 1.f3 e5 2.g4, Black missed Qh4# and played Nc6.
FEN = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"

GOOD = {
    "headline": "Look for checks first: 2... Qh4# was mate in one.",
    "what_went_wrong": "2... Nc6 develops, but after 3. Bg2 the chance is gone.",
    "better_idea": "White's pawn moves opened the h4-e1 diagonal to the king.",
    "better_move": "d8h4",
    "key_line": ["d8h4"],
    "themes": ["missed_mate"],
    "citations": [],
}

ANALYSIS = {
    "centipawn": None,
    "ply": 4,
    "move": "b8c6",
    "fen_before": FEN,
    "fen_after": "r1bqkbnr/pppp1ppp/2n5/4p3/6P1/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
    "best_move_before": "d8h4",
    "principal_variation_before": ["d8h4"],
    "evaluation_before": {"centipawns": None, "mate": -1},
    "best_move_after": "f1g2",
    "principal_variation_after": ["f1g2", "g8f6"],
    "evaluation_after": {"centipawns": -50, "mate": None},
}


class FakeDeepSeek:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0)


class CoachingFlowTests(unittest.TestCase):
    def setUp(self):
        self.position = coaching_input_from_analysis(ANALYSIS)

    def test_maps_move_analysis_to_input(self):
        self.assertEqual(self.position.move_played, "b8c6")
        self.assertEqual(self.position.best_move, "d8h4")
        self.assertEqual(self.position.refutation_line, ["f1g2", "g8f6"])
        self.assertEqual(self.position.passages, [])

    def test_good_reply_is_accepted_first_try(self):
        fake = FakeDeepSeek(GOOD)
        result = coach_position(self.position, fake)
        self.assertEqual(result.note.better_move, "d8h4")
        self.assertEqual((result.attempts, result.issues), (1, []))

    def test_bad_reply_is_retried_with_the_problems(self):
        bad = {**GOOD, "better_idea": "Bb4 was also strong."}
        fake = FakeDeepSeek(bad, GOOD)
        result = coach_position(self.position, fake)
        self.assertIsNotNone(result.note)
        self.assertEqual(result.attempts, 2)
        retry = fake.calls[1]
        self.assertEqual(retry[-2]["role"], "assistant")
        self.assertIn("unverified_move_in_text", retry[-1]["content"])

    def test_schema_errors_are_retried(self):
        fake = FakeDeepSeek({"headline": "only this"}, GOOD)
        result = coach_position(self.position, fake)
        self.assertIsNotNone(result.note)
        self.assertIn("schema_invalid", fake.calls[1][-1]["content"])

    def test_note_still_failing_after_retry_is_withheld(self):
        bad = {**GOOD, "better_move": "g8f6"}
        result = coach_position(self.position, FakeDeepSeek(bad, bad))
        self.assertIsNone(result.note)
        self.assertEqual(result.attempts, 2)
        self.assertEqual(result.issues[0].code, "better_move_not_engine_best")


if __name__ == "__main__":
    unittest.main()
