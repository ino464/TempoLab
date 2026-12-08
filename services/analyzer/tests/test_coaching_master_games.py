import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import chess

from app.coaching.master_games import build_index, lookup, read_games, san_moves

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

    def test_lookup_without_an_index_returns_nothing(self):
        missing = Path(tempfile.gettempdir()) / "no-such-index.sqlite"
        self.assertEqual(lookup(chess.Board().fen(), db_path=missing), [])


if __name__ == "__main__":
    unittest.main()
