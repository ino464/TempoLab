import contextlib
import io
import json
import tempfile
import unittest
import urllib.error
import zipfile
from pathlib import Path
from unittest import mock

from app.coaching import fetch_wikibooks
from app.coaching.ingest import ingest_source, keep, passage_id

PRINCIPLE = (
    "In the opening, develop your Knights before your Bishops, since it is "
    "easier to see where a Knight belongs. Bring every piece into play before "
    "starting an attack, or the attack will run out of steam."
)


def make_epub(path, paragraphs):
    chapter = "<html><body>" + "".join(f"<p>{p}</p>" for p in paragraphs)
    with zipfile.ZipFile(path, "w") as epub:
        epub.writestr(
            "META-INF/container.xml",
            '<container><rootfiles><rootfile full-path="OEBPS/content.opf"/>'
            "</rootfiles></container>",
        )
        epub.writestr(
            "OEBPS/content.opf",
            '<package><manifest><item id="c1" href="c1.xhtml"/></manifest>'
            '<spine><itemref idref="c1"/></spine></package>',
        )
        epub.writestr("OEBPS/c1.xhtml", chapter + "</body></html>")


class KeepTests(unittest.TestCase):
    def test_general_principle_is_kept(self):
        self.assertTrue(keep(PRINCIPLE))

    def test_paragraphs_with_moves_are_dropped(self):
        for moves in ("P - K 4", "Kt x B", "QKt3", "Nf3", "exd5", "12. e4", "O—O"):
            with self.subTest(moves):
                self.assertFalse(keep(f"{PRINCIPLE} For instance {moves} is good."))

    def test_game_notes_and_diagrams_are_dropped(self):
        self.assertFalse(keep("Practically forced. " + PRINCIPLE))
        self.assertFalse(keep(PRINCIPLE + " See the diagram above."))
        self.assertFalse(keep(PRINCIPLE + " This move loses a tempo."))

    def test_too_short_or_unfinished_is_dropped(self):
        self.assertFalse(keep("Develop your pieces."))
        self.assertFalse(keep(PRINCIPLE[:-1] + " and then"))

    def test_ids_are_stable_and_ignore_spacing(self):
        self.assertEqual(passage_id("s", "A  b."), passage_id("s", "a b."))
        self.assertNotEqual(passage_id("s", "a"), passage_id("t", "a"))


class IngestTests(unittest.TestCase):
    def test_epub_becomes_credited_passages(self):
        with tempfile.TemporaryDirectory() as tmp:
            make_epub(Path(tmp, "book.epub"), [PRINCIPLE, "P - K 4", PRINCIPLE])
            source = {
                "id": "test-1900",
                "title": "Test Book",
                "author": "A. Author",
                "year": 1900,
                "license": "Public domain in the USA",
                "format": "epub",
                "file": "book.epub",
            }
            passages = ingest_source(source, Path(tmp))
        self.assertEqual(len(passages), 1)  # move list dropped, duplicate merged
        self.assertEqual(passages[0]["source"], "A. Author, Test Book (1900)")
        self.assertTrue(passages[0]["id"].startswith("test-1900-"))

    def test_excluded_pages_are_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            pages = Path(tmp, "pages")
            pages.mkdir()
            Path(pages, "Chess_Strategy.html").write_text(f"<p>{PRINCIPLE}</p>")
            Path(pages, "Chess_Computer_Chess_Star_Wars_Chess.html").write_text(
                "<p>Star Wars Chess is a video game with animated battles between "
                "the pieces, released for several home computers in the early "
                "nineties, and it was quite popular with fans of the films.</p>"
            )
            source = {
                "id": "wiki",
                "title": "Chess",
                "author": "Wikibooks contributors",
                "year": 2026,
                "license": "CC BY-SA 4.0",
                "format": "html_dir",
                "file": "pages",
                "exclude": "(?i)computer_chess",
            }
            passages = ingest_source(source, Path(tmp))
        self.assertEqual([p["text"] for p in passages], [PRINCIPLE])

    def test_source_without_license_is_refused(self):
        with self.assertRaises(ValueError):
            ingest_source({"id": "x", "license": "", "format": "epub", "file": "x"})

    def test_sources_file_lists_licenses(self):
        path = Path(__file__).resolve().parents[1] / "data" / "sources.json"
        for source in json.loads(path.read_text(encoding="utf-8")):
            self.assertTrue(source["license"], source["id"])


class FetchWikibooksTests(unittest.TestCase):
    def test_lists_pages_across_continuations(self):
        replies = [
            {
                "query": {"allpages": [{"title": "Chess/Rules"}]},
                "continue": {"apcontinue": "S"},
            },
            {"query": {"allpages": [{"title": "Chess/Strategy"}]}},
        ]
        titles = fetch_wikibooks.list_pages(lambda params: replies.pop(0))
        self.assertEqual(titles, ["Chess", "Chess/Rules", "Chess/Strategy"])

    def test_backs_off_when_rate_limited(self):
        limited = urllib.error.HTTPError(
            "url", 429, "Too Many Requests", {"Retry-After": "3"}, None
        )
        ok = io.BytesIO(b'{"ok": true}')
        with (
            mock.patch("urllib.request.urlopen", side_effect=[limited, ok]),
            mock.patch("time.sleep") as sleep,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(fetch_wikibooks.api_get({}), {"ok": True})
        sleep.assert_called_once_with(3)

    def test_rerun_skips_saved_pages(self):
        calls = []

        def fake(params):
            calls.append(params["action"])
            if params["action"] == "query":
                return {"query": {"allpages": [{"title": "Chess/Rules"}]}}
            return {"parse": {"text": "<p>x</p>"}}

        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "Chess.html").write_text("saved", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                fetch_wikibooks.main(fake, Path(tmp), delay_s=0)
            self.assertEqual(calls, ["query", "parse"])  # only Chess/Rules fetched

    def test_slug(self):
        self.assertEqual(fetch_wikibooks.slug("Chess/The Opening"), "Chess_The_Opening")


if __name__ == "__main__":
    unittest.main()
