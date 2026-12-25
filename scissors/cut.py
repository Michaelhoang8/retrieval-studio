"""Cut Wikipedia into pieces, search them, and see whether what comes back holds the answer.

A piece is a run of words inside one article. Reading stops when the word budget is used up,
even if that's halfway through a piece.
"""

import re
from bisect import bisect_right

import numpy as np
from scipy.sparse import csr_matrix

WORD = re.compile(r"[a-z0-9]+")
# A sentence ends at . ! or ? before a space and a capital, a digit or an opening mark.
STOP = re.compile(r"(?<=[.!?])[\"'\)\]”’]*\s+(?=[\"'\(\[“‘]?[A-Z0-9])")
SHORT = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|St|Jr|Sr|vs|No|Prof|Gen|Col|Lt|Sgt|Rev|Hon|Inc|Ltd|Co|c|ca|etc|e\.g|i\.e|U\.S|[A-Z])\.)[\"'\)\]”’]*$")


def sentences(text):
    """Where each sentence starts and ends, in characters."""
    out, start = [], 0
    for gap in STOP.finditer(text):
        if SHORT.search(text[start : gap.end()].rstrip()):
            continue
        out.append((start, gap.end()))
        start = gap.end()
    out.append((start, len(text)))
    return out


class Library:
    """Every article as one long list of words, remembering where sentences and paragraphs start."""

    def __init__(self, passages):
        rows = sorted(passages, key=lambda p: (p["source"], p["article_ordinal"], p["paragraph_ordinal"]))
        self.words, self.articles, self.paragraphs, self.sentences, self.where = [], [0], [0], [0], {}
        last = None
        for row in rows:
            key = (row["source"], row["article_ordinal"])
            if last is not None and key != last:
                self.articles.append(len(self.words))
            last = key
            text, first = row["text"], len(self.words)
            spots = [m.span() for m in re.finditer(r"\S+", text)]
            self.where[row["id"]] = (first, [a for a, _ in spots])
            starts = [a for a, _ in spots]
            for a, b in sentences(text):
                end = first + bisect_right(starts, b - 1)
                if end > self.sentences[-1]:
                    self.sentences.append(end)
            self.words.extend(text[a:b] for a, b in spots)
            self.paragraphs.append(len(self.words))
        self.articles.append(len(self.words))

    def answer(self, passage, start, text):
        """The words an answer covers."""
        first, starts = self.where[passage]
        return first + bisect_right(starts, start) - 1, first + bisect_right(starts, start + len(text) - 1)

    def pieces(self, unit, size, step=None):
        """Cut every article into runs of whole sentences or paragraphs."""
        marks = getattr(self, unit)
        if unit == "articles":
            return list(zip(marks[:-1], marks[1:], strict=True))
        out, edges = [], np.array(marks)
        for a, b in zip(self.articles[:-1], self.articles[1:], strict=True):
            own = edges[np.searchsorted(edges, a) : np.searchsorted(edges, b) + 1]
            for i in range(0, len(own) - 1, step or size):
                out.append((int(own[i]), int(own[min(i + size, len(own) - 1)])))
                if i + size >= len(own) - 1:
                    break
        return out


class Search:
    """BM25: rare words count for more, and long pieces have to earn it."""

    def __init__(self, library, pieces, k1=1.2, b=0.75):
        self.terms, rows, cols, counts, sizes = {}, [], [], [], []
        lower = [WORD.findall(w.lower()) for w in library.words]
        for n, (start, end) in enumerate(pieces):
            seen, total = {}, 0
            for word in lower[start:end]:
                for term in word:
                    seen[term] = seen.get(term, 0) + 1
                    total += 1
            sizes.append(total)
            for term, count in seen.items():
                rows.append(self.terms.setdefault(term, len(self.terms)))
                cols.append(n)
                counts.append(count)
        rows, cols, counts = np.array(rows), np.array(cols), np.array(counts, float)
        sizes = np.array(sizes, float)
        spread = np.bincount(rows, minlength=len(self.terms))
        rare = np.log(1 + (len(pieces) - spread + 0.5) / (spread + 0.5))
        weight = rare[rows] * counts * (k1 + 1) / (counts + k1 * (1 - b + b * sizes[cols] / sizes.mean()))
        self.table = csr_matrix((weight, (rows, cols)), shape=(len(self.terms), len(pieces)))

    def rank(self, question, most=120):
        """The best pieces first. Ties go to the earlier piece."""
        found = [self.terms[t] for t in set(WORD.findall(question.lower())) if t in self.terms]
        score = np.asarray(self.table[found].sum(0)).ravel() if found else np.zeros(self.table.shape[1])
        most = min(most, len(score))
        top = np.argpartition(-score, most - 1)[:most]
        return top[np.lexsort((top, -score[top]))]


def read(order, pieces, budget):
    """The stretches of words actually read before the budget runs out."""
    out, left, seen = [], budget, set()
    for n in order:
        start, end = pieces[n]
        if (start, end) in seen:
            continue
        seen.add((start, end))
        end = min(end, start + left)
        out.append((start, end))
        left -= end - start
        if left <= 0:
            break
    return out


def found(stretches, answers):
    return any(a >= start and b <= end for a, b in answers for start, end in stretches)
