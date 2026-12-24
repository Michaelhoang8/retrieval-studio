# Runbook

Run `python run.py --port 8906` from this repository. Validation occurs before listening. Ctrl+C stops the owned process. No external provider/database setup is required. For startup errors, read the binding/lineage message; do not remove hashes or bypass checks. Restore a coherent checkout or deliberately rebuild.

## Reproduce without replacing retained artifacts

Use Python 3.13 in a virtual environment and `pip install -r requirements-study.txt`:

```sh
python scripts/check_training.py
python scripts/verify_independent.py
python scripts/reproduce.py
```

The oracle writes evidence/independent-reconciliation.json. Reproduction rebuilds in a temporary copy and writes runtime/reproduction.json with all comparison results, then removes the copy. Retained corpus/model files are unchanged. Timing differences are expected; identities/rankings must match exactly. Model components have a declared 1e-7 numerical bound. Investigate complete failed comparisons before changing any bound.

## Deliberately rebuild retained artifacts

```sh
python scripts/prepare_corpus.py
python scripts/train_ranker.py
python scripts/verify_independent.py
python -m unittest discover -s tests -v
node --test
python check_js.py
```

These commands replace derived files. Stop the preview and restart after checks. The five training source files listed inside ranker.json are hash-bound; even formatting requires coherent regeneration. JSON source hashes normalize LF; gzip is binary. A changed research design requires a fresh evaluation plan, not selection from held-out outcomes.

## Diagnose cases

Candidate retrieval misses identify 43 known parents absent from BM25's pool. Reranking cannot recover them. Regressed-versus-BM25 uses MRR@10 change; movement beyond rank 10 may have zero MRR change. Open known parent to inspect publisher text; displayed answers are dataset labels, not generated answers.

Zero results mean no searchable overlap, including stopword-only queries. They do not mean the question has no answer. Invalid inputs return 400, unknown IDs 404, unavailable study 503. Reload after a fingerprint mismatch.

Local captures use a browser. Hosted CI pins Playwright 1.58 / Ubuntu 24.04, starts its own loopback process, captures actual downloads/screenshots/video under runtime/browser, and terminates only that owned process. Authored scripts do not establish execution success; check the hosted result.
