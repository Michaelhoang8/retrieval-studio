"""Fit pairwise ranking only on train questions; freeze choices before held-out evaluation."""

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
import json
import platform
import sys
import time

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from study.io import ROOT, canonical, digest, load_rows, write_json, write_rows
from study.retrieval import CANDIDATES, FEATURES, FEATURE_VERSION, Index, model_score
from study.metrics import query_metrics, summarize


def objective(weights, differences, regularization):
    margins = differences @ weights
    loss = (
        np.logaddexp(0, -margins).mean() + regularization * np.dot(weights, weights) / 2
    )
    gradient = (
        -(differences.T @ expit(-margins)) / len(margins) + regularization * weights
    )
    return float(loss), gradient


def fit(features, pairs, regularization, active):
    mean = features.mean(axis=0)
    scale = features.std(axis=0)
    scale[scale < 1e-12] = 1
    differences = pairs / scale
    differences[:, [i for i in range(len(FEATURES)) if i not in active]] = 0
    result = minimize(
        objective,
        np.zeros(len(FEATURES)),
        args=(differences, regularization),
        jac=True,
        method="L-BFGS-B",
        options={"ftol": 1e-12, "gtol": 1e-8, "maxiter": 500},
    )
    if not result.success or not np.all(np.isfinite(result.x)):
        raise ValueError("Optimizer did not converge: " + result.message)
    return {
        "feature_version": FEATURE_VERSION,
        "features": FEATURES,
        "mean": mean.tolist(),
        "scale": scale.tolist(),
        "weights": result.x.tolist(),
        "regularization": regularization,
        "active_features": [FEATURES[i] for i in active],
        "iterations": int(result.nit),
        "objective": float(result.fun),
        "maximum_gradient": float(np.max(np.abs(result.jac))),
    }


def ranking(case, model=None, algorithm="bm25"):
    if algorithm == "tfidf":
        return case["tfidf"]
    if model is None:
        return [row["id"] for row in case["candidates"]]
    ranked = sorted(
        case["candidates"],
        key=lambda row: (-model_score(row["features"], model)[0], row["id"]),
    )
    return [row["id"] for row in ranked]


def evaluate(cases, model=None, algorithm="bm25"):
    return summarize(
        [
            query_metrics(ranking(case, model, algorithm), case["expected_id"])
            for case in cases
        ]
    )


def paired_article_interval(rows, method, baseline="bm25", repeats=2000):
    clusters = defaultdict(list)
    for row in rows:
        clusters[row["title"]].append(
            row["metrics"][method]["mrr10"] - row["metrics"][baseline]["mrr10"]
        )
    # Every held-out title has twenty questions. Cluster resampling keeps related questions together.
    values = np.array([np.mean(values) for _, values in sorted(clusters.items())])
    random = np.random.default_rng(20261129)
    means = values[random.integers(0, len(values), size=(repeats, len(values)))].mean(
        axis=1
    )
    return {
        "metric": "paired MRR@10 difference",
        "method": method,
        "baseline": baseline,
        "estimate": float(values.mean()),
        "percentile95": np.quantile(means, [0.025, 0.975]).tolist(),
        "article_clusters": len(values),
        "resamples": repeats,
        "seed": 20261129,
        "scope": "Conditional on fixed trained models, selected queries and known-parent labels; not training or population uncertainty.",
    }


