import contextlib
import io
import sqlite3
import tempfile
import unittest
from pathlib import Path

import chess

from app.coaching.master_games import (
    _is_classical,
    build_index,
    display_name,
    examples_for,
    lookup,
    read_games,
    san_moves,
)
from app.coaching.schemas import CoachingInput

RUY_LOPEZ = "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6"


def game(white, black, moves, elo=2700, event="Classic", date="2019.05.01", **extra):
    headers = {
        "Event": event,
        "Date": date,
        "White": white,
        "Black": black,
        "Result": "1/2-1/2",
        "WhiteElo": str(elo),
        "BlackElo": str(elo),
        "WhiteFideId": str(abs(hash(white)) % 10**7),
        "BlackFideId": str(abs(hash(black)) % 10**7),
        **extra,
    }
    tags = "\n".join(f'[{k} "{v}"]' for k, v in headers.items() if v is not None)
    return f"{tags}\n\n{moves} 1/2-1/2\n\n"


class MasterGamesTest(unittest.TestCase):
    def build(self, *games, **kwargs):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        pgn = folder / "games.pgn"
        pgn.write_text("".join(games), encoding="utf-8")
        db = folder / "games.sqlite"
        with contextlib.redirect_stdout(io.StringIO()):
            count = build_index(pgn, db, **kwargs)
        return db, count

    def after(self, moves):
        board = chess.Board()
        for san in moves.split():
            if not san[0].isdigit():
                board.push_san(san)
        return board.fen()

    def test_san_moves_drops_comments_variations_and_marks(self):
        text = "1. e4 {best by test} e5 (1... c5 2. Nf3 (2. c3)) 2. Nf3 $1 Nc6 1-0"
        self.assertEqual(san_moves(text), ["e4", "e5", "Nf3", "Nc6"])

    def test_read_games_splits_headers_and_moves(self):
        pgn = game("A", "B", "1. e4 e5") + game("C", "D", "1. d4 d5")
        games = list(read_games(iter(pgn.splitlines())))
        self.assertEqual([h["White"] for h, _ in games], ["A", "C"])
        self.assertEqual(san_moves(games[1][1]), ["d4", "d5"])

    def test_lookup_finds_games_and_next_move(self):
        db, count = self.build(
            game("Carlsen", "Caruana", RUY_LOPEZ + " 5. O-O Be7", elo=2820),
            game("Ding", "Nepomniachtchi", RUY_LOPEZ + " 5. d3 b5", elo=2790),
        )
        self.assertEqual(count, 2)
        games = lookup(self.after("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6"), db_path=db)
        self.assertEqual([g.white for g in games], ["Carlsen", "Ding"])
        self.assertEqual([g.next_move for g in games], ["e1g1", "d2d3"])
        self.assertEqual(games[0].year, "2019")
        self.assertEqual(games[0].moves[:2], ["e4", "e5"])
        self.assertTrue(games[0].id.startswith("G"))

    def test_positions_reached_by_one_game_are_dropped(self):
        db, _ = self.build(
            game("A", "B", RUY_LOPEZ + " 5. O-O"),
            game("C", "D", RUY_LOPEZ + " 5. d3"),
        )
        self.assertEqual(
            lookup(self.after("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O"), db_path=db), []
        )
        self.assertEqual(lookup(chess.Board().fen(), db_path=db)[0].next_move, "e2e4")

    def test_filters_skip_games_that_would_make_bad_citations(self):
        skipped = [
            game("Low", "Rated", RUY_LOPEZ, elo=2400),
            game("Fast", "Game", RUY_LOPEZ, event="World Blitz"),
            game("Engine", "NN", RUY_LOPEZ, WhiteFideId=None),
            game("No", "Year", RUY_LOPEZ, date="????.??.??"),
            game("Other", "License", RUY_LOPEZ, Source="Lichess Broadcast"),
            game("Online", "Game", RUY_LOPEZ, Site="chess.com INT"),
            game("Short", "Clock", RUY_LOPEZ, TimeControl="900+10"),
            game("Speed", "Series", RUY_LOPEZ, event="Speed Chess Super Swiss"),
            game("Custom", "Start", RUY_LOPEZ, SetUp="1"),
            game("Broken", "Moves", "1. e4 e5 2. Ke3"),
        ]
        _, count = self.build(*skipped, game("Kept", "Game", RUY_LOPEZ))
        self.assertEqual(count, 1)

    def test_the_same_game_from_two_sources_counts_once(self):
        same = game("Anand", "Carlsen", RUY_LOPEZ)
        _, count = self.build(same, same, game("Anand", "Carlsen", "1. d4 d5"))
        self.assertEqual(count, 2)

    def test_lookup_keeps_one_game_per_pair_of_players(self):
        db, _ = self.build(
            game("Anand", "Carlsen", RUY_LOPEZ + " 5. O-O", date="2010.01.01"),
            game("Carlsen", "Anand", RUY_LOPEZ + " 5. d3", date="2014.01.01"),
            game("So", "Giri", RUY_LOPEZ + " 5. Qe2"),
        )
        games = lookup(self.after("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6"), db_path=db)
        self.assertEqual(len(games), 2)
        self.assertEqual({g.white for g in games} & {"So"}, {"So"})

    def test_examples_back_up_the_engine_move_with_different_players(self):
        db, _ = self.build(
            game(
                "Carlsen, Magnus", "Caruana, Fabiano", RUY_LOPEZ + " 5. O-O", elo=2830
            ),
            game("Carlsen, Magnus", "Ding, Liren", RUY_LOPEZ + " 5. O-O", elo=2820),
            game("So, Wesley", "Giri, Anish", RUY_LOPEZ + " 5. O-O", elo=2760),
            game("Nakamura, Hikaru", "Aronian, Levon", RUY_LOPEZ + " 5. d3", elo=2800),
        )
        fen = self.after("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6")
        position = CoachingInput(
            fen_before=fen,
            move_played="a2a3",
            evaluation_before={"centipawns": 30, "mate": None},
            evaluation_after={"centipawns": -40, "mate": None},
            centipawn_change=-70,
            best_move="e1g1",
            principal_variation=["e1g1"],
        )
        examples = examples_for(position, db_path=db)
        self.assertEqual(
            [(e.white, e.black) for e in examples],
            [("Magnus Carlsen", "Fabiano Caruana"), ("Wesley So", "Anish Giri")],
        )
        self.assertEqual({e.next_move for e in examples}, {"e1g1"})
        self.assertEqual(examples[0].ply, 8)
        self.assertEqual(examples[0].moves[8], "O-O")

        mine = examples_for(position, move="d2d3", db_path=db)
        self.assertEqual([e.white for e in mine], ["Hikaru Nakamura"])

        recent = examples_for(position, recent_ids=[examples[0].id], db_path=db)
        self.assertEqual(recent[0].black, "Liren Ding")

    def test_later_positions_are_stored_every_second_move_on_average(self):
        db, _ = self.build(
            game("A", "B", RUY_LOPEZ + " 5. O-O Be7 6. Re1 b5 7. Bb3 d6", ECO="C88"),
            max_ply=8,
        )
        with sqlite3.connect(db) as connection:
            rows = connection.execute(
                "SELECT ply, phase, situations FROM later_positions ORDER BY ply"
            ).fetchall()
            eco = connection.execute("SELECT eco FROM games").fetchone()[0]
        # Both sides to move, and every position next to a stored one.
        self.assertEqual([row[0] for row in rows], [8, 11, 12])
        self.assertTrue(all(row[1] == 1 for row in rows))  # early middlegame
        self.assertEqual(eco, "C88")

    def coached(self, fen, best_move):
        return CoachingInput(
            fen_before=fen,
            move_played=best_move,
            evaluation_before={"centipawns": 0, "mate": None},
            evaluation_after={"centipawns": 0, "mate": None},
            centipawn_change=0,
            best_move=best_move,
            principal_variation=[best_move],
        )

    def test_after_the_opening_similar_positions_are_found(self):
        moves = RUY_LOPEZ + " 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O"
        db, _ = self.build(
            game("Carlsen, Magnus", "Caruana, Fabiano", moves, ECO="C88"),
            game("So, Wesley", "Giri, Anish", "1. d4 d5 2. c4 e6 3. Nc3 Nf6"),
            max_ply=4,
        )
        # Ply 12 of the Carlsen game, past the indexed opening.
        fen = self.after("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5")
        examples = examples_for(self.coached(fen, "a4b3"), db_path=db, eco="C88")
        self.assertEqual(len(examples), 1)
        found = examples[0]
        self.assertEqual(found.match, "similar")
        self.assertEqual(found.white, "Magnus Carlsen")
        self.assertEqual(found.ply, 12)
        self.assertEqual(found.next_move, "a4b3")
        self.assertGreater(found.similarity, 0.9)
        self.assertIn("Same opening (C88)", found.reasons)

    def test_the_second_pass_finds_the_move_between_stored_ones(self):
        moves = RUY_LOPEZ + " 5. O-O Be7 6. Re1 b5 7. Bb3 d6 8. c3 O-O"
        db, _ = self.build(game("A", "B", moves), max_ply=4)
        # Ply 10 is not stored (only 4, 7, 8, 11, 12...).
        fen = self.after("e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7")
        examples = examples_for(self.coached(fen, "f1e1"), db_path=db)
        self.assertEqual(examples[0].ply, 10)
        self.assertEqual(examples[0].similarity, 1.0)

    def test_too_different_positions_are_not_shown(self):
        db, _ = self.build(
            game("A", "B", RUY_LOPEZ + " 5. O-O Be7 6. Re1 b5 7. Bb3 d6"),
            max_ply=4,
        )
        endgame = "8/5k2/8/8/8/8/2K5/8 w - - 0 60"
        self.assertEqual(examples_for(self.coached(endgame, "c2d3"), db_path=db), [])

    def test_display_name(self):
        self.assertEqual(display_name("Carlsen, Magnus"), "Magnus Carlsen")
        self.assertEqual(display_name("Hou Yifan"), "Hou Yifan")

    def test_is_classical(self):
        for time_control in ("Classical", "40/5400+30:1800+30", "5400+30", "90+30", ""):
            self.assertTrue(_is_classical(time_control), time_control)
        for time_control in ("Blitz", "Rapid", "180+2", "1500+10", "15+0"):
            self.assertFalse(_is_classical(time_control), time_control)

    def test_lookup_without_an_index_returns_nothing(self):
        missing = Path(tempfile.gettempdir()) / "no-such-index.sqlite"
        self.assertEqual(lookup(chess.Board().fen(), db_path=missing), [])


if __name__ == "__main__":
    unittest.main()
