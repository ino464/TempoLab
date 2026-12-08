import unittest

from app.coaching.library import load_library
from app.coaching.retriever import (
    query_terms,
    query_themes,
    retrieve,
    retrieve_for_themes,
    tokenize,
)
from app.coaching.schemas import CoachingInput, Passage


def passage(pid, text, source, themes=()):
    return Passage(id=pid, text=text, source=source, themes=list(themes))


SMALL = (
    passage("a1", "Castle early to keep your king safe behind its pawns.", "Book A"),
    passage("a2", "Castling early keeps the king safe from attack.", "Book A"),
    passage("b1", "A king left in the centre is exposed to attack.", "Book B"),
    passage(
        "c1", "Knights belong on outposts where pawns cannot attack them.", "Book C"
    ),
    passage("t1", "Watch your king's escape squares.", "Notes", ["king_safety"]),
)


class TokenizeTests(unittest.TestCase):
    def test_stopwords_dropped_and_plurals_merged(self):
        self.assertEqual(tokenize("The pawns and the Pawn"), ["pawn", "pawn"])


class RetrieverTests(unittest.TestCase):
    def test_returns_relevant_passages_one_per_source(self):
        picks = retrieve_for_themes({"king_safety"}, k=3, passages=SMALL)
        sources = [p.source for p in picks]
        self.assertEqual(len(sources), len(set(sources)))
        self.assertNotIn("c1", [p.id for p in picks])  # off-topic
        self.assertIn("t1", [p.id for p in picks])  # theme-tagged note boosted

    def test_recently_seen_passages_rotate_out(self):
        first = retrieve_for_themes({"king_safety"}, k=1, passages=SMALL)
        second = retrieve_for_themes(
            {"king_safety"}, k=1, recent_ids=[first[0].id], passages=SMALL
        )
        self.assertNotEqual(first[0].id, second[0].id)

    def test_nothing_relevant_returns_empty(self):
        unrelated = (passage("x", "Bananas are yellow fruit.", "Fruit"),)
        self.assertEqual(
            retrieve_for_themes({"endgame_technique"}, passages=unrelated), []
        )


class LabelTests(unittest.TestCase):
    SACRIFICE = (
        passage("s1", "A sacrifice gives up material to seize the initiative.", "A"),
        passage("p1", "Protect every piece; an undefended piece is lost.", "B"),
    )

    def test_label_words_join_the_query(self):
        self.assertIn("sacrifice", query_terms({"tactics"}, "brilliant"))
        self.assertNotIn("sacrifice", query_terms({"tactics"}))

    def test_moves_that_were_not_mistakes_drop_mistake_themes(self):
        themes = {"hanging_piece", "tactics"}
        self.assertEqual(query_themes(themes, "brilliant"), {"tactics"})
        self.assertEqual(query_themes(themes, "blunder"), themes)
        self.assertEqual(query_themes({"hanging_piece"}, "good"), {"other"})

    def test_a_brilliant_sacrifice_fetches_sacrifice_passages(self):
        blunder = retrieve_for_themes(
            {"hanging_piece"}, k=1, passages=self.SACRIFICE, label="blunder"
        )
        brilliant = retrieve_for_themes(
            {"hanging_piece"}, k=1, passages=self.SACRIFICE, label="brilliant"
        )
        self.assertEqual([p.id for p in blunder], ["p1"])
        self.assertEqual([p.id for p in brilliant], ["s1"])


class RealLibraryTests(unittest.TestCase):
    """Checks against the real 535-passage library."""

    def test_library_loads_books_and_notes(self):
        library = load_library()
        self.assertGreater(len(library), 500)
        self.assertGreaterEqual(len({p.source for p in library}), 5)

    def test_missed_mate_position_gets_varied_relevant_passages(self):
        position = CoachingInput.model_validate(
            {
                "fen_before": "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2",
                "move_played": "b8c6",
                "evaluation_before": {"centipawns": None, "mate": -1},
                "evaluation_after": {"centipawns": -50, "mate": None},
                "centipawn_change": None,
                "best_move": "d8h4",
                "principal_variation": ["d8h4"],
            }
        )
        picks = retrieve(position)
        self.assertEqual(len(picks), 3)
        self.assertEqual(len({p.source for p in picks}), 3)

    def test_ten_lessons_on_one_theme_rarely_repeat(self):
        seen: list[str] = []
        for _ in range(10):
            seen += [
                p.id for p in retrieve_for_themes({"king_safety"}, recent_ids=seen)
            ]
        self.assertGreaterEqual(len(set(seen)), 25)  # at most 5 repeats in 30 picks


if __name__ == "__main__":
    unittest.main()
