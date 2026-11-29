"""Validate exact SQuAD sources; retain passages and article-disjoint question splits."""

from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from study.io import ROOT, SOURCES, digest, source_document, write_json, write_rows

SALT = "retrieval-studio/squad-v1/article-split-2026-11-29"
CAPS = {"train": 12, "tuning": 8, "heldout": 20}


def normalized_question(text):
    return " ".join(text.casefold().split())


def build():
    passages, questions, bad_answers = [], [], []
    articles = {}
    question_ids = set()
    duplicate_context_splits = defaultdict(set)
    duplicate_question_splits = defaultdict(set)
    for filename in SOURCES:
        document = source_document(filename)
        if document["version"] != "1.1":
            raise ValueError("Unexpected source schema")
        for article_number, article in enumerate(document["data"]):
            title = article["title"]
            if title in articles:
                raise ValueError("Publisher title overlaps sources: " + title)
            # The official dev titles are held out. Training titles are split by hash.
            code = digest((SALT + "\0" + title).encode())
            split = (
                "heldout"
                if filename.startswith("dev-")
                else ("tuning" if int(code[:8], 16) % 5 == 0 else "train")
            )
            articles[title] = split
            for paragraph_number, paragraph in enumerate(article["paragraphs"]):
                text = paragraph["context"]
                text_hash = digest(text.encode("utf-8"))
                document_id = digest(
                    (title + "\0" + str(paragraph_number) + "\0" + text).encode()
                )[:24]
                passage = {
                    "id": document_id,
                    "title": title,
                    "text": text,
                    "text_sha256": text_hash,
                    "source": filename,
                    "article_ordinal": article_number,
                    "paragraph_ordinal": paragraph_number,
                    "article_split": split,
                }
                passages.append(passage)
                duplicate_context_splits[text_hash].add(split)
                for qa in paragraph["qas"]:
                    if qa["id"] in question_ids:
                        raise ValueError("Duplicate publisher question ID")
                    question_ids.add(qa["id"])
                    valid = all(
                        type(answer["answer_start"]) is int
                        and answer["answer_start"] >= 0
                        and text[
                            answer["answer_start"] : answer["answer_start"]
                            + len(answer["text"])
                        ]
                        == answer["text"]
                        for answer in qa["answers"]
                    )
                    if not valid or not qa["answers"]:
                        bad_answers.append(
                            {
                                "id": qa["id"],
                                "document_id": document_id,
                                "reason": "Publisher answer span does not match exact paragraph",
                            }
                        )
                        continue
                    key = normalized_question(qa["question"])
                    duplicate_question_splits[key].add(split)
                    questions.append(
                        {
                            "id": qa["id"],
                            "query": qa["question"],
                            "document_id": document_id,
                            "title": title,
                            "split": split,
                            "answers": qa["answers"],
                            "text_sha256": text_hash,
                            "source": filename,
                        }
                    )
    # Index all publisher passages, but never supervise across duplicate contexts/questions.
    excluded = Counter()
    by_article = defaultdict(list)
    for query in questions:
        if len(duplicate_context_splits[query["text_sha256"]]) > 1:
            excluded["context_shared_across_splits"] += 1
        elif len(duplicate_question_splits[normalized_question(query["query"])]) > 1:
            excluded["question_shared_across_splits"] += 1
        else:
            by_article[query["title"]].append(query)
    selected = []
    for title, group in sorted(by_article.items()):
        group.sort(key=lambda query: digest((SALT + "\0" + query["id"]).encode()))
        seen_questions = set()
        chosen = []
        for query in group:
            key = normalized_question(query["query"])
            if key not in seen_questions:
                chosen.append(query)
                seen_questions.add(key)
            if len(chosen) == CAPS[articles[title]]:
                break
        selected.extend(chosen)
    passages.sort(key=lambda row: row["id"])
    selected.sort(key=lambda row: (row["split"], row["title"], row["id"]))
    assert len({row["id"] for row in passages}) == len(passages)
    split_titles = {
        split: {q["title"] for q in selected if q["split"] == split} for split in CAPS
    }
    for left in CAPS:
        for right in CAPS:
            if left != right:
                assert not split_titles[left] & split_titles[right]
    record = {
        "schema": "retrieval-studio/corpus-v1",
        "split_salt": SALT,
        "source_sha256": SOURCES,
        "publisher_articles": len(articles),
        "publisher_passages": len(passages),
        "publisher_questions": len(question_ids),
        "answer_span_quarantine": bad_answers,
        "supervision_exclusions": dict(excluded),
        "per_article_question_caps": CAPS,
        "selected_queries": dict(Counter(q["split"] for q in selected)),
        "selected_articles": {
            split: len(titles) for split, titles in split_titles.items()
        },
        "files": {
            "passages": write_rows(ROOT / "corpus/passages.jsonl.gz", passages),
            "queries": write_rows(ROOT / "corpus/queries.jsonl.gz", selected),
        },
        "contract": [
            "All source paragraphs are indexed; only question supervision is sampled.",
            "Official dev titles are held out; training titles split deterministically before learning.",
            "Exact publisher paragraph text and code-point answer offsets are preserved.",
            "Known parent paragraph is one positive, not an exhaustive relevance judgment.",
            "Corpus-wide vocabulary/IDF is unsupervised transductive indexing, not held-out query training.",
            "No answer text, answer offsets, question IDs or title identity enter ranking features.",
        ],
    }
    write_json(ROOT / "corpus/manifest.json", record)
    print(
        json.dumps(
            {
                key: value
                for key, value in record.items()
                if key not in {"answer_span_quarantine", "contract"}
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    build()
