"""Check the cutting and the search against slower, simpler versions."""

import json
import math
import unittest

from scissors import measure
from scissors.cut import WORD, Library, Search, found, read, sentences


def passage(name, article, order, text):
    return {"id": name, "source": "a.json", "article_ordinal": article, "paragraph_ordinal": order, "text": text}


SMALL = [
    passage("b", 0, 1, "Dr. Lee found it in 1880. It was red! Was it?"),
    passage("a", 0, 0, "One two three. Four five."),
    passage("c", 1, 0, "Red fish swim. Blue fish don't."),
]


class SmallTests(unittest.TestCase):
    def test_sentences_end_where_they_should(self):
        text = "Dr. Lee met J. R. Smith in the U.S. Navy. He said “Go!” They went."
        self.assertEqual([text[a:b].strip() for a, b in sentences(text)], ["Dr. Lee met J. R. Smith in the U.S. Navy.", "He said “Go!”", "They went."])

    def test_pieces_cover_everything_once_and_stay_inside_an_article(self):
        library = Library(SMALL)
        for unit, size in (("sentences", 1), ("sentences", 2), ("paragraphs", 1), ("paragraphs", 2), ("articles", 1)):
            pieces = library.pieces(unit, size)
            covered = [w for a, b in pieces for w in range(a, b)]
            self.assertEqual(covered, list(range(len(library.words))))
            self.assertFalse(any(a < edge < b for a, b in pieces for edge in library.articles))
        self.assertEqual(" ".join(library.words[slice(*library.answer("b", 20, "1880"))]), "1880.")

    def test_reading_stops_at_the_limit(self):
        pieces = [(0, 5), (5, 9), (9, 30)]
        self.assertEqual(read([2, 0, 1], pieces, 23), [(9, 30), (0, 2)])
        self.assertTrue(found([(9, 30)], [(28, 30)]))
        self.assertFalse(found([(9, 20), (20, 30)], [(18, 22)]))


class WholeLibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.library, cls.questions, cls.answers = measure.shelves()

    def test_the_search_agrees_with_adding_scores_up_one_at_a_time(self):
        pieces = self.library.pieces("paragraphs", 1)
        search = Search(self.library, pieces)
        bags = [WORD.findall(" ".join(self.library.words[a:b]).lower()) for a, b in pieces]
        usual = sum(map(len, bags)) / len(bags)
        counts = []
        for bag in bags:
            count = {}
            for term in bag:
                count[term] = count.get(term, 0) + 1
            counts.append(count)
        for question in self.questions[::120]:
            terms = set(WORD.findall(question["query"].lower()))
            rare = {t: sum(t in c for c in counts) for t in terms}
            scores = []
            for n, count in enumerate(counts):
                total = 0
                for t in terms & count.keys():
                    weight = math.log(1 + (len(bags) - rare[t] + 0.5) / (rare[t] + 0.5))
                    total += weight * count[t] * 2.2 / (count[t] + 1.2 * (0.25 + 0.75 * len(bags[n]) / usual))
                scores.append((-round(total, 9), n))
            self.assertEqual(list(search.rank(question["query"], 10)), [n for _, n in sorted(scores)[:10]])

    def test_the_written_results_come_out_again(self):
        results = json.loads((measure.HERE / "results.json").read_text(encoding="utf-8"))
        for (name, unit, size), row in zip(measure.CUTS, results["cuts"], strict=True):
            if name not in ("One sentence", "A paragraph", "The whole article"):
                continue
            pieces = self.library.pieces(unit, size)
            search = Search(self.library, pieces)
            for budget in (0, 2):
                hits = [found(read(search.rank(q["query"]), pieces, results["budgets"][budget]), a) for q, a in zip(self.questions, self.answers, strict=True)]
                self.assertAlmostEqual(measure.share(hits), row["found"][budget], delta=0.11)


if __name__ == "__main__":
    unittest.main()
