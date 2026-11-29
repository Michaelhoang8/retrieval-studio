import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

from portfolio.db import initialize
from portfolio.server import handler_for
from study.service import Study


class StudyHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = Study()
        cls.folder = tempfile.TemporaryDirectory()
        database = str(Path(cls.folder.name) / "test.db")
        initialize(database)
        cls.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), handler_for(database, study=cls.study)
        )
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.folder.cleanup()

    def call(self, path, value=None, method=None, headers=None):
        connection = HTTPConnection(*self.server.server_address, timeout=20)
        data = json.dumps(value).encode() if value is not None else None
        defaults = {"Content-Type": "application/json", "X-Portfolio-Client": "browser"}
        if headers is not None:
            defaults = headers
        connection.request(
            method or ("POST" if value is not None else "GET"), path, data, defaults
        )
        response = connection.getresponse()
        status, response_headers, raw = (
            response.status,
            dict(response.headers),
            response.read(),
        )
        connection.close()
        return status, response_headers, raw

    def test_actual_search_scores_highlights_and_citation(self):
        status, _, raw = self.call(
            "/api/study/search",
            {"query": "quantum mechanics particles", "algorithm": "reranker"},
        )
        self.assertEqual(status, 200)
        response = json.loads(raw)
        self.assertGreater(len(response["results"]), 0)
        for item in response["results"]:
            self.assertAlmostEqual(
                item["score"], sum(item["model_contributions"].values())
            )
            original = self.study.index.passages[self.study.index.by_id[item["id"]]]
            self.assertEqual(item["text"], original["text"])
            self.assertEqual(item["citation"]["text_sha256"], original["text_sha256"])
            for mark in item["highlights"]:
                self.assertEqual(
                    item["text"][mark["start"] : mark["end"]].casefold(), mark["term"]
                )

    def test_invalid_search_requests_fail_as_400(self):
        bad = [
            {},
            {"query": None},
            {"query": []},
            {"query": "x" * 501},
            {"query": "valid", "top_k": True},
            {"query": "valid", "top_k": 10**1000},
            {"query": "valid", "algorithm": []},
            {"query": "valid", "algorithm": {}},
            {"query": "valid", "answer": "not permitted"},
        ]
        for value in bad:
            with self.subTest(value=str(value)[:40]):
                self.assertEqual(self.call("/api/study/search", value)[0], 400)

    def test_empty_overlap_is_valid_and_no_answer_is_generated(self):
        status, _, raw = self.call(
            "/api/study/search", {"query": "zzznotincorpuszzzzz"}
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["results"], [])
        self.assertNotIn("answer", json.loads(raw))

    def test_cases_filter_pagination_and_known_reference(self):
        status, _, raw = self.call("/api/study/cases?stage=candidate_miss&limit=2")
        self.assertEqual(status, 200)
        result = json.loads(raw)
        self.assertEqual(len(result["rows"]), 2)
        self.assertTrue(
            all(row["failure_stage"] == "candidate_miss" for row in result["rows"])
        )
        case = result["rows"][0]
        status, _, raw = self.call("/api/study/case/" + case["id"])
        self.assertEqual(status, 200)
        self.assertGreater(len(json.loads(raw)["reference_answers"]), 0)
        status, _, raw = self.call("/api/study/passage/" + case["expected_id"])
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["passage"]["id"], case["expected_id"])

    def test_unknown_ids_and_invalid_filters_reject(self):
        for path in [
            "/api/study/case/unknown",
            "/api/study/passage/unknown",
            "/api/study/nope",
        ]:
            with self.subTest(path=path):
                self.assertEqual(self.call(path)[0], 404)
        for query in [
            "limit=0",
            "offset=-1",
            "stage=unknown",
            "limit=1&limit=2",
            "offset=10000",
            "unknown=1",
        ]:
            with self.subTest(query=query):
                self.assertEqual(self.call("/api/study/cases?" + query)[0], 400)

    def test_attachment_export_matches_live_report_and_head_is_empty(self):
        status, headers, raw = self.call("/api/study/export")
        self.assertEqual(status, 200)
        self.assertEqual(
            headers["Content-Disposition"],
            'attachment; filename="retrieval-studio-evaluation.json"',
        )
        self.assertEqual(json.loads(raw), self.study.report)
        status, head, body = self.call("/api/study/export", method="HEAD")
        self.assertEqual(status, 200)
        self.assertEqual(body, b"")
        self.assertEqual(int(head["Content-Length"]), len(raw))

    def test_exact_static_asset_boundary_and_font_types(self):
        for path in [
            "/",
            "/legacy",
            "/web/studio.js",
            "/web/view.js",
            "/web/fonts/Newsreader.ttf",
            "/web/fonts/IBMPlexSans.ttf",
        ]:
            status, headers, raw = self.call(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(len(raw), int(headers["Content-Length"]))
            if path.endswith(".ttf"):
                self.assertEqual(headers["Content-Type"], "font/ttf")
        for path in [
            "/study/service.py",
            "/artifacts/ranker.json",
            "/corpus/source/train-v1.1.json.gz",
            "/web/../run.py",
        ]:
            self.assertEqual(self.call(path)[0], 404, path)

    def test_host_and_browser_post_boundary(self):
        self.assertEqual(
            self.call("/api/study", headers={"Host": "example.invalid"})[0], 400
        )
        self.assertEqual(
            self.call(
                "/api/study/search",
                {"query": "physics"},
                headers={"Content-Type": "application/json"},
            )[0],
            403,
        )
