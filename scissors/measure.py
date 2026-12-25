"""Try every cut on 960 questions nobody tuned anything on. python -m scissors.measure

Writes results.json, and examples.json with what a reader would actually see for a few of them.
"""

import gzip
import json
from bisect import bisect_right
from pathlib import Path

from scissors.cut import Library, Search, found, read

HERE = Path(__file__).resolve().parent
CORPUS = HERE.parent / "corpus"
BUDGETS = (100, 200, 400, 800, 1600, 3200)
CUTS = (
    ("One sentence", "sentences", 1),
    ("Two sentences", "sentences", 2),
    ("Five sentences", "sentences", 5),
    ("A paragraph", "paragraphs", 1),
    ("Two paragraphs", "paragraphs", 2),
    ("Four paragraphs", "paragraphs", 4),
    ("Eight paragraphs", "paragraphs", 8),
    ("The whole article", "articles", 1),
)
SHOWN = 1600  # words of each example kept for the page
EXAMPLES = (
    'What is the name of the first Doctor Who serial?',
    'Which university did Tesla audit in 1880?',
    'How wide is the Rhine in Germany between Emmrich and Cleves?',
    'What company owned NBC in the 1930s?',
    'Hutchinson Hall was designed to look like what Oxford hall?',
    'What workshop helped with the creation of the Doctor Who theme?',
    'Where is the Congress Hall located?',
    'What website are teachers using to sell their lesson plans?',
    "The Amazon rainforest makes up what amount of Earth's rainforests?",
    'What dynasty came after the Yuan?',
)


def rows(name):
    with gzip.open(CORPUS / name, "rt", encoding="utf-8") as file:
        return [json.loads(line) for line in file]


def shelves():
    library = Library(rows("passages.jsonl.gz"))
    questions = [q for q in rows("queries.jsonl.gz") if q["split"] == "heldout"]
    answers = [[library.answer(q["document_id"], a["answer_start"], a["text"]) for a in q["answers"]] for q in questions]
    return library, questions, answers


def share(hits):
    return round(100 * sum(hits) / len(hits), 1)


def main():
    library, questions, answers = shelves()
    cuts, trick, seen = [], [], {}
    chosen = [i for wanted in EXAMPLES for i, q in enumerate(questions) if q["query"] == wanted]
    for name, unit, size in CUTS:
        pieces = library.pieces(unit, size)
        search = Search(library, pieces)
        orders = [search.rank(q["query"]) for q in questions]
        cuts.append(
            {
                "name": name,
                "pieces": len(pieces),
                "words": round(sum(b - a for a, b in pieces) / len(pieces)),
                "found": [share([found(read(o, pieces, b), a) for o, a in zip(orders, answers, strict=True)]) for b in BUDGETS],
            }
        )
        for i in chosen:
            seen.setdefault(i, []).append(read(orders[i], pieces, SHOWN))
        if size == 1 and unit == "sentences":
            # The popular trick: search by sentence, then hand over the paragraph it came from.
            marks = library.paragraphs
            around = [(marks[k], marks[k + 1]) for k in (bisect_right(marks, a) - 1 for a, _ in pieces)]
            trick = [share([found(read(o, around, b), a) for o, a in zip(orders, answers, strict=True)]) for b in BUDGETS]
        print(cuts[-1], flush=True)
    # The same five sentences, but starting a new piece every two, so neighbours share three.
    pieces = library.pieces("sentences", 5, 2)
    search = Search(library, pieces)
    orders = [search.rank(q["query"]) for q in questions]
    overlap = [share([found(read(o, pieces, b), a) for o, a in zip(orders, answers, strict=True)]) for b in BUDGETS]
    result = {"questions": len(questions), "passages": len(library.paragraphs) - 1, "articles": len(library.articles) - 1, "budgets": BUDGETS, "cuts": cuts, "trick": trick, "overlap": overlap}
    save("results.json", result)

    # Keep each stretch of words once, however many cuts it turns up in.
    needed = sorted({w for i in chosen for stretches in seen[i] for a, b in stretches for w in range(a, b)})
    place, text = {}, []
    for w in needed:
        place[w] = len(text)
        text.append(library.words[w])
    examples = []
    for i in chosen:
        spots = [(a, b) for a, b in answers[i]]
        examples.append(
            {
                "question": questions[i]["query"],
                "article": questions[i]["title"].replace("_", " "),
                "answer": min((x["text"] for x in questions[i]["answers"]), key=len),
                "cuts": [[[place[a], b - a, *next(([x - a, y - a] for x, y in spots if x >= a and y <= b), [])] for a, b in stretches] for stretches in seen[i]],
            }
        )
    save("examples.json", {"words": " ".join(text), "examples": examples})


def save(name, value):
    (HERE / name).write_text(json.dumps(value, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
