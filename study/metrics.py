"""Known-parent retrieval metrics. These are not answer generation scores."""

import math


def query_metrics(ranked_ids, expected_id):
    if len(ranked_ids) != len(set(ranked_ids)):
        raise ValueError("Duplicate candidate IDs")
    rank = ranked_ids.index(expected_id) + 1 if expected_id in ranked_ids else None
    return {
        "rank": rank,
        "hit1": int(rank is not None and rank <= 1),
        "hit5": int(rank is not None and rank <= 5),
        "hit10": int(rank is not None and rank <= 10),
        "mrr10": 1 / rank if rank is not None and rank <= 10 else 0.0,
        "ndcg10": 1 / math.log2(rank + 1) if rank is not None and rank <= 10 else 0.0,
        "candidate_hit": int(rank is not None),
    }


def summarize(rows):
    if not rows:
        raise ValueError("Empty evaluation")
    return {
        key: sum(row[key] for row in rows) / len(rows)
        for key in ("hit1", "hit5", "hit10", "mrr10", "ndcg10", "candidate_hit")
    }
