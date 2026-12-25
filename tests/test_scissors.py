"""The committed page has to be the one its parts make."""

import json
import unittest
from pathlib import Path

from scissors import build

ROOT = Path(__file__).resolve().parents[1]


class ScissorsPageTests(unittest.TestCase):
    def test_the_committed_page_is_current(self):
        page = (ROOT / "scissors/index.html").read_text(encoding="utf-8")
        self.assertEqual(page, build.page())

    def test_marked_answers_say_what_the_answer_is(self):
        data = json.loads((ROOT / "scissors/examples.json").read_text(encoding="utf-8"))
        words = data["words"].split(" ")
        for example in data["examples"]:
            marked = 0
            for cut in example["cuts"]:
                for start, long, *spot in cut:
                    if spot:
                        marked += 1
                        shown = " ".join(words[start + spot[0] : start + spot[1]])
                        self.assertIn(example["answer"].split()[-1].strip("."), shown)
            self.assertGreater(marked, 0)


if __name__ == "__main__":
    unittest.main()
