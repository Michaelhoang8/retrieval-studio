import math
import unittest
from concurrent.futures import ThreadPoolExecutor

from study.metrics import query_metrics, summarize
from study.retrieval import FEATURES, Index, model_score, tokenize, validate_query


def passages(*texts):
    return [
        {"id": f"{i:024x}", "title": f"Article_{i}", "text": text}
        for i, text in enumerate(texts)
    ]


class RetrievalTests(unittest.TestCase):
    def test_bm25_independent_formula_and_term_sum(self):
        index = Index(
            passages(
                "apple apple banana", "apple cherry", "banana cherry cherry cherry"
            )
        )
        result = dict(index.candidates("apple banana"))
        # N=3, df=2, mean length=3; k1=1.5,b=.75.
        expected = math.log(1.6) * 2 * 2.5 / 3.5 + math.log(1.6)
        self.assertAlmostEqual(result[0], expected)
        self.assertAlmostEqual(
            sum(t["bm25_contribution"] for t in index.explain_terms("apple banana", 0)),
            expected,
        )
        self.assertEqual(
            index.candidates("apple banana"), index.candidates("apple apple banana")
        )

    def test_tfidf_independent_cosine_and_repetition(self):
        index = Index(passages("copper copper metal", "copper wire", "glass"))
        df_copper = math.log(4 / 3) + 1
        df_metal = math.log(4 / 2) + 1
        numerator = (1 + math.log(2)) * df_copper
        expected = numerator / math.sqrt(numerator * numerator + df_metal * df_metal)
        self.assertAlmostEqual(
            dict(index.candidates("copper", algorithm="tfidf"))[0], expected
        )
        self.assertAlmostEqual(index.feature_vector("copper", 0)[1], expected)

    def test_ties_are_by_document_id_and_input_order_independent(self):
        documents = passages("copper wire", "copper wire", "glass")
        first, second = Index(documents), Index(list(reversed(documents)))
        ids = lambda index: [
            index.passages[i]["id"] for i, _ in index.candidates("copper")
        ]
        self.assertEqual(ids(first), ids(second))
        self.assertEqual(ids(first), [documents[0]["id"], documents[1]["id"]])

    def test_positional_features_distinguish_order_and_gap(self):
        index = Index(passages("alpha beta", "beta alpha", "alpha distant word beta"))
        close = index.feature_vector("alpha beta", 0)
        reversed_order = index.feature_vector("alpha beta", 1)
        far = index.feature_vector("alpha beta", 2)
        self.assertEqual(close[5:7], [1, 1])
        self.assertEqual(reversed_order[5:7], [0, 1])
        self.assertEqual(far[5:7], [0, 0.5])

    def test_exact_codepoint_offsets_and_untrusted_html(self):
        text = "🚀 Straße café <script>alert(1)</script>"
        index = Index(passages(text))
        rows = index.highlights("STRASSE CAFÉ script", 0)
        self.assertEqual(
            [text[r["start"] : r["end"]] for r in rows],
            ["Straße", "café", "script", "script"],
        )
        self.assertEqual(index.passages[0]["text"], text)

    def test_unknown_and_stopword_only_queries_return_no_candidates(self):
        index = Index(passages("alpha beta"))
        self.assertEqual(index.candidates("galacticunicorn"), [])
        self.assertEqual(index.candidates("the and"), [])
        for value in (None, [], {}, "", "x" * 501, "word " * 65):
            with self.subTest(value=str(value)[:20]), self.assertRaises(ValueError):
                validate_query(value)

    def test_candidate_limits_and_algorithm_reject(self):
        index = Index(passages("alpha beta"))
        for count in (0, -1, 101, True, 1.5, []):
            with self.assertRaises(ValueError):
                index.candidates("alpha", count=count)
        with self.assertRaises(ValueError):
            index.candidates("alpha", algorithm="unknown")

    def test_concurrent_queries_leave_index_unchanged(self):
        index = Index(passages("alpha beta", "alpha gamma", "gamma delta"))
        before = repr(index.counts), repr(index.postings)
        queries = ["alpha", "gamma", "beta delta"] * 30
        expected = [index.candidates(q) for q in queries]
        with ThreadPoolExecutor(max_workers=8) as pool:
            actual = list(pool.map(index.candidates, queries))
        self.assertEqual(actual, expected)
        self.assertEqual((repr(index.counts), repr(index.postings)), before)

    def test_model_contributions_reconcile_without_probability_claim(self):
        model = {
            "mean": [1.0] * len(FEATURES),
            "scale": [2.0] * len(FEATURES),
            "weights": list(range(len(FEATURES))),
        }
        score, values = model_score([5.0] * len(FEATURES), model)
        self.assertEqual(score, 56)
        self.assertEqual(sum(values), score)

    def test_known_parent_metrics_cutoff_and_missing(self):
        ids = [str(i) for i in range(40)]
        self.assertEqual(query_metrics(ids, "0")["hit1"], 1)
        self.assertAlmostEqual(query_metrics(ids, "4")["mrr10"], 0.2)
        self.assertEqual(query_metrics(ids, "9")["mrr10"], 0.1)
        self.assertEqual(query_metrics(ids, "10")["mrr10"], 0)
        self.assertEqual(query_metrics(ids, "missing")["candidate_hit"], 0)
        self.assertAlmostEqual(
            summarize([query_metrics(ids, "0"), query_metrics(ids, "4")])["mrr10"], 0.6
        )
        with self.assertRaises(ValueError):
            query_metrics(["x", "x"], "x")
