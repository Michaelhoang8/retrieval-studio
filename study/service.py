"""Read-only artifact validation and bounded search operations."""

from collections import Counter, defaultdict
import json
import math
import re
import time
from urllib.parse import quote

from .io import (
    ROOT,
    SOURCES,
    canonical,
    digest,
    load_rows,
    source_document,
    strict_json,
)
from .metrics import query_metrics, summarize
from .retrieval import (
    CANDIDATES,
    FEATURES,
    FEATURE_VERSION,
    Index,
    model_score,
    rerank,
    validate_query,
)

SOURCE_FILES = {
    "study/io.py",
    "study/retrieval.py",
    "study/metrics.py",
    "scripts/prepare_corpus.py",
    "scripts/train_ranker.py",
}
SPLIT_SALT = "retrieval-studio/squad-v1/article-split-2026-11-29"


def finite_vector(values, positive=False):
    return (
        isinstance(values, list)
        and len(values) == len(FEATURES)
        and all(
            type(x) in {int, float}
            and abs(x) <= 1e6
            and math.isfinite(x)
            and (not positive or x > 0)
            for x in values
        )
    )


class Study:
    def __init__(self, root=ROOT):
        self.root = root
        manifest_bytes = (
            (root / "corpus/manifest.json").read_bytes().replace(b"\r\n", b"\n")
        )
        manifest = strict_json(manifest_bytes)
        if manifest["source_sha256"] != SOURCES or set(manifest["files"]) != {
            "passages",
            "queries",
        }:
            raise ValueError("Incorrect corpus inventory or source identity")
        self.manifest = manifest
        for key in ("passages", "queries"):
            expected_name = "corpus/" + key + ".jsonl.gz"
            record = manifest["files"][key]
            if (
                record["file"] != expected_name
                or digest((root / expected_name).read_bytes()) != record["gzip_sha256"]
            ):
                raise ValueError("Invalid corpus file binding")
        passages = load_rows(
            root / "corpus/passages.jsonl.gz",
            manifest["files"]["passages"]["logical_sha256"],
        )
        queries = load_rows(
            root / "corpus/queries.jsonl.gz",
            manifest["files"]["queries"]["logical_sha256"],
        )
        self._validate_sources(passages, queries)
        self.index = Index(passages)
        self.queries = {row["id"]: row for row in queries}
        self.model = strict_json(
            (root / "artifacts/ranker.json").read_text(encoding="utf-8")
        )
        model = self.model
        if (
            model.get("schema") != "retrieval-studio/ranker-v1"
            or model.get("feature_version") != FEATURE_VERSION
            or model.get("candidate_count") != CANDIDATES
            or model.get("corpus_manifest_sha256") != digest(manifest_bytes)
            or model.get("source_sha256") != SOURCES
            or set(model.get("training_source_sha256_lf", {})) != SOURCE_FILES
            or set(model.get("models", {})) != {"reranker", "without_position"}
            or model.get("default") not in {"reranker", "bm25"}
        ):
            raise ValueError("Invalid model inventory or corpus/feature binding")
        for name, expected in model["training_source_sha256_lf"].items():
            if digest((root / name).read_bytes().replace(b"\r\n", b"\n")) != expected:
                raise ValueError(
                    "Training source changed; rebuild model and evaluation"
                )
        for specification in model["models"].values():
            if (
                specification.get("features") != FEATURES
                or not finite_vector(specification.get("weights"))
                or not finite_vector(specification.get("mean"))
                or not finite_vector(specification.get("scale"), positive=True)
            ):
                raise ValueError("Invalid feature model")
        self.report = strict_json(
            (root / "artifacts/evaluation.json").read_text(encoding="utf-8")
        )
        if (
            self.report["model_canonical_sha256"] != digest(canonical(model))
            or self.report["corpus_manifest_sha256"] != digest(manifest_bytes)
            or self.report["cases"]["file"] != "artifacts/heldout.jsonl.gz"
            or self.report["default_selected_on_tuning"] != model["default"]
        ):
            raise ValueError("Evaluation belongs to another model/corpus")
        if (
            digest((root / "artifacts/heldout.jsonl.gz").read_bytes())
            != self.report["cases"]["gzip_sha256"]
        ):
            raise ValueError("Held-out compressed file binding differs")
        self.cases = load_rows(
            root / "artifacts/heldout.jsonl.gz", self.report["cases"]["logical_sha256"]
        )
        self._validate_evaluation()
        self.cases_by_id = {case["id"]: case for case in self.cases}
        self.fingerprint = digest(
            canonical(
                {"model": digest(canonical(model)), "corpus": digest(manifest_bytes)}
            )
        )

    def _validate_sources(self, passages, queries):
        source_lookup, source_queries = {}, {}
        context_partitions, question_partitions = defaultdict(set), defaultdict(set)
        for filename in SOURCES:
            doc = source_document(filename, self.root)
            for ordinal, article in enumerate(doc["data"]):
                title = article["title"]
                code = digest((SPLIT_SALT + "\0" + title).encode())
                split = (
                    "heldout"
                    if filename.startswith("dev-")
                    else ("tuning" if int(code[:8], 16) % 5 == 0 else "train")
                )
                for pordinal, paragraph in enumerate(article["paragraphs"]):
                    source_lookup[(filename, ordinal, pordinal)] = (
                        title,
                        paragraph["context"],
                        split,
                    )
                    context_partitions[digest(paragraph["context"].encode())].add(split)
                    for query in paragraph["qas"]:
                        source_queries[query["id"]] = (
                            query,
                            filename,
                            title,
                            paragraph["context"],
                            split,
                        )
                        question_partitions[
                            " ".join(query["question"].casefold().split())
                        ].add(split)
        if (
            len(passages) != len(source_lookup)
            or len(passages) != self.manifest["publisher_passages"]
        ):
            raise ValueError("Corpus omits or duplicates publisher passages")
        seen = set()
        documents = {}
        for row in passages:
            key = (row["source"], row["article_ordinal"], row["paragraph_ordinal"])
            if key in seen or key not in source_lookup:
                raise ValueError("Duplicate or unknown publisher position")
            seen.add(key)
            title, text, split = source_lookup[key]
            expected_id = digest((title + "\0" + str(key[2]) + "\0" + text).encode())[
                :24
            ]
            if (
                row["title"] != title
                or row["text"] != text
                or row["article_split"] != split
                or row["text_sha256"] != digest(text.encode())
                or row["id"] != expected_id
            ):
                raise ValueError("Passage differs from pinned publisher text")
            documents[row["id"]] = row
        selected_ids, title_splits, question_splits, context_splits = (
            set(),
            defaultdict(set),
            defaultdict(set),
            defaultdict(set),
        )
        for row in queries:
            if row["id"] in selected_ids or row["id"] not in source_queries:
                raise ValueError("Duplicate or unknown selected question")
            selected_ids.add(row["id"])
            query, filename, title, context, split = source_queries[row["id"]]
            passage = documents.get(row["document_id"])
            if (
                not passage
                or row["query"] != query["question"]
                or row["answers"] != query["answers"]
                or row["title"] != title
                or row["split"] != split
                or row["source"] != filename
                or passage["text"] != context
                or passage["title"] != title
                or row["text_sha256"] != passage["text_sha256"]
            ):
                raise ValueError("Question or reference passage differs from publisher")
            if not row["answers"] or any(
                context[a["answer_start"] : a["answer_start"] + len(a["text"])]
                != a["text"]
                for a in row["answers"]
            ):
                raise ValueError("Invalid answer span")
            title_splits[title].add(split)
            question_splits[" ".join(row["query"].casefold().split())].add(split)
            context_splits[row["text_sha256"]].add(split)
        if any(
            len(splits) > 1
            for mapping in (title_splits, question_splits, context_splits)
            for splits in mapping.values()
        ):
            raise ValueError("Supervision overlaps partitions")
        if (
            dict(Counter(row["split"] for row in queries))
            != self.manifest["selected_queries"]
        ):
            raise ValueError("Query partition counts differ")
        caps = {"train": 12, "tuning": 8, "heldout": 20}
        if (
            self.manifest["split_salt"] != SPLIT_SALT
            or self.manifest["per_article_question_caps"] != caps
        ):
            raise ValueError("Unexpected selection contract")
        eligible = defaultdict(list)
        for identifier, (
            question,
            filename,
            title,
            context,
            split,
        ) in source_queries.items():
            normalized = " ".join(question["question"].casefold().split())
            valid = question["answers"] and all(
                type(a["answer_start"]) is int
                and a["answer_start"] >= 0
                and context[a["answer_start"] : a["answer_start"] + len(a["text"])]
                == a["text"]
                for a in question["answers"]
            )
            if (
                valid
                and len(context_partitions[digest(context.encode())]) == 1
                and len(question_partitions[normalized]) == 1
            ):
                eligible[title].append(
                    (
                        digest((SPLIT_SALT + "\0" + identifier).encode()),
                        identifier,
                        normalized,
                        split,
                    )
                )
        selected_expected = set()
        for group in eligible.values():
            seen_questions = set()
            for _, identifier, normalized, split in sorted(group):
                if normalized not in seen_questions:
                    selected_expected.add(identifier)
                    seen_questions.add(normalized)
                if len(seen_questions) == caps[split]:
                    break
        if selected_ids != selected_expected:
            raise ValueError("Selected question IDs differ from fixed source selection")
        if {
            split: len({q["title"] for q in queries if q["split"] == split})
            for split in caps
        } != self.manifest["selected_articles"]:
            raise ValueError("Selected title counts differ")

    def _validate_evaluation(self):
        expected = {
            qid for qid, row in self.queries.items() if row["split"] == "heldout"
        }
        if (
            len(self.cases) != len(expected)
            or {row["id"] for row in self.cases} != expected
        ):
            raise ValueError("Held-out cases missing, duplicated or injected")
        if self.report["heldout_queries"] != len(expected) or self.report["cases"][
            "rows"
        ] != len(expected):
            raise ValueError("Incorrect held-out case counts")
        for case in self.cases:
            query = self.queries[case["id"]]
            if (
                case["expected_id"] != query["document_id"]
                or case["query"] != query["query"]
                or case["title"] != query["title"]
                or len(case["candidates"]) > CANDIDATES
            ):
                raise ValueError("Held-out lineage mismatch")
            expected_candidates = self.index.candidates(query["query"])
            candidate_ids = [
                self.index.passages[number]["id"] for number, _ in expected_candidates
            ]
            if [row["id"] for row in case["candidates"]] != candidate_ids:
                raise ValueError("Stored candidates differ from the actual index")
            for stored, (number, score) in zip(
                case["candidates"], expected_candidates, strict=True
            ):
                features = self.index.feature_vector(query["query"], number, score)
                if not finite_vector(stored["features"]) or any(
                    abs(a - b) > 2e-10
                    for a, b in zip(features, stored["features"], strict=True)
                ):
                    raise ValueError("Stored ranking features differ from source text")
            expected_rankings = {
                "bm25": candidate_ids,
                "tfidf": [
                    self.index.passages[number]["id"]
                    for number, _ in self.index.candidates(
                        query["query"], algorithm="tfidf"
                    )
                ],
            }
            for method, model in self.model["models"].items():
                ordered = sorted(
                    case["candidates"],
                    key=lambda row: (
                        -model_score(row["features"], model)[0],
                        row["id"],
                    ),
                )
                expected_rankings[method] = [row["id"] for row in ordered]
            if (
                case["rankings"] != expected_rankings
                or case["tfidf"] != expected_rankings["tfidf"]
            ):
                raise ValueError("Stored rankings differ from frozen model")
            for name, ids in case["rankings"].items():
                if name not in {"bm25", "tfidf", "reranker", "without_position"}:
                    raise ValueError("Unknown evaluation method")
                if query_metrics(ids, case["expected_id"]) != case["metrics"][name]:
                    raise ValueError("Stored metric does not match ranking")
            if set(case["rankings"]) != {
                "bm25",
                "tfidf",
                "reranker",
                "without_position",
            }:
                raise ValueError("Missing evaluation method")
            expected_stage = (
                "candidate_miss"
                if not case["metrics"]["bm25"]["candidate_hit"]
                else (
                    "ranked_first"
                    if case["metrics"][self.model["default"]]["hit1"]
                    else "ranking_miss"
                )
            )
            if case["failure_stage"] != expected_stage:
                raise ValueError("Incorrect failure-stage annotation")
        if set(self.report["metrics"]) != {
            "bm25",
            "tfidf",
            "reranker",
            "without_position",
        }:
            raise ValueError("Incomplete summary methods")
        if (
            self.report["heldout_articles"]
            != len({case["title"] for case in self.cases})
            or self.report["candidate_count"] != CANDIDATES
            or self.report["passages"] != len(self.index.passages)
            or self.report["vocabulary"] != len(self.index.df)
        ):
            raise ValueError("Summary corpus counts differ")
        for method in self.report["metrics"]:
            actual = summarize([case["metrics"][method] for case in self.cases])
            stored = self.report["metrics"][method]
            if set(stored) != set(actual) or any(
                type(stored[key]) not in {float, int}
                or not 0 <= stored[key] <= 1
                or abs(value - stored[key]) > 1e-12
                for key, value in actual.items()
            ):
                raise ValueError("Summary does not reconcile")

    def search(self, request):
        if not isinstance(request, dict) or set(request) - {
            "query",
            "algorithm",
            "top_k",
        }:
            raise ValueError("Expected query, algorithm and optional top_k")
        query = request.get("query")
        terms = validate_query(query)
        algorithm = request.get("algorithm", self.model["default"])
        if not isinstance(algorithm, str) or algorithm not in {
            "bm25",
            "tfidf",
            "reranker",
            "without_position",
        }:
            raise ValueError("Unknown ranking method")
        limit = request.get("top_k", 10)
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("top_k must be 1–20")
        started = time.perf_counter()
        candidates = self.index.candidates(
            query, algorithm="tfidf" if algorithm == "tfidf" else "bm25"
        )
        if algorithm in self.model["models"]:
            rows = rerank(
                self.index, query, candidates, self.model["models"][algorithm]
            )
        else:
            rows = [
                {
                    "number": number,
                    "score": score,
                    "features": self.index.feature_vector(query, number),
                    "contributions": None,
                }
                for number, score in candidates
            ]
        results = []
        for rank, row in enumerate(rows[:limit], 1):
            passage = self.index.passages[row["number"]]
            results.append(
                {
                    "rank": rank,
                    "id": passage["id"],
                    "title": passage["title"],
                    "text": passage["text"],
                    "score": row["score"],
                    "features": dict(zip(FEATURES, row["features"])),
                    "model_contributions": (
                        dict(zip(FEATURES, row["contributions"]))
                        if row["contributions"]
                        else None
                    ),
                    "terms": self.index.explain_terms(query, row["number"]),
                    "highlights": self.index.highlights(query, row["number"]),
                    "citation": self.citation(passage),
                }
            )
        return {
            "query": query,
            "algorithm": algorithm,
            "results": results,
            "retrieval_ms": (time.perf_counter() - started) * 1000,
            "candidate_count": len(candidates),
            "candidate_limit": CANDIDATES,
            "known_terms": sorted({t for t, _, _ in terms} & self.index.df.keys()),
            "unknown_terms": sorted({t for t, _, _ in terms} - self.index.df.keys()),
            "fingerprint": self.fingerprint,
            "score_units": "Ranking values, not probabilities",
            "offset_units": "Unicode code points in exact publisher paragraph text",
        }

    def citation(self, passage):
        return {
            "dataset": "SQuAD 1.1",
            "id": passage["id"],
            "title": passage["title"],
            "source": passage["source"],
            "source_sha256": SOURCES[passage["source"]],
            "article_ordinal": passage["article_ordinal"],
            "paragraph_ordinal": passage["paragraph_ordinal"],
            "text_sha256": passage["text_sha256"],
            "article_url": "https://en.wikipedia.org/wiki/"
            + quote(passage["title"], safe=""),
            "license": "CC BY-SA 4.0",
            "note": "Exact dataset snapshot; current Wikipedia page may differ.",
        }

    def passage(self, identifier):
        if (
            not isinstance(identifier, str)
            or not re.fullmatch("[a-f0-9]{24}", identifier)
            or identifier not in self.index.by_id
        ):
            raise KeyError("Unknown passage")
        row = self.index.passages[self.index.by_id[identifier]]
        neighbors = [
            p
            for p in self.index.passages
            if p["title"] == row["title"]
            and abs(p["paragraph_ordinal"] - row["paragraph_ordinal"]) <= 1
        ]
        return {
            "passage": row,
            "citation": self.citation(row),
            "neighbors": sorted(neighbors, key=lambda p: p["paragraph_ordinal"]),
            "fingerprint": self.fingerprint,
        }
