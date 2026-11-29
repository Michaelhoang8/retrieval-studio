"""Bounded positional lexical retrieval with auditable feature contributions."""

from collections import Counter, defaultdict
import heapq
import math
import re

TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
STOP = frozenset(
    "a an and are as at be been being but by can could did do does for from had has have he her hers him his how i if in into is it its may might more most no not of on or our ours she should so than that the their them then there these they this those to was we were what when where which who why will with would you your".split()
)
FEATURES = [
    "bm25",
    "tfidf_cosine",
    "idf_coverage",
    "term_coverage",
    "title_coverage",
    "ordered_bigram_coverage",
    "compact_match_window",
    "inverse_log_length",
]
FEATURE_VERSION = "lexical-positional-v1"
CANDIDATES = 40


def tokenize(text):
    return [
        (m.group().casefold(), m.start(), m.end())
        for m in TOKEN.finditer(text)
        if m.group().casefold() not in STOP
    ]


def validate_query(query):
    if not isinstance(query, str) or not 1 <= len(query.strip()) <= 500:
        raise ValueError("Query must contain 1–500 characters")
    query.encode("utf-8")
    terms = tokenize(query)
    if len(terms) > 64:
        raise ValueError("Query contains more than 64 searchable terms")
    return terms


class Index:
    """Immutable after construction; each request owns all mutable scoring state."""

    def __init__(self, passages):
        if not 1 <= len(passages) <= 25_000:
            raise ValueError("Expected 1–25,000 passages")
        self.passages = passages
        self.by_id = {doc["id"]: i for i, doc in enumerate(passages)}
        if len(self.by_id) != len(passages):
            raise ValueError("Duplicate passage ID")
        self.postings = defaultdict(list)
        self.counts, self.positions, self.bigrams, self.titles = [], [], [], []
        self.lengths, self.norms = [], []
        self.size = len(passages)
        for number, passage in enumerate(passages):
            if not isinstance(passage["text"], str) or len(passage["text"]) > 30_000:
                raise ValueError("Passage exceeds its character bound")
            words = [word for word, _, _ in tokenize(passage["text"])]
            counts = Counter(words)
            positions = defaultdict(list)
            for offset, word in enumerate(words):
                positions[word].append(offset)
            self.positions.append(dict(positions))
            self.counts.append(counts)
            self.bigrams.append(set(zip(words, words[1:])))
            self.titles.append(
                set(word for word, _, _ in tokenize(passage["title"].replace("_", " ")))
            )
            self.lengths.append(len(words))
            for term, count in counts.items():
                self.postings[term].append((number, count))
        self.average_length = sum(self.lengths) / self.size or 1
        self.df = {term: len(posting) for term, posting in self.postings.items()}
        self.idf = {
            term: math.log1p((self.size - df + 0.5) / (df + 0.5))
            for term, df in self.df.items()
        }
        self.cosine_idf = {
            term: math.log((1 + self.size) / (1 + df)) + 1
            for term, df in self.df.items()
        }
        for count in self.counts:
            self.norms.append(
                math.sqrt(
                    sum(
                        ((1 + math.log(tf)) * self.cosine_idf[t]) ** 2
                        for t, tf in count.items()
                    )
                )
                or 1
            )

    def candidates(self, query, count=CANDIDATES, algorithm="bm25"):
        if type(count) is not int or not 1 <= count <= 100:
            raise ValueError("Candidate count must be 1–100")
        if not isinstance(algorithm, str) or algorithm not in {"bm25", "tfidf"}:
            raise ValueError("Unknown candidate algorithm")
        words = [word for word, _, _ in validate_query(query)]
        frequency = Counter(words)
        scores = defaultdict(float)
        if algorithm == "bm25":
            for term in sorted(frequency):
                for number, tf in self.postings.get(term, ()):
                    denominator = tf + 1.5 * (
                        0.25 + 0.75 * self.lengths[number] / self.average_length
                    )
                    scores[number] += self.idf[term] * tf * 2.5 / denominator
        else:
            vector = {
                term: (1 + math.log(tf)) * self.cosine_idf[term]
                for term, tf in frequency.items()
                if term in self.cosine_idf
            }
            norm = math.sqrt(sum(x * x for x in vector.values())) or 1
            for term, weight in sorted(vector.items()):
                for number, tf in self.postings[term]:
                    scores[number] += (
                        weight
                        / norm
                        * (1 + math.log(tf))
                        * self.cosine_idf[term]
                        / self.norms[number]
                    )
        return heapq.nsmallest(
            count,
            scores.items(),
            key=lambda pair: (-pair[1], self.passages[pair[0]]["id"]),
        )

    def feature_vector(self, query, number, bm25=None):
        words = [word for word, _, _ in validate_query(query)]
        query_counts = Counter(words)
        unique = set(words)
        count = self.counts[number]
        matched = unique & count.keys()
        known = unique & self.idf.keys()
        if bm25 is None:
            bm25 = sum(
                self.idf[t]
                * count[t]
                * 2.5
                / (
                    count[t]
                    + 1.5 * (0.25 + 0.75 * self.lengths[number] / self.average_length)
                )
                for t in sorted(matched)
            )
        qvector = {
            t: (1 + math.log(tf)) * self.cosine_idf[t]
            for t, tf in query_counts.items()
            if t in self.cosine_idf
        }
        qnorm = math.sqrt(sum(x * x for x in qvector.values())) or 1
        cosine = sum(
            qvector[t]
            / qnorm
            * (1 + math.log(count[t]))
            * self.cosine_idf[t]
            / self.norms[number]
            for t in sorted(matched)
        )
        coverage = sum(self.idf[t] for t in sorted(matched)) / (
            sum(self.idf[t] for t in sorted(known)) or 1
        )
        pairs = set(zip(words, words[1:]))
        compactness = 0.0
        if matched:
            occurrences = sorted(
                (position, term)
                for term in matched
                for position in self.positions[number][term]
            )
            seen = Counter()
            left, found, minimum = 0, 0, math.inf
            for position, term in occurrences:
                seen[term] += 1
                if seen[term] == 1:
                    found += 1
                while found == len(matched):
                    minimum = min(minimum, position - occurrences[left][0] + 1)
                    first = occurrences[left][1]
                    seen[first] -= 1
                    found -= seen[first] == 0
                    left += 1
            compactness = len(matched) / minimum
        return [
            bm25,
            cosine,
            coverage,
            len(matched) / (len(unique) or 1),
            len(unique & self.titles[number]) / (len(unique) or 1),
            len(pairs & self.bigrams[number]) / (len(pairs) or 1),
            compactness,
            1 / math.log(2 + self.lengths[number]),
        ]

    def explain_terms(self, query, number):
        result = []
        for term in sorted(set(t for t, _, _ in validate_query(query))):
            tf = self.counts[number][term]
            if tf:
                value = (
                    self.idf[term]
                    * tf
                    * 2.5
                    / (
                        tf
                        + 1.5
                        * (0.25 + 0.75 * self.lengths[number] / self.average_length)
                    )
                )
                result.append(
                    {
                        "term": term,
                        "term_frequency": tf,
                        "document_frequency": self.df[term],
                        "idf": self.idf[term],
                        "bm25_contribution": value,
                    }
                )
        return sorted(result, key=lambda row: (-row["bm25_contribution"], row["term"]))

    def highlights(self, query, number):
        words = set(word for word, _, _ in validate_query(query))
        return [
            {"start": start, "end": end, "term": word}
            for word, start, end in tokenize(self.passages[number]["text"])
            if word in words
        ]


def model_score(vector, model):
    if len(vector) != len(FEATURES):
        raise ValueError("Wrong feature dimension")
    contributions = [
        (value - mean) / scale * weight
        for value, mean, scale, weight in zip(
            vector, model["mean"], model["scale"], model["weights"], strict=True
        )
    ]
    return sum(contributions), contributions


def rerank(index, query, candidates, model):
    ranked = []
    for number, bm25 in candidates:
        features = index.feature_vector(query, number, bm25)
        score, contributions = model_score(features, model)
        ranked.append(
            {
                "number": number,
                "score": score,
                "features": features,
                "contributions": contributions,
                "bm25": bm25,
            }
        )
    return sorted(
        ranked, key=lambda row: (-row["score"], index.passages[row["number"]]["id"])
    )
