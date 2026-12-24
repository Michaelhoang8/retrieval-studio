"""Independently verify actual browser downloads; no application-module imports."""

from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import math
from pathlib import Path

from verify_independent import features, words, EXPECTED_SOURCES

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    downloaded = load("evidence/browser-results.json")
    citation = load("evidence/browser-citation.json")
    evaluation = load("evidence/browser-evaluation.json")
    assert evaluation == load("artifacts/evaluation.json")
    model = load("artifacts/ranker.json")["models"][downloaded["algorithm"]]
    documents = [
        json.loads(line)
        for line in gzip.decompress(
            (ROOT / "corpus/passages.jsonl.gz").read_bytes()
        ).splitlines()
    ]
    sources = {}
    for name, digest in EXPECTED_SOURCES.items():
        raw = gzip.decompress((ROOT / "corpus/source" / (name + ".gz")).read_bytes())
        assert sha(raw) == digest
        sources[name] = json.loads(raw)
    counts = [Counter(words(document["text"])) for document in documents]
    df = Counter(term for count in counts for term in count)
    n = len(documents)
    lengths = [sum(count.values()) for count in counts]
    average = sum(lengths) / n
    idf = {
        term: math.log1p((n - frequency + 0.5) / (frequency + 0.5))
        for term, frequency in df.items()
    }
    cosine_idf = {
        term: 1 + math.log((1 + n) / (1 + frequency)) for term, frequency in df.items()
    }
    query_counts = Counter(words(downloaded["query"]))
    query_weights = {
        term: (1 + math.log(frequency)) * cosine_idf[term]
        for term, frequency in query_counts.items()
        if term in df
    }
    query_norm = math.sqrt(sum(value * value for value in query_weights.values())) or 1
    scores, cosines = [], []
    for count, length in zip(counts, lengths, strict=True):
        scores.append(
            sum(
                idf[t]
                * count[t]
                * 2.5
                / (count[t] + 1.5 * (0.25 + 0.75 * length / average))
                for t in sorted(query_counts)
                if t in count
            )
        )
        norm = (
            math.sqrt(
                sum(
                    ((1 + math.log(frequency)) * cosine_idf[t]) ** 2
                    for t, frequency in count.items()
                )
            )
            or 1
        )
        cosines.append(
            sum(
                value * (1 + math.log(count[t])) * cosine_idf[t]
                for t, value in query_weights.items()
                if t in count
            )
            / (query_norm * norm)
        )
    candidates = sorted(
        (i for i, score in enumerate(scores) if score > 0),
        key=lambda i: (-scores[i], documents[i]["id"]),
    )[:40]
    computed = []
    for i in candidates:
        vector = features(downloaded["query"], documents[i], scores[i], cosines[i], idf)
        contributions = [
            (value - mean) / scale * weight
            for value, mean, scale, weight in zip(
                vector, model["mean"], model["scale"], model["weights"], strict=True
            )
        ]
        computed.append(
            (
                sum(contributions),
                documents[i]["id"],
                vector,
                contributions,
                documents[i],
            )
        )
    computed.sort(key=lambda item: (-item[0], item[1]))
    maximum_error = 0.0
    assert downloaded["candidate_count"] == len(candidates)
    assert [item["id"] for item in downloaded["results"]] == [
        row[1] for row in computed[: len(downloaded["results"])]
    ]
    for rank, (actual, expected) in enumerate(zip(downloaded["results"], computed), 1):
        score, identifier, vector, contributions, document = expected
        assert actual["rank"] == rank and actual["text"] == document["text"]
        differences = [abs(score - actual["score"])] + [
            abs(a - b) for a, b in zip(vector, actual["features"].values(), strict=True)
        ]
        differences += [
            abs(a - b)
            for a, b in zip(
                contributions, actual["model_contributions"].values(), strict=True
            )
        ]
        maximum_error = max(maximum_error, *differences)
        assert max(differences) < 2e-10
        source = actual["citation"]
        paragraph = sources[source["source"]]["data"][source["article_ordinal"]][
            "paragraphs"
        ][source["paragraph_ordinal"]]
        assert paragraph["context"] == actual["text"]
        assert source["source_sha256"] == EXPECTED_SOURCES[source["source"]]
        assert source["text_sha256"] == sha(actual["text"].encode())
        for highlight in actual["highlights"]:
            assert (
                actual["text"][highlight["start"] : highlight["end"]].casefold()
                == highlight["term"]
            )
    assert citation == {
        **downloaded["results"][0]["citation"],
        "text": downloaded["results"][0]["text"],
    }
    names = [
        "evidence/browser-citation.json",
        "evidence/browser-results.json",
        "evidence/browser-evaluation.json",
    ]
    report = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "passed": True,
        "method": "Independent full-corpus lexical scores and model multiplication; no application imports. Actual browser downloads reconciled against original publisher bytes and retained evaluation.",
        "query": downloaded["query"],
        "corpus_passages_scored": n,
        "candidate_count": len(candidates),
        "returned_rankings_and_citations_verified": len(downloaded["results"]),
        "maximum_score_feature_contribution_difference": maximum_error,
        "evaluation_exactly_matches_retained_artifact": True,
        "files": [
            {
                "path": name,
                "bytes": (ROOT / name).stat().st_size,
                "sha256": sha((ROOT / name).read_bytes()),
            }
            for name in names
        ],
        "limits": "Verifies downloaded content. Browser click/save observations are recorded separately by the parent; timings are not reproduced.",
    }
    (ROOT / "evidence/browser-export-verification.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
