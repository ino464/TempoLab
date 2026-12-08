import json
import unittest
import unittest.mock

import httpx
from pydantic import ValidationError

from app.coaching.deepseek import DeepSeekClient, DeepSeekError
from app.coaching.schemas import CoachingNote

NOTE = {
    "headline": "Castle before grabbing pawns.",
    "what_went_wrong": "The queen left the king exposed.",
    "better_idea": "Finish development first.",
    "better_move": "e1g1",
    "key_line": ["e1g1", "e8g8"],
    "themes": ["king_safety"],
    "citations": [],
}


def fake_http(handler):
    return httpx.Client(
        base_url="https://api.deepseek.com", transport=httpx.MockTransport(handler)
    )


def reply_with(content, status=200):
    body = {"choices": [{"message": {"content": content}}]}
    return lambda request: httpx.Response(status, json=body)


class CoachingSchemaTests(unittest.TestCase):
    def test_unknown_theme_is_rejected(self):
        with self.assertRaises(ValidationError):
            CoachingNote.model_validate({**NOTE, "themes": ["vibes"]})


class DeepSeekClientTests(unittest.TestCase):
    def test_sends_json_mode_request_and_parses_note(self):
        seen = {}

        def handler(request):
            seen["body"] = json.loads(request.content)
            seen["auth"] = request.headers["Authorization"]
            return reply_with(json.dumps(NOTE))(request)

        client = DeepSeekClient(api_key="test-key", http=fake_http(handler))
        note = CoachingNote.model_validate(
            client.complete_json([{"role": "user", "content": "hi"}])
        )

        self.assertEqual(note.better_move, "e1g1")
        self.assertEqual(seen["body"]["model"], "deepseek-flash")
        self.assertEqual(seen["body"]["response_format"], {"type": "json_object"})
        self.assertEqual(seen["body"]["thinking"], {"type": "disabled"})
        self.assertEqual(seen["auth"], "Bearer test-key")

    def test_non_json_reply_raises(self):
        client = DeepSeekClient(api_key="k", http=fake_http(reply_with("not json")))
        with self.assertRaises(DeepSeekError):
            client.complete_json([])

    def test_http_error_raises(self):
        client = DeepSeekClient(
            api_key="k", http=fake_http(reply_with("{}", status=500))
        )
        with self.assertRaises(DeepSeekError):
            client.complete_json([])

    def test_missing_api_key_raises(self):
        with (
            unittest.mock.patch.dict("os.environ", {}, clear=True),
            self.assertRaises(DeepSeekError),
        ):
            DeepSeekClient()


if __name__ == "__main__":
    unittest.main()