def main():
    manifest = json.loads((ROOT / "corpus/manifest.json").read_text(encoding="utf-8"))
    passages = load_rows(
        ROOT / manifest["files"]["passages"]["file"],
        manifest["files"]["passages"]["logical_sha256"],
    )
    queries = load_rows(
        ROOT / manifest["files"]["queries"]["file"],
        manifest["files"]["queries"]["logical_sha256"],
    )
    start = time.perf_counter()
    index = Index(passages)
    print(
        f"Indexed {len(passages):,} passages / {len(index.df):,} searchable terms",
        flush=True,
    )
    cases, training_features, training_pairs = [], [], []
    source_files = [
        "study/io.py",
        "study/retrieval.py",
        "study/metrics.py",
        "scripts/prepare_corpus.py",
        "scripts/train_ranker.py",
    ]
    source_hashes = {
        name: digest((ROOT / name).read_bytes().replace(b"\r\n", b"\n"))
        for name in source_files
    }
    # Materialize train+tuning features first; do not inspect held-out outcomes during selection.
    for split in ("train", "tuning", "heldout"):
        if split == "heldout":
            break
        for query in [q for q in queries if q["split"] == split]:
            candidates = index.candidates(query["query"])
            rows = [
                {
                    "id": passages[number]["id"],
                    "features": index.feature_vector(query["query"], number, score),
                }
                for number, score in candidates
            ]
            cases.append(
                {
                    "id": query["id"],
                    "title": query["title"],
                    "split": split,
                    "expected_id": query["document_id"],
                    "candidates": rows,
                    "tfidf": [
                        passages[n]["id"]
                        for n, _ in index.candidates(query["query"], algorithm="tfidf")
                    ],
                }
            )
            if split == "train":
                positive = index.feature_vector(
                    query["query"], index.by_id[query["document_id"]]
                )
                negatives = [
                    row["features"] for row in rows if row["id"] != query["document_id"]
                ][:5]
                training_features.extend([positive, *negatives])
                training_pairs.extend(
                    [
                        [p - n for p, n in zip(positive, negative)]
                        for negative in negatives
                    ]
                )
        print(f"Prepared {split} questions", flush=True)
    features, pairs = np.array(training_features), np.array(training_pairs)
    tune = [case for case in cases if case["split"] == "tuning"]
    candidates = []
    models = {}
    for family, active in [
        ("reranker", list(range(len(FEATURES)))),
        ("without_position", [0, 1, 2, 3, 4, 7]),
    ]:
        family_candidates = []
        for penalty in (0.001, 0.01, 0.1, 1.0):
            model = fit(features, pairs, penalty, active)
            metrics = evaluate(tune, model)
            family_candidates.append((model, metrics))
            candidates.append(
                {
                    "family": family,
                    "regularization": penalty,
                    "tuning": metrics,
                    "objective": model["objective"],
                    "iterations": model["iterations"],
                }
            )
        # Ties prefer stronger regularization. This rule is fixed before seeing held-out questions.
        chosen = max(
            family_candidates,
            key=lambda pair: (pair[1]["mrr10"], pair[0]["regularization"]),
        )
        models[family] = chosen[0]
    baseline_tune = {"bm25": evaluate(tune), "tfidf": evaluate(tune, algorithm="tfidf")}
    default = (
        "reranker"
        if evaluate(tune, models["reranker"])["mrr10"] > baseline_tune["bm25"]["mrr10"]
        else "bm25"
    )
    model_artifact = {
        "schema": "retrieval-studio/ranker-v1",
        "candidate_count": CANDIDATES,
        "feature_version": FEATURE_VERSION,
        "models": models,
        "default": default,
        "corpus_manifest_sha256": digest(
            (ROOT / "corpus/manifest.json").read_bytes().replace(b"\r\n", b"\n")
        ),
        "source_sha256": manifest["source_sha256"],
        "training_source_sha256_lf": source_hashes,
        "training_pairs": len(pairs),
        "training_feature_rows": len(features),
        "selection": {
            "metric": "tuning MRR@10",
            "candidates": candidates,
            "baseline": baseline_tune,
        },
        "training_contract": "Five top BM25 non-parent negatives per training query; known parent added even if candidate retrieval misses. Parent-only labels are incomplete, so other relevant passages may be false negatives. No answer spans used as features. Train-only mean/scale; pairwise logistic plus L2, no intercept.",
    }
    # Freeze the model before held-out feature extraction and metrics.
    write_json(ROOT / "artifacts/ranker.json", model_artifact)
    model_hash = digest(canonical(model_artifact))
    print(f"Frozen default={default}; {len(pairs):,} train pairs", flush=True)
    heldout = []
    for query in [q for q in queries if q["split"] == "heldout"]:
        started = time.perf_counter()
        candidates = index.candidates(query["query"])
        rows = [
            {
                "id": passages[number]["id"],
                "features": index.feature_vector(query["query"], number, score),
            }
            for number, score in candidates
        ]
        case = {
            "id": query["id"],
            "title": query["title"],
            "query": query["query"],
            "expected_id": query["document_id"],
            "candidates": rows,
            "tfidf": [
                passages[n]["id"]
                for n, _ in index.candidates(query["query"], algorithm="tfidf")
            ],
        }
        rankings = {
            "bm25": ranking(case),
            "tfidf": ranking(case, algorithm="tfidf"),
            **{name: ranking(case, model) for name, model in models.items()},
        }
        case["metrics"] = {
            name: query_metrics(ids, case["expected_id"])
            for name, ids in rankings.items()
        }
        case["rankings"] = rankings
        case["measured_total_ms"] = (time.perf_counter() - started) * 1000
        case["failure_stage"] = (
            "candidate_miss"
            if not case["metrics"]["bm25"]["candidate_hit"]
            else (
                "ranked_first" if case["metrics"][default]["hit1"] else "ranking_miss"
            )
        )
        heldout.append(case)
    summary = {
        name: summarize([row["metrics"][name] for row in heldout])
        for name in ("bm25", "tfidf", *models)
    }
    report = {
        "schema": "retrieval-studio/evaluation-v1",
        "measured_at": datetime.now(timezone.utc).isoformat(),
        "model_canonical_sha256": model_hash,
        "corpus_manifest_sha256": model_artifact["corpus_manifest_sha256"],
        "heldout_queries": len(heldout),
        "heldout_articles": len({row["title"] for row in heldout}),
        "candidate_count": CANDIDATES,
        "default_selected_on_tuning": default,
        "metrics": summary,
        "paired_cluster_intervals": [
            paired_article_interval(heldout, name) for name in models
        ],
        "cases": write_rows(ROOT / "artifacts/heldout.jsonl.gz", heldout),
        "vocabulary": len(index.df),
        "passages": len(passages),
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "numpy": np.__version__,
        },
        "build_train_evaluate_seconds": time.perf_counter() - start,
        "limits": [
            "Adapted known-parent retrieval task, not official SQuAD answer EM/F1.",
            "Other returned passages are unjudged, not automatically irrelevant.",
            "No neural embedding, generated answer, online A/B test or production latency claim.",
            "Per-query timing includes both baselines, all rerankers and evaluation bookkeeping on a warm local index.",
        ],
    }
    write_json(ROOT / "artifacts/evaluation.json", report)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
