"""Small allowlisted retrieval API; no generation, uploads or external fetches."""

from urllib.parse import parse_qs


def get(study, path, query):
    params = parse_qs(query, keep_blank_values=True, max_num_fields=5)
    if any(len(values) != 1 for values in params.values()):
        raise ValueError("Duplicate query parameter")
    if path == "/api/study":
        if params:
            raise ValueError("Unexpected query parameter")
        return {
            "fingerprint": study.fingerprint,
            "passages": len(study.index.passages),
            "vocabulary": len(study.index.df),
            "default": study.model["default"],
            "report": study.report,
            "corpus": study.manifest,
            "model": study.model,
            "example": study.cases[0]["query"],
        }
    if path == "/api/study/export":
        if params:
            raise ValueError("Unexpected query parameter")
        return study.report
    if path == "/api/study/cases":
        if set(params) - {"stage", "offset", "limit"}:
            raise ValueError("Unknown case filter")
        stage = params.get("stage", ["all"])[0]
        if stage not in {
            "all",
            "candidate_miss",
            "ranking_miss",
            "ranked_first",
            "improved",
            "regressed",
        }:
            raise ValueError("Unknown case category")
        values = []
        for name, default, maximum in (("offset", "0", 1000), ("limit", "30", 100)):
            raw = params.get(name, [default])[0]
            if (
                not raw.isascii()
                or not raw.isdecimal()
                or len(raw) > 4
                or int(raw) > maximum
            ):
                raise ValueError("Invalid pagination")
            values.append(int(raw))
        offset, limit = values
        if limit == 0:
            raise ValueError("Limit must be positive")

        def matches(case):
            if stage == "all":
                return True
            if stage in {"improved", "regressed"}:
                change = (
                    case["metrics"]["reranker"]["mrr10"]
                    - case["metrics"]["bm25"]["mrr10"]
                )
                return change > 0 if stage == "improved" else change < 0
            return case["failure_stage"] == stage

        filtered = [case for case in study.cases if matches(case)]
        rows = [
            {
                key: case[key]
                for key in (
                    "id",
                    "title",
                    "query",
                    "expected_id",
                    "metrics",
                    "failure_stage",
                )
            }
            for case in filtered[offset : offset + limit]
        ]
        return {
            "rows": rows,
            "total": len(filtered),
            "offset": offset,
            "limit": limit,
            "fingerprint": study.fingerprint,
        }
    if params:
        raise ValueError("Unexpected query parameter")
    if path.startswith("/api/study/passage/"):
        return study.passage(path.removeprefix("/api/study/passage/"))
    if path.startswith("/api/study/case/"):
        identifier = path.removeprefix("/api/study/case/")
        if identifier not in study.cases_by_id:
            raise KeyError("Unknown held-out question")
        case = study.cases_by_id[identifier]
        query = study.queries[identifier]
        return {
            "case": case,
            "reference_answers": query["answers"],
            "fingerprint": study.fingerprint,
            "label_scope": "Publisher answer spans in known parent passage; displayed for evaluation, never used as ranking features.",
        }
    raise KeyError("Route not found")
