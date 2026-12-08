import unittest
from typing import get_args

from app.coaching.library import load_passages
from app.coaching.schemas import Theme


class PassageLibraryTests(unittest.TestCase):
    def test_all_passages_load_with_unique_ids(self):
        passages = load_passages()
        self.assertEqual(len(passages), 15)
        ids = [passage.id for passage in passages]
        self.assertEqual(len(ids), len(set(ids)))

    def test_every_theme_is_covered(self):
        covered = {theme for passage in load_passages() for theme in passage.themes}
        missing = set(get_args(Theme)) - {"other"} - covered
        self.assertEqual(missing, set())

    def test_passages_are_short_and_complete(self):
        for passage in load_passages():
            with self.subTest(passage.id):
                self.assertLessEqual(len(passage.text), 300)
                self.assertTrue(passage.text.rstrip().endswith((".", "?", "!")))


if __name__ == "__main__":
    unittest.main()
