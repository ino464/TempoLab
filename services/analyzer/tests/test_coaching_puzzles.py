import csv
import random
import tempfile
import unittest
from pathlib import Path

import chess

from app.coaching.puzzles import build_index, pick, read_rows

START = chess.STARTING_FEN
FIELDS = [
    "PuzzleId",
    "FEN",
    "Moves",
    "Rating",
    "RatingDeviation",
    "Popularity",
    "NbPlays",
    "Themes",
    "GameUrl",
    "OpeningTags",
]


def row(puzzle_id, themes, rating=1500, popularity=95, plays=5000):
    return {
        "PuzzleId": puzzle_id,
        "FEN": START,
        "Moves": "e2e4 e7e5 g1f3",
        "Rating": rating,
        "RatingDeviation": 75,
        "Popularity": popularity,
        "NbPlays": plays,
        "Themes": themes,
        "GameUrl": f"https://lichess.org/{puzzle_id}",
        "OpeningTags": "",
    }


class PuzzleTests(unittest.TestCase):
    def build(self, *rows, **kwargs):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "puzzles.csv"
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, FIELDS)
            writer.writeheader()
            writer.writerows(rows)
        db = folder / "puzzles.sqlite"
        return db, build_index(path, db, **kwargs)

    def test_read_rows(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = folder / "p.csv"
        path.write_text(",".join(FIELDS) + "\n00abc,fen,e2e4,1500,75,90,10,fork,u,\n")
        self.assertEqual(next(read_rows(path))["Themes"], "fork")

    def test_keeps_popular_puzzles_with_a_matching_theme(self):
        db, kept = self.build(
            row("good1", "fork middlegame"),
            row("disliked", "fork", popularity=40),
            row("rare", "fork", plays=20),
            row("unmatched", "quietMove crushing"),
        )
        self.assertEqual(kept, 1)
        [puzzle] = pick({"tactics"}, db_path=db)
        self.assertEqual(puzzle.id, "good1")
        self.assertEqual(puzzle.url, "https://lichess.org/training/good1")
        self.assertEqual(puzzle.themes, ["fork", "middlegame"])

    def test_solver_starts_after_the_opponents_first_move(self):
        db, _ = self.build(row("p1", "hangingPiece"))
        [puzzle] = pick({"hanging_piece"}, db_path=db)
        self.assertEqual(puzzle.solver, "black")
        self.assertEqual(puzzle.solution, ["e7e5", "g1f3"])
        self.assertEqual(
            chess.Board(puzzle.fen).piece_at(chess.E4), chess.Piece.from_symbol("P")
        )

    def test_picks_near_the_players_rating(self):
        db, _ = self.build(
            row("easy", "fork", rating=900),
            row("right", "fork", rating=1550),
            row("hard", "fork", rating=2300),
        )
        self.assertEqual(
            [p.id for p in pick({"tactics"}, rating=1500, db_path=db)], ["right"]
        )

    def test_one_puzzle_per_theme_and_skips_recent(self):
        db, _ = self.build(
            row("fork1", "fork"),
            row("fork2", "fork"),
            row("mate1", "mateIn2"),
        )
        picked = pick({"tactics", "missed_mate"}, db_path=db, rng=random.Random(1))
        self.assertEqual(len(picked), 2)
        self.assertIn("mate1", [p.id for p in picked])

        self.assertEqual([p.id for p in pick({"allowed_mate"}, db_path=db)], ["mate1"])
        picked = pick({"tactics"}, recent_ids=["fork1"], db_path=db)
        self.assertEqual([p.id for p in picked], ["fork2"])

    def test_a_puzzle_with_two_themes_is_not_picked_twice(self):
        db, _ = self.build(row("both", "fork mateIn1"))
        picked = pick({"tactics", "missed_mate"}, db_path=db)
        self.assertEqual([p.id for p in picked], ["both"])

    def test_keeps_at_most_per_band_puzzles_per_theme_and_level(self):
        rows = [row(f"f{i}", "fork", rating=1510, plays=1000 + i) for i in range(5)]
        db, kept = self.build(*rows, per_band=2)
        self.assertEqual(kept, 2)
        self.assertEqual(
            {p.id for p in pick({"tactics"}, limit=5, db_path=db)}, {"f3", "f4"}
        )

    def test_themes_without_puzzles_and_missing_index(self):
        db, _ = self.build(row("p1", "fork"))
        self.assertEqual(pick({"pawn_structure", "other"}, db_path=db), [])
        missing = Path(tempfile.gettempdir()) / "no-such-puzzles.sqlite"
        self.assertEqual(pick({"tactics"}, db_path=missing), [])


if __name__ == "__main__":
    unittest.main()
