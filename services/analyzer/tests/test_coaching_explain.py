"""Explaining moves that weren't mistakes: classification, verifier, flow."""

import unittest

import chess

from app.coaching.coach import (
    NOTE_KINDS,
    coach_for_label,
    coaching_input_from_analysis,
    explain_position,
)
from app.coaching.prompt import build_explanation_messages, build_messages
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


class PresetTests(unittest.TestCase):
    def test_each_label_gets_the_right_note(self):
        self.assertEqual(
            NOTE_KINDS,
            {
                "blunder": "mistake",
                "mistake": "mistake",
                "good": "explanation",
                "great": "explanation",
                "brilliant": "explanation",
            },
        )

    def test_each_label_has_its_own_instructions(self):
        position = coaching_input_from_analysis(E4)
        prompts = {}
        for label in ("good", "great", "brilliant"):
            fake = FakeDeepSeek(EXPLANATION)
            result = coach_for_label(position, label, fake)
            self.assertEqual(result.note.headline, EXPLANATION["headline"])
            system, user = fake.calls[0]
            self.assertIn(f"Label: {label}", user["content"])
            prompts[label] = system["content"]
        self.assertIn("only good move", prompts["great"])
        self.assertIn("sacrificed material", prompts["brilliant"])
        self.assertEqual(len(set(prompts.values())), 3)

    def test_blunders_and_mistakes_get_different_instructions(self):
        position = coaching_input_from_analysis(E4)
        blunder = build_messages(position, "blunder")
        mistake = build_messages(position, "mistake")
        self.assertIn("was a blunder", blunder[0]["content"])
        self.assertIn("wasn't a disaster", mistake[0]["content"])
        self.assertIn("Label: blunder", blunder[1]["content"])

    def test_great_moves_can_show_the_second_choice(self):
        position = coaching_input_from_analysis(
            {
                **E4,
                "second_best_move_before": "d2d4",
                "second_principal_variation_before": ["d2d4", "d7d5"],
                "second_evaluation_before": {"centipawns": -200, "mate": None},
            }
        )
        fake = FakeDeepSeek(
            {**EXPLANATION, "what_next": "After 1. d4 d5 you'd be worse here."}
        )
        result = coach_for_label(position, "great", fake)
        self.assertIsNotNone(result.note)  # the second choice's moves are allowed
        user = fake.calls[0][1]["content"]
        self.assertIn("Second choice: 1. d4 (-2.00 (Black is better))", user)
        self.assertIn("Second choice's line: 1. d4 d5", user)


class ExplanationTests(unittest.TestCase):
    def setUp(self):
        self.position = coaching_input_from_analysis(E4)

    def test_prompt_asks_for_an_explanation(self):
        system, user = build_explanation_messages(self.position)
        self.assertIn("This move was fine", system["content"])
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
