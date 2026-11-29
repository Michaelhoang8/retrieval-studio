"""Independent sparse-matrix ranking and publisher-lineage reconciliation.

Imports no application module. Retained queries/models are inputs, never labels
used to alter ranking parameters. SciPy CSR products score every corpus passage.
"""

from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
import re

import numpy as np
from scipy.sparse import csr_matrix

ROOT = Path(__file__).resolve().parents[1]
STOP = set(
    "a an and are as at be been being but by can could did do does for from had has have he her hers him his how i if in into is it its may might more most no not of on or our ours she should so than that the their them then there these they this those to was we were what when where which who why will with would you your".split()
)
EXPECTED_SOURCES = {
    "train-v1.1.json": "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955",
    "dev-v1.1.json": "95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9",
}


def words(text):
    return [
        word.casefold()
        for word in re.findall(r"[^\W_]+", text)
        if word.casefold() not in STOP
    ]


def rows(name):
    with gzip.open(ROOT / name, "rt", encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def sha(payload):
    return hashlib.sha256(payload).hexdigest()


def features(query, document, bm25, cosine, idfs):
    q, d = words(query), words(document["text"])
    unique, matched = set(q), set(q) & set(d)
    known = unique & idfs.keys()
    pairs = set(zip(q, q[1:]))
    positions = [(i, word) for i, word in enumerate(d) if word in matched]
    minimum = math.inf
    # Separate direct scan over each possible left endpoint (bounded source passages).
    for i, (start, _) in enumerate(positions):
        found = set()
        for end, word in positions[i:]:
            found.add(word)
            if found == matched:
                minimum = min(minimum, end - start + 1)
                break
    return [
        bm25,
        cosine,
        sum(idfs[t] for t in sorted(matched))
        / (sum(idfs[t] for t in sorted(known)) or 1),
        len(matched) / (len(unique) or 1),
        len(unique & set(words(document["title"].replace("_", " "))))
        / (len(unique) or 1),
        len(pairs & set(zip(d, d[1:]))) / (len(pairs) or 1),
        len(matched) / minimum if matched else 0.0,
        1 / math.log(2 + len(d)),
    ]


def metrics(ids, expected):
    assert len(ids) == len(set(ids))
    rank = ids.index(expected) + 1 if expected in ids else None
    return {
        "rank": rank,
        "hit1": int(rank is not None and rank <= 1),
        "hit5": int(rank is not None and rank <= 5),
        "hit10": int(rank is not None and rank <= 10),
        "mrr10": 1 / rank if rank is not None and rank <= 10 else 0.0,
        "ndcg10": 1 / math.log2(rank + 1) if rank is not None and rank <= 10 else 0.0,
        "candidate_hit": int(rank is not None),
    }


def main():
    documents = rows("corpus/passages.jsonl.gz")
    queries = rows("corpus/queries.jsonl.gz")
    cases = rows("artifacts/heldout.jsonl.gz")
    model = json.loads((ROOT / "artifacts/ranker.json").read_text(encoding="utf-8"))
    report = json.loads(
        (ROOT / "artifacts/evaluation.json").read_text(encoding="utf-8")
    )
    manifest = json.loads((ROOT / "corpus/manifest.json").read_text(encoding="utf-8"))
    source_passages, source_questions = {}, {}
    for name, expected in EXPECTED_SOURCES.items():
        with gzip.open(ROOT / "corpus/source" / (name + ".gz"), "rb") as stream:
            raw = stream.read()
        assert sha(raw) == expected
        source = json.loads(raw)
        for a, article in enumerate(source["data"]):
            for p, passage in enumerate(article["paragraphs"]):
                source_passages[(name, a, p)] = (article["title"], passage["context"])
                for query in passage["qas"]:
                    source_questions[query["id"]] = (
                        query,
                        article["title"],
                        passage["context"],
                    )
    assert len(source_passages) == len(documents) == 20963
    for document in documents:
        title, text = source_passages[
            (
                document["source"],
                document["article_ordinal"],
                document["paragraph_ordinal"],
            )
        ]
        assert document["title"] == title and document["text"] == text
        assert document["text_sha256"] == sha(text.encode())
    by_id = {document["id"]: document for document in documents}
    # Reconstruct the fixed selection from all publisher questions, not from the
    # retained manifest's claimed counts. None of these IDs depend on model scores.
    salt = "retrieval-studio/squad-v1/article-split-2026-11-29"
    dev_titles = {
        title
        for (name, _, _), (title, _) in source_passages.items()
        if name.startswith("dev-")
    }
    title_split = {
        title: (
            "heldout"
            if title in dev_titles
            else (
                "tuning"
                if int(sha((salt + "\0" + title).encode())[:8], 16) % 5 == 0
                else "train"
            )
        )
        for title, _ in source_passages.values()
    }
    question_splits, context_splits = defaultdict(set), defaultdict(set)
    for original, title, text in source_questions.values():
        question_splits[" ".join(original["question"].casefold().split())].add(
            title_split[title]
        )
        context_splits[sha(text.encode())].add(title_split[title])
    eligible = defaultdict(list)
    for identifier, (original, title, text) in source_questions.items():
        normalized = " ".join(original["question"].casefold().split())
        if (
            len(question_splits[normalized])
            == len(context_splits[sha(text.encode())])
            == 1
        ):
            assert original["answers"] and all(
                text[a["answer_start"] : a["answer_start"] + len(a["text"])]
                == a["text"]
                for a in original["answers"]
            )
            eligible[title].append(
                (sha((salt + "\0" + identifier).encode()), identifier, normalized)
            )
    selected = set()
    for title, group in eligible.items():
        seen = set()
        for _, identifier, normalized in sorted(group):
            if normalized not in seen:
                seen.add(normalized)
                selected.add(identifier)
            if (
                len(seen)
                == {"train": 12, "tuning": 8, "heldout": 20}[title_split[title]]
            ):
                break
    assert selected == {query["id"] for query in queries}
    split_titles = defaultdict(set)
    split_questions = defaultdict(set)
    for query in queries:
        original, title, text = source_questions[query["id"]]
        assert (
            query["query"] == original["question"]
            and query["answers"] == original["answers"]
        )
        assert query["title"] == title and by_id[query["document_id"]]["text"] == text
        assert all(
            text[a["answer_start"] : a["answer_start"] + len(a["text"])] == a["text"]
            for a in query["answers"]
        )
        split_titles[query["split"]].add(title)
        split_questions[query["split"]].add(" ".join(query["query"].casefold().split()))
    for left in split_titles:
        for right in split_titles:
            if left != right:
                assert not split_titles[left] & split_titles[right]
                assert not split_questions[left] & split_questions[right]
    assert {q["id"] for q in queries if q["split"] == "heldout"} == {
        case["id"] for case in cases
    }
    counts = [Counter(words(document["text"])) for document in documents]
    vocabulary = sorted(set().union(*(count.keys() for count in counts)))
    mapping = {word: i for i, word in enumerate(vocabulary)}
    row_ids, column_ids, values = [], [], []
    for i, count in enumerate(counts):
        for word, frequency in count.items():
            row_ids.append(i)
            column_ids.append(mapping[word])
            values.append(float(frequency))
    raw_matrix = csr_matrix(
        (values, (row_ids, column_ids)), shape=(len(documents), len(vocabulary))
    )
    lengths = np.asarray(raw_matrix.sum(axis=1)).ravel()
    frequencies = np.asarray((raw_matrix > 0).sum(axis=0)).ravel()
    bm25_idf = np.log1p((len(documents) - frequencies + 0.5) / (frequencies + 0.5))
    cosine_idf = np.log((1 + len(documents)) / (1 + frequencies)) + 1
    bm25 = raw_matrix.copy()
    each_row = np.repeat(np.arange(len(documents)), np.diff(bm25.indptr))
    bm25.data = (
        bm25_idf[bm25.indices]
        * bm25.data
        * 2.5
        / (bm25.data + 1.5 * (0.25 + 0.75 * lengths[each_row] / lengths.mean()))
    )
    tfidf = raw_matrix.copy()
    tfidf.data = (1 + np.log(tfidf.data)) * cosine_idf[tfidf.indices]
    norms = np.sqrt(np.asarray(tfidf.multiply(tfidf).sum(axis=1)).ravel())
    tfidf.data /= np.maximum(norms[each_row], 1e-300)
    ids = np.array([document["id"] for document in documents])
    idfs = dict(zip(vocabulary, bm25_idf))

    def independent_scores(text):
        query_vector, query_cosine = np.zeros(len(vocabulary)), np.zeros(
            len(vocabulary)
        )
        for word, count in Counter(words(text)).items():
            if word in mapping:
                col = mapping[word]
                query_vector[col] = 1
                query_cosine[col] = (1 + math.log(count)) * cosine_idf[col]
        query_cosine /= np.linalg.norm(query_cosine) or 1
        return bm25 @ query_vector, tfidf @ query_cosine

    # Rebuild only train features to verify scaling and the fitted objective.
    # This oracle uses sparse scores and a separate positional scan throughout.
    numbers = {str(identifier): i for i, identifier in enumerate(ids)}
    training_rows, differences = [], []
    for query in (q for q in queries if q["split"] == "train"):
        scores, cosines = independent_scores(query["query"])
        order = sorted(np.flatnonzero(scores > 0), key=lambda i: (-scores[i], ids[i]))[
            :40
        ]
        positive_number = numbers[query["document_id"]]
        positive = features(
            query["query"],
            documents[positive_number],
            float(scores[positive_number]),
            float(cosines[positive_number]),
            idfs,
        )
        negatives = [
            features(
                query["query"], documents[i], float(scores[i]), float(cosines[i]), idfs
            )
            for i in order
            if i != positive_number
        ][:5]
        training_rows.extend([positive, *negatives])
        differences.extend(
            [[p - n for p, n in zip(positive, negative)] for negative in negatives]
        )
    train_matrix, pairs = np.array(training_rows), np.array(differences)
    train_mean, train_scale = train_matrix.mean(axis=0), train_matrix.std(axis=0)
    train_scale[train_scale < 1e-12] = 1
    assert len(pairs) == model["training_pairs"]
    assert len(train_matrix) == model["training_feature_rows"]
    training_checks = {}
    for name, specification in model["models"].items():
        assert np.max(np.abs(train_mean - specification["mean"])) < 2e-10
        assert np.max(np.abs(train_scale - specification["scale"])) < 2e-10
        standardized = pairs / train_scale
        if name == "without_position":
            standardized[:, [5, 6]] = 0
        weights = np.array(specification["weights"])
        penalty = specification["regularization"]
        margins = standardized @ weights
        loss = np.logaddexp(0, -margins).mean() + penalty * np.dot(weights, weights) / 2
        gradient = (
            -(standardized.T @ (1 / (1 + np.exp(margins)))) / len(margins)
            + penalty * weights
        )
        assert abs(loss - specification["objective"]) < 2e-10
        assert np.max(np.abs(gradient)) < 1e-6
        training_checks[name] = {
            "objective": float(loss),
            "maximum_gradient": float(np.max(np.abs(gradient))),
        }
    largest_score_error, largest_feature_error = 0.0, 0.0
    all_metrics = defaultdict(list)
    for case in cases:
        frequency = Counter(words(case["query"]))
        query_vector = np.zeros(len(vocabulary))
        query_cosine = np.zeros(len(vocabulary))
        for word, count in frequency.items():
            if word in mapping:
                col = mapping[word]
                query_vector[col] = 1
                query_cosine[col] = (1 + math.log(count)) * cosine_idf[col]
        query_cosine /= np.linalg.norm(query_cosine) or 1
        scores, cosine_scores = bm25 @ query_vector, tfidf @ query_cosine
        selected = np.flatnonzero(scores > 0)
        ordered = sorted(selected, key=lambda i: (-scores[i], ids[i]))[:40]
        assert [str(ids[i]) for i in ordered] == case["rankings"]["bm25"], case["id"]
        selected_cosine = np.flatnonzero(cosine_scores > 0)
        cosine_order = sorted(
            selected_cosine, key=lambda i: (-cosine_scores[i], ids[i])
        )[:40]
        assert [str(ids[i]) for i in cosine_order] == case["rankings"]["tfidf"], case[
            "id"
        ]
        independently_ranked = {
            "bm25": [str(ids[i]) for i in ordered],
            "tfidf": [str(ids[i]) for i in cosine_order],
        }
        independent_vectors = []
        for stored, number in zip(case["candidates"], ordered, strict=True):
            vector = features(
                case["query"],
                documents[number],
                float(scores[number]),
                float(cosine_scores[number]),
                idfs,
            )
            error = max(
                abs(a - b) for a, b in zip(vector, stored["features"], strict=True)
            )
            largest_feature_error = max(largest_feature_error, error)
            assert error < 2e-10, (case["id"], stored["id"], error)
            independent_vectors.append(vector)
        for name, specification in model["models"].items():
            calculated = (
                (np.asarray(independent_vectors) - np.asarray(specification["mean"]))
                / np.asarray(specification["scale"])
                @ np.asarray(specification["weights"])
            )
            order = sorted(
                range(len(ordered)), key=lambda i: (-calculated[i], ids[ordered[i]])
            )
            independently_ranked[name] = [str(ids[ordered[i]]) for i in order]
            assert independently_ranked[name] == case["rankings"][name], (
                case["id"],
                name,
            )
        for name, ranking in independently_ranked.items():
            result = metrics(ranking, case["expected_id"])
            assert result == case["metrics"][name], (case["id"], name)
            all_metrics[name].append(result)
    for name, results in all_metrics.items():
        for key, expected in report["metrics"][name].items():
            actual = sum(r[key] for r in results) / len(results)
            largest_score_error = max(largest_score_error, abs(actual - expected))
            assert abs(actual - expected) < 1e-12
    for interval in report["paired_cluster_intervals"]:
        by_title = defaultdict(list)
        for case in cases:
            by_title[case["title"]].append(
                case["metrics"][interval["method"]]["mrr10"]
                - case["metrics"][interval["baseline"]]["mrr10"]
            )
        assert len(by_title) == 48 and all(
            len(values) == 20 for values in by_title.values()
        )
        cluster_means = np.array(
            [np.mean(values) for _, values in sorted(by_title.items())]
        )
        draws = np.random.default_rng(20261129).integers(0, 48, size=(2000, 48))
        percentiles = np.quantile(cluster_means[draws].mean(axis=1), [0.025, 0.975])
        assert np.max(np.abs(percentiles - interval["percentile95"])) < 1e-12
        assert abs(cluster_means.mean() - interval["estimate"]) < 1e-12
    output = {
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "passed": True,
        "independence": "No application imports; publisher-source reconstruction and independent SciPy CSR scores for every document/query, separate positional feature scanning and NumPy model multiplication.",
        "publisher_passages_verified": len(documents),
        "selected_query_answer_spans_verified": len(queries),
        "exact_selection_reconstructed": True,
        "train_only_scaling_and_objective": training_checks,
        "training_pairs_reconstructed": len(pairs),
        "article_cluster_intervals_reconciled": len(report["paired_cluster_intervals"]),
        "heldout_queries": len(cases),
        "ranking_methods": 4,
        "full_corpus_candidates_per_query": len(documents),
        "largest_feature_error": largest_feature_error,
        "largest_aggregate_metric_error": largest_score_error,
        "limits": "Known-parent labels remain incomplete relevance judgments; this verifies implementation/evidence, not domain usefulness or official SQuAD answer accuracy.",
        "source_sha256": EXPECTED_SOURCES,
        "artifact_sha256": {
            name: sha(
                (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
                if name.endswith(".json")
                else (ROOT / name).read_bytes()
            )
            for name in [
                "corpus/manifest.json",
                "artifacts/ranker.json",
                "artifacts/evaluation.json",
                "artifacts/heldout.jsonl.gz",
            ]
        },
    }
    (ROOT / "evidence").mkdir(exist_ok=True)
    (ROOT / "evidence/independent-reconciliation.json").write_text(
        json.dumps(output, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
