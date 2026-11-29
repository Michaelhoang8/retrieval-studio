# Retrieval and evaluation contract

## Dataset and partitions

All official SQuAD 1.1 train/development paragraphs are indexed: 490 titles, 20,963 paragraphs and 98,169 original questions. Original answer spans are checked against exact Unicode-code-point offsets; these pinned files yield zero quarantined spans.

Official development titles are held out. SHA-256 of the documented salt plus each original training title assigns approximately one fifth to tuning. Questions are hash-ordered within title, normalized duplicates skipped, and at most 12/8/20 questions selected per train/tuning/held-out title. Questions sharing exact context or normalized question text across partitions are excluded from supervision. The actual exclusion is 24 cross-partition duplicate questions. All paragraphs remain searchable.

The result is 4,068 train questions / 339 titles, 824 tuning / 103 titles, and 960 held-out / 48 titles. Every held-out title contributes 20 questions. Corpus-wide vocabulary and IDF are **unsupervised transductive indexing**: documents are known, while held-out query supervision is excluded. This does not test future-document generalization.

## Candidates and model

Unicode letter/number sequences excluding underscore are case-folded; a fixed source-versioned stopword set is removed. Highlight offsets remain code points into unchanged text. Positional features operate on the filtered token stream, not literal character distances or exact quotations.

BM25 uses k1=1.5, b=0.75 and IDF log(1+(N-df+0.5)/(df+0.5)). It counts each unique query term once. TF-IDF uses (1+log(tf)) × (1+log((1+N)/(1+df))) and cosine normalization. Positive-scoring candidates are ordered by score, then stable paragraph ID. At most 40 candidates are returned.

Eight features: BM25, TF-IDF cosine, IDF-weighted query coverage, unweighted coverage, title-token coverage, ordered-bigram coverage, compact matching-token window and inverse log passage length. A linear combination of standardized features is a ranking value, not a probability. No answer text/offset, question ID or title identity is encoded.

Each training query contributes its parent plus up to five top BM25 non-parent candidates. The parent is added for training even outside the candidate pool. Other candidates are unjudged and may be relevant false negatives. Mean/population-standard-deviation scaling uses these training rows only. Pairwise loss is mean log(1+exp(-w·(positive-negative)/scale)) + λ||w||²/2. L-BFGS-B uses an analytic gradient and must converge.

Lambda is chosen from {0.001,0.01,0.1,1} by tuning MRR@10, ties preferring stronger regularization. The positional ablation disables bigram/window features and is independently tuned. Both selected lambda 1. The default method is selected on tuning results; model files are written before held-out extraction/evaluation.

## Metrics, uncertainty and timing

Hit@k checks the known parent. MRR@10 is reciprocal parent rank through rank 10, otherwise zero. Single-positive nDCG@10 is 1/log2(rank+1) through rank 10. Missing rank means absent from the 40-candidate list, not a measured full-corpus rank of 41. Other results remain unjudged.

The interval resamples 48 article clusters with replacement 2,000 times, NumPy generator seed 20261129. Equal 20-question cluster sizes justify equal mean weighting. This is conditional on the frozen fit and selected corpus; it excludes training uncertainty and representative user traffic.

Per-case timing includes both baselines, all rerankers and evaluation bookkeeping on a warm local index. It is not a single-query service benchmark or throughput claim. No speedup is asserted.

The independent oracle uses sparse scores for every document, a separate positional scan and NumPy model multiplication. It reconstructs publisher lineage, selection, all train pairs/scales/objectives, held-out rankings and intervals. Reproduction requires exact logical corpus, selected lambda/default, held-out identities and full rankings; means/scales/weights use a declared 1e-7 absolute numerical bound. Stored features reconcile within 2e-10. These implementation tolerances are not statistical error bars. Complete failed comparison evidence must be inspected before changing a bound.
