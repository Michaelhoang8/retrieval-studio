# Retrieval Studio

Search **20,963 real Wikipedia passages**, inspect why a passage ranked, and trace it to an exact SQuAD source paragraph. Compare BM25, TF-IDF, a trained lexical reranker and a positional-feature ablation on **960 held-out questions**.

![Actual search and source reader](docs/screenshots/search.jpg)

The dark reading workspace uses local Newsreader and IBM Plex Sans fonts. It retrieves passages; it does not generate answers.

## Run

```sh
python run.py --port 8906
```

Open **http://127.0.0.1:8906/**. Python 3.11+ is sufficient: no runtime packages, accounts, keys or external requests. Startup validates publisher bytes and recomputes all retained rankings before listening; allow roughly 15 seconds on a development machine. The original editable-document search lab remains at **/legacy**.

1. Search, select a passage, and open **Why this result** for signed score contributions.
2. Open **Surrounding paragraphs** or export the exact citation, source text and digest.
3. In **Evaluation**, compare four methods, filter misses/regressions, and open a question. **Open known parent** reveals publisher reference text and answer spans used only for inspection.
4. Switch ranking methods to compare the same query. Editing the query invalidates prior exports until another search completes.

![Actual ranking decomposition](docs/screenshots/explanation.jpg)

![Actual held-out evaluation](docs/screenshots/evaluation.jpg)

More running-app views: [context](docs/screenshots/context.jpg), [candidate-stage miss](docs/screenshots/candidate-miss.jpg), [mobile](docs/screenshots/mobile.jpg), [mobile reader](docs/screenshots/mobile-reader.jpg), [original text sandbox](docs/screenshots/legacy.jpg), [legacy validation error](docs/screenshots/legacy-error.jpg). [Capture and verification evidence](evidence/README.md).

## Measured result

Each question has one known parent passage. Other results are **unjudged**, not necessarily irrelevant. These are adapted retrieval measurements, **not** official SQuAD answer EM/F1, exhaustive relevance precision/recall, or a live user experiment.

| Method | Hit@1 | Hit@10 | MRR@10 | nDCG@10 | Candidate hit@40 |
| --- | ---: | ---: | ---: | ---: | ---: |
| TF-IDF cosine | 61.9% | 88.5% | 0.7099 | 0.7525 | 94.7% |
| BM25 | 70.7% | 91.8% | 0.7815 | 0.8146 | 95.5% |
| Learned reranker | **74.9%** | **92.3%** | **0.8108** | **0.8381** | 95.5% |
| Without position features | 73.6% | 92.2% | 0.8026 | 0.8317 | 95.5% |

Reranker minus BM25 MRR@10 is **+0.02931**, with a 95% article-cluster bootstrap interval **[+0.01666, +0.04328]**. This interval is conditional on the fixed corpus, trained model and selected questions; it excludes training and population uncertainty. **43 of 960** known parents never enter the BM25 candidate pool, so reranking cannot recover them.

The model uses eight lexical features, train-only normalization, **20,294 training pairs**, and regularization selected on tuning MRR@10. No neural model, answer text/offset, question ID or title identity enters ranking features. Title-token overlap is a lexical feature. [Method contract](docs/METHOD.md) · [full results](artifacts/evaluation.json)

## Engineering

| Area | Implemented behavior |
| --- | --- |
| Ingestion | Pinned official source bytes, exact text/offset preservation, answer-span validation, stable paragraph IDs and citations |
| Split control | 339 training / 103 tuning / 48 held-out titles; deterministic query selection; cross-partition duplicate question/context exclusion |
| Search and learning | Positional inverted index, two lexical baselines, pairwise logistic objective, analytic gradient, tuning selection and positional ablation |
| Verification | Startup recomputes retained rankings; artifact mutation regressions; independent sparse-matrix oracle reconstructs candidates, training pairs, scales, objectives and intervals |
| Browser boundaries | Literal source rendering, Unicode code-point highlights, stale-request fencing, missing-source handling and invalidated exports |

## Verify and reproduce

```sh
python -m unittest discover -s tests -v
node --test
python check_js.py
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements-study.txt
python scripts/check_training.py
python scripts/verify_independent.py
python scripts/reproduce.py
```

Retained local checks passed **39 Python tests**, **12 Node tests**, finite-difference gradient checks, and all **960 × 4** independent rankings. The oracle imports no application module and reconstructs exact query selection and all training pairs. Reproduction runs in a disposable copy without replacing retained artifacts. [Runbook](docs/RUNBOOK.md)

[All six hosted jobs passed](https://github.com/Michaelhoang8/retrieval-studio/actions/runs/46311057474) at source commit `6f3927d325817d045277a2b2332cc192128aa2d3`: Linux/Windows core checks, independent Linux reconciliation/reproduction, and actual Chromium downloads, untrusted-text fixtures, delayed-response races and responsive layouts. [Workflow evidence](evidence/ci/workflow.json) · [actual automated recording (MP4, 2.8 seconds)](evidence/ci/browser-run.mp4). The rapid CI recording includes documented controlled fixtures; the nine CUA screenshots above show the actual source workflow.

## Job grounding and provenance

The rebuild maps to **Thomson Reuters, Lead Research Engineer — Search & Retrieval**, Toronto/hybrid: ingestion, ranking, offline evaluation, ablations and diagnosis. The recent primary indexed posting was reviewed November 29, 2026; direct access was limited, so current vacancy status is **unconfirmed**. This is a senior technical stretch reference, not an eligibility or affiliation claim. [Primary posting](https://thomsonreuters.wd5.myworkdayjobs.com/External_Career_Site/job/Lead-Research-Engineer--Search---Retrieval_JREQ202959-8) · [mapping/access limits](docs/job-source.json)

[SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/) by Rajpurkar, Zhang, Lopyrev and Liang supplies real Wikipedia paragraphs and human questions/answers under CC BY-SA 4.0. Original snapshots are retained as lossless gzip files. Corpus, derived artifacts and source-text exports retain attribution/share-alike notices; original code is MIT. [Provenance/licenses](docs/PROVENANCE.md) · [Architecture/threat model](docs/ARCHITECTURE.md) · [Interview walkthrough](docs/INTERVIEW.md)

This is a local research workbench, without production authentication, distributed updates, embeddings, generated answers, AWS/OpenSearch deployment or legal advice. Original repository history is preserved; commits are not backdated.
