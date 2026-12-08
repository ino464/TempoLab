import re
import unittest
import unittest.mock

from fastapi.testclient import TestClient

from app.coaching.deepseek import DeepSeekError
from app.main import app, get_complete_json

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


class CoachingAPITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(app.dependency_overrides.clear)

    def use(self, complete_json):
        app.dependency_overrides[get_complete_json] = lambda: complete_json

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
        with unittest.mock.patch("app.main.retrieve", return_value=[]) as retrieve:
            self.client.post(
                "/api/v1/coach", json={**MOVE, "recent_passage_ids": ["P1", "P2"]}
            )
        self.assertEqual(retrieve.call_args.kwargs["recent_ids"], ["P1", "P2"])

    def test_retrieval_failure_still_coaches(self):
        self.use(lambda messages: NOTE)
        with (
            unittest.mock.patch("app.main.retrieve", side_effect=OSError("disk")),
            self.assertLogs("app.main", level="ERROR"),
        ):
            response = self.client.post("/api/v1/coach", json=MOVE)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["passages"], [])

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
