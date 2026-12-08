"""Explaining moves that weren't mistakes: classification, verifier, flow."""

import unittest

import chess

from app.coaching.coach import (
    coaching_input_from_analysis,
    explain_position,
    note_kind,
)
from app.coaching.prompt import build_explanation_messages
from app.coaching.schemas import MoveExplanation
from app.coaching.verifier import verify_explanation

# 1. e4 from the starting position: the engine's own choice.
E4 = {
    "centipawn": 0,
    "ply": 1,
    "move": "e2e4",
    "fen_before": chess.STARTING_FEN,
    "fen_after": "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1",
    "best_move_before": "e2e4",
    "principal_variation_before": ["e2e4", "e7e5", "g1f3"],
    "evaluation_before": {"centipawns": 30, "mate": None},
    "best_move_after": "e7e5",
    "principal_variation_after": ["e7e5", "g1f3", "b8c6"],
    "evaluation_after": {"centipawns": 30, "mate": None},
}

EXPLANATION = {
    "headline": "1. e4 grabs the center and opens lines for your pieces.",
    "idea": "The pawn takes space in the middle and frees your bishop and queen.",
    "what_next": "After 1... e5 2. Nf3 you develop with an attack on that pawn.",
    "key_line": ["e7e5", "g1f3"],
    "themes": ["development"],
    "citations": [],
}


class FakeDeepSeek:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0)


class NoteKindTests(unittest.TestCase):
    def test_engine_move_is_explained(self):
        self.assertEqual(note_kind(E4), "explanation")

    def test_small_loss_is_explained_and_big_loss_is_a_mistake(self):
        other = {**E4, "move": "d2d4"}
        self.assertEqual(note_kind({**other, "centipawn": -20}), "explanation")
        self.assertEqual(note_kind({**other, "centipawn": -50}), "mistake")
        self.assertEqual(note_kind({**other, "centipawn": -300}), "mistake")

    def test_mate_changes_use_the_critical_position_rules(self):
        # After 1. f3 e5 2. g4, Black missed mate in one with 2... Nc6.
        missed_mate = {
            **E4,
            "centipawn": None,
            "move": "b8c6",
            "fen_before": "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2",
            "fen_after": "r1bqkbnr/pppp1ppp/2n5/4p3/6P1/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
            "best_move_before": "d8h4",
            "evaluation_before": {"centipawns": None, "mate": -1},
            "evaluation_after": {"centipawns": -50, "mate": None},
        }
        self.assertEqual(note_kind(missed_mate), "mistake")


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        self.position = coaching_input_from_analysis(E4)

    def test_prompt_asks_for_an_explanation(self):
        system, user = build_explanation_messages(self.position)
        self.assertIn("This move was not a mistake", system["content"])
        self.assertIn('"what_next"', system["content"])
        self.assertNotIn('"better_move"', system["content"])
        self.assertIn(
            "Stockfish's line after the played move: 1... e5 2. Nf3", user["content"]
        )

    def test_consistent_explanation_passes(self):
        note = MoveExplanation.model_validate(EXPLANATION)
        self.assertEqual(verify_explanation(note, self.position), [])

    def test_key_line_must_follow_the_line_after_the_move(self):
        wrong = MoveExplanation.model_validate({**EXPLANATION, "key_line": ["d7d5"]})
        codes = [i.code for i in verify_explanation(wrong, self.position)]
        self.assertEqual(codes, ["key_line_not_engine_line"])
        # A line from before the move doesn't fit after it.
        before = MoveExplanation.model_validate({**EXPLANATION, "key_line": ["e2e4"]})
        codes = [i.code for i in verify_explanation(before, self.position)]
        self.assertEqual(codes, ["illegal_key_line_move"])

    def test_invented_moves_in_text_are_caught(self):
        note = MoveExplanation.model_validate(
            {**EXPLANATION, "what_next": "Then Bc4 hits f7."}
        )
        codes = [i.code for i in verify_explanation(note, self.position)]
        self.assertEqual(codes, ["unverified_move_in_text"])

    def test_flow_retries_then_accepts(self):
        bad = {**EXPLANATION, "what_next": "Then Bc4 hits f7."}
        fake = FakeDeepSeek(bad, EXPLANATION)
        result = explain_position(self.position, fake)
        self.assertEqual(result.note.headline, EXPLANATION["headline"])
        self.assertEqual(result.attempts, 2)
        self.assertIn("unverified_move_in_text", fake.calls[1][-1]["content"])

    def test_mistake_shaped_reply_is_rejected(self):
        mistake_note = {"headline": "x", "what_went_wrong": "y", "better_idea": "z"}
        result = explain_position(
            self.position, FakeDeepSeek(mistake_note, mistake_note)
        )
        self.assertIsNone(result.note)
        self.assertEqual(result.issues[0].code, "schema_invalid")


if __name__ == "__main__":
    unittest.main()
