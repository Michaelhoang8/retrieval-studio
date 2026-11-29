"""Reject corrupted evidence even when a caller recomputes superficial hashes."""

import copy
import gzip
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from study.io import ROOT, digest, load_rows, strict_json
from study.service import Study, finite_vector


class ArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.good = Study()

    def candidate(self):
        altered = copy.copy(self.good)
        altered.cases = copy.deepcopy(self.good.cases)
        altered.report = copy.deepcopy(self.good.report)
        return altered

    def test_rehashed_candidate_feature_is_not_trusted(self):
        altered = self.candidate()
        altered.cases[0]["candidates"][0]["features"][0] += 0.01
        with self.assertRaisesRegex(ValueError, "features differ"):
            altered._validate_evaluation()

    def test_reordered_ranking_is_not_trusted(self):
        altered = self.candidate()
        ranking = altered.cases[0]["rankings"]["reranker"]
        ranking[0], ranking[1] = ranking[1], ranking[0]
        with self.assertRaisesRegex(ValueError, "rankings differ"):
            altered._validate_evaluation()

    def test_fabricated_metric_and_failure_stage_reject(self):
        for field in ("metric", "stage"):
            altered = self.candidate()
            if field == "metric":
                altered.cases[0]["metrics"]["reranker"]["mrr10"] = -1
            else:
                altered.cases[0]["failure_stage"] = "fabricated"
            with self.assertRaises(ValueError):
                altered._validate_evaluation()

    def test_duplicate_or_injected_case_rejects(self):
        for kind in ("duplicate", "injected"):
            altered = self.candidate()
            if kind == "duplicate":
                altered.cases[0] = copy.deepcopy(altered.cases[1])
            else:
                altered.cases[0]["id"] = "unknown"
            with self.assertRaisesRegex(ValueError, "missing, duplicated or injected"):
                altered._validate_evaluation()

    def test_summary_nan_cannot_pass_comparison(self):
        altered = self.candidate()
        altered.report["metrics"]["reranker"]["mrr10"] = float("nan")
        with self.assertRaisesRegex(ValueError, "Summary does not reconcile"):
            altered._validate_evaluation()

    def test_changed_publisher_text_rejects_even_with_new_text_hash(self):
        passages = copy.deepcopy(self.good.index.passages)
        passages[0]["text"] += " invented sentence"
        passages[0]["text_sha256"] = digest(passages[0]["text"].encode())
        with self.assertRaisesRegex(ValueError, "pinned publisher text"):
            self.good._validate_sources(passages, list(self.good.queries.values()))

    def test_changed_split_or_answer_offset_rejects(self):
        for field in ("split", "answer"):
            queries = copy.deepcopy(list(self.good.queries.values()))
            if field == "split":
                queries[0]["split"] = "train"
            else:
                queries[0]["answers"][0]["answer_start"] += 1
            with self.assertRaises(ValueError):
                self.good._validate_sources(self.good.index.passages, queries)

    def test_empty_inventory_and_wrong_source_fail_startup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "corpus").mkdir()
            original = self.good.manifest
            for mutate in (
                lambda m: m.update(files={}),
                lambda m: m.update(source_sha256={}),
            ):
                manifest = copy.deepcopy(original)
                mutate(manifest)
                (root / "corpus/manifest.json").write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, "inventory or source identity"):
                    Study(root)

    def test_mixed_model_source_rejects_startup(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("corpus", "artifacts", "study", "scripts"):
                shutil.copytree(
                    ROOT / name,
                    root / name,
                    ignore=shutil.ignore_patterns("__pycache__"),
                )
            path = root / "artifacts/ranker.json"
            model = copy.deepcopy(self.good.model)
            model["source_sha256"]["train-v1.1.json"] = "0" * 64
            path.write_text(json.dumps(model))
            with self.assertRaisesRegex(ValueError, "model inventory"):
                Study(root)

    def test_bounded_gzip_strict_json_and_finite_models(self):
        for value in ('{"x":NaN}', '{"x":1,"x":2}', '{"x":1} {}'):
            with self.assertRaises(ValueError):
                strict_json(value)
        for vector in ([10**1000] * 8, [True] * 8, [float("nan")] * 8, [0] * 7):
            self.assertFalse(finite_vector(vector))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "rows.gz"
            path.write_bytes(gzip.compress(b"{}\n" * 100))
            with self.assertRaisesRegex(ValueError, "byte limit"):
                load_rows(path, maximum=20)


if __name__ == "__main__":
    unittest.main()
