import re
import unittest
import unittest.mock

from fastapi.testclient import TestClient

from app.coaching.deepseek import DeepSeekError
from app.coaching.puzzles import Puzzle
from app.coaching.schemas import GameExample
from app.main import app, get_coach_limiter, get_complete_json
from app.rate_limit import HOUR, RateLimiter

FEN = "rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq - 0 2"
PROVENANCE = {
    "engine_name": "Stockfish 19",
    "requested_depth": 14,
    "reported_depth": 14,
    "search_duration_ms": 5.0,
    "search_started_at": "2026-12-07T00:00:00+00:00",
}
MOVE = {
    "centipawn": None,
    "ply": 4,
    "move": "b8c6",
    "fen_before": FEN,
    "fen_after": "r1bqkbnr/pppp1ppp/2n5/4p3/6P1/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
    "best_move_before": "d8h4",
    "principal_variation_before": ["d8h4"],
    "evaluation_before": {"centipawns": None, "mate": -1},
    "provenance_before": PROVENANCE,
    "best_move_after": "f1g2",
    "principal_variation_after": ["f1g2", "g8f6"],
    "evaluation_after": {"centipawns": -50, "mate": None},
    "provenance_after": PROVENANCE,
}
NOTE = {
    "headline": "Look for checks first: 2... Qh4# was mate in one.",
    "what_went_wrong": "2... Nc6 develops, but after 3. Bg2 the chance is gone.",
    "better_idea": "White's pawn moves opened the h4-e1 diagonal to the king.",
    "better_move": "d8h4",
    "key_line": ["d8h4"],
    "themes": ["missed_mate"],
    "citations": [],
}

GAME = {
    "id": "G7",
    "white": "Magnus Carlsen",
    "black": "Fabiano Caruana",
    "white_elo": 2830,
    "black_elo": 2800,
    "event": "Norway Chess",
    "year": "2019",
    "result": "1-0",
    "next_move": "d8h4",
    "ply": 3,
    "moves": ["f3", "e5", "g4", "Qh4#"],
}


class CoachingAPITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(app.dependency_overrides.clear)
        self.limit(per_client=100)
        # Tests must not depend on whether the local games index is built.
        patcher = unittest.mock.patch(
            "app.coaching.pipeline.examples_for", return_value=[]
        )
        self.examples_for = patcher.start()
        self.addCleanup(patcher.stop)
        patcher = unittest.mock.patch("app.coaching.pipeline.pick", return_value=[])
        self.pick = patcher.start()
        self.addCleanup(patcher.stop)

    def use(self, complete_json):
        app.dependency_overrides[get_complete_json] = lambda: complete_json

    def limit(self, per_client, total=1000):
        limiter = RateLimiter(per_client, HOUR, total, HOUR)
        app.dependency_overrides[get_coach_limiter] = lambda: limiter

    def test_too_many_requests_get_429_without_calling_deepseek(self):
        calls = []
        self.use(lambda messages: calls.append(1) or NOTE)
        self.limit(per_client=2)
        codes = [
            self.client.post("/api/v1/coach", json=MOVE).status_code for _ in range(3)
        ]
        self.assertEqual(codes, [200, 200, 429])
        self.assertEqual(len(calls), 2)
        response = self.client.post("/api/v1/coach", json=MOVE)
        self.assertIn("Try again later", response.json()["detail"])

    def test_limits_each_visitor_by_fly_client_ip(self):
        self.use(lambda messages: NOTE)
        self.limit(per_client=1)

        def post(ip):
            return self.client.post(
                "/api/v1/coach", json=MOVE, headers={"Fly-Client-IP": ip}
            ).status_code

        self.assertEqual(
            [post("1.1.1.1"), post("2.2.2.2"), post("1.1.1.1")], [200, 200, 429]
        )

    def test_returns_verified_note(self):
        self.use(lambda messages: NOTE)
        response = self.client.post("/api/v1/coach", json=MOVE)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["note"]["better_move"], "d8h4")
        self.assertEqual((body["issues"], body["attempts"]), ([], 1))

    def test_cites_a_retrieved_passage(self):
        seen = {}

        def cite_first_passage(messages):
            prompt = messages[-1]["content"]
            seen["prompt"] = prompt
            first_id = re.search(r"^\[([\w-]+)\]", prompt, re.MULTILINE).group(1)
            return {**NOTE, "citations": [first_id]}

        self.use(cite_first_passage)
        body = self.client.post("/api/v1/coach", json=MOVE).json()
        self.assertIsNotNone(body["note"])
        cited = body["note"]["citations"][0]
        self.assertEqual([p["id"] for p in body["passages"]], [cited])
        self.assertTrue(body["passages"][0]["text"])
        self.assertNotIn("## Reference passages\n(none)", seen["prompt"])

    def test_recently_seen_ids_reach_the_retriever(self):
        self.use(lambda messages: NOTE)
        with unittest.mock.patch(
            "app.coaching.pipeline.retrieve", return_value=[]
        ) as retrieve:
            self.client.post(
                "/api/v1/coach", json={**MOVE, "recent_passage_ids": ["P1", "P2"]}
            )
        self.assertEqual(retrieve.call_args.kwargs["recent_ids"], ["P1", "P2"])
        self.assertEqual(retrieve.call_args.kwargs["label"], "blunder")

    def test_retrieval_failure_still_coaches(self):
        self.use(lambda messages: NOTE)
        with (
            unittest.mock.patch(
                "app.coaching.pipeline.retrieve", side_effect=OSError("disk")
            ),
            self.assertLogs("app.coaching.pipeline", level="ERROR"),
        ):
            response = self.client.post("/api/v1/coach", json=MOVE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["passages"], [])

    def test_cites_a_master_game(self):
        self.examples_for.return_value = [GameExample(**GAME)]
        seen = {}

        def cite_game(messages):
            seen["prompt"] = messages[-1]["content"]
            return {**NOTE, "citations": ["G7"]}

        self.use(cite_game)
        body = self.client.post(
            "/api/v1/coach", json={**MOVE, "recent_passage_ids": ["G3"]}
        ).json()
        self.assertEqual([g["id"] for g in body["games"]], ["G7"])
        self.assertEqual(body["games"][0]["moves"][3], "Qh4#")
        self.assertIn("[G7] Magnus Carlsen (2830) vs Fabiano Caruana", seen["prompt"])
        self.assertEqual(self.examples_for.call_args.kwargs["recent_ids"], ["G3"])

    def test_uncited_games_are_still_returned(self):
        self.examples_for.return_value = [GameExample(**GAME)]
        self.use(lambda messages: NOTE)
        games = self.client.post("/api/v1/coach", json=MOVE).json()["games"]
        self.assertEqual([g["id"] for g in games], ["G7"])

    def test_game_lookup_failure_still_coaches(self):
        self.examples_for.side_effect = OSError("locked")
        self.use(lambda messages: NOTE)
        with self.assertLogs("app.coaching.pipeline", level="ERROR"):
            response = self.client.post("/api/v1/coach", json=MOVE)
        self.assertIsNotNone(response.json()["note"])

    def test_returns_practice_puzzles_for_the_positions_themes(self):
        puzzle = Puzzle(
            id="00abc",
            fen=FEN,
            solution=["d8h4"],
            rating=1450,
            themes=["mateIn1"],
            url="https://lichess.org/training/00abc",
            solver="black",
        )
        self.pick.return_value = [puzzle]
        self.use(lambda messages: NOTE)
        body = self.client.post(
            "/api/v1/coach", json={**MOVE, "player_rating": 1400}
        ).json()
        self.assertEqual([p["id"] for p in body["puzzles"]], ["00abc"])
        themes, kwargs = self.pick.call_args.args[0], self.pick.call_args.kwargs
        self.assertIn("missed_mate", themes)
        self.assertEqual(kwargs["rating"], 1400)

    def test_puzzle_failure_still_coaches(self):
        self.pick.side_effect = OSError("locked")
        self.use(lambda messages: NOTE)
        with self.assertLogs("app.coaching.pipeline", level="ERROR"):
            body = self.client.post("/api/v1/coach", json=MOVE).json()
        self.assertEqual((body["puzzles"], body["note"]["better_move"]), ([], "d8h4"))

    def test_a_good_move_gets_an_explanation(self):
        good = {  # the engine's move: mate in one
            **MOVE,
            "move": "d8h4",
            "fen_after": "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3",
            "evaluation_after": {"centipawns": None, "mate": 0},
            "principal_variation_after": [],
        }
        explanation = {
            "headline": "2... Qh4# ends the game at once.",
            "idea": "White's pawn moves left the king open on the diagonal.",
            "what_next": "Nothing: it's checkmate.",
            "key_line": [],
            "themes": ["missed_mate"],
            "citations": [],
        }
        seen = {}

        def explain(messages):
            seen["system"] = messages[0]["content"]
            return explanation

        self.use(explain)
        body = self.client.post("/api/v1/coach", json=good).json()
        self.assertEqual((body["label"], body["kind"]), ("good", "explanation"))
        self.assertIsNone(body["note"])
        self.assertEqual(body["explanation"]["headline"], explanation["headline"])
        self.assertIn("This move was fine", seen["system"])
        self.assertEqual(self.examples_for.call_args.kwargs["move"], "d8h4")
        self.pick.assert_not_called()

    def test_a_mistake_is_marked_as_one(self):
        self.use(lambda messages: NOTE)
        body = self.client.post("/api/v1/coach", json=MOVE).json()
        self.assertEqual(body["label"], "blunder")  # missed mate in one
        self.assertEqual((body["kind"], body["explanation"]), ("mistake", None))
        self.assertIsNone(self.examples_for.call_args.kwargs["move"])

    def test_withheld_note_reports_issues(self):
        self.use(lambda messages: {**NOTE, "better_move": "g8f6"})
        body = self.client.post("/api/v1/coach", json=MOVE).json()
        self.assertIsNone(body["note"])
        self.assertEqual(body["issues"][0]["code"], "better_move_not_engine_best")

    def test_illegal_move_is_rejected_before_calling_deepseek(self):
        calls = []
        self.use(lambda messages: calls.append(messages) or NOTE)
        response = self.client.post("/api/v1/coach", json={**MOVE, "move": "e1e8"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(calls, [])

    def test_provider_failure_returns_502(self):
        def broken(messages):
            raise DeepSeekError("down")

        self.use(broken)
        response = self.client.post("/api/v1/coach", json=MOVE)
        self.assertEqual(response.status_code, 502)

    def test_missing_api_key_returns_503(self):
        def not_configured():
            raise DeepSeekError("DEEPSEEK_API_KEY is not set")

        with unittest.mock.patch("app.main._deepseek_client", not_configured):
            response = self.client.post("/api/v1/coach", json=MOVE)
        self.assertEqual(response.status_code, 503)


if __name__ == "__main__":
    unittest.main()
