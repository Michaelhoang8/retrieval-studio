# Interview walkthrough

“I built a retrieval workbench on real SQuAD Wikipedia passages. It combines reproducible ranking experiments with a source reader, so I can explain an aggregate improvement and an individual result. I kept the model lexical and inspectable.”

## What did you build?

“BM25 retrieves 40 candidates, then a small pairwise model scores eight lexical features. Scaling uses training data only; regularization is chosen on a separate tuning partition. Article titles are disjoint. The model is frozen before held-out scoring. Feature contributions sum to the displayed score, and every result carries the exact original paragraph position and text digest.”

## What improved?

“On 960 questions from 48 held-out titles, MRR@10 rose from 0.7815 to 0.8108. The article-cluster interval for the improvement is about 0.0167–0.0433. But 43 parents never enter the BM25 candidate pool; reranking cannot fix that. The error browser separates retrieval misses from ordering mistakes and also exposes regressions.”

## What are the limits?

“The parent is one known positive, but other passages may answer the question. I cannot label all other results irrelevant or claim exhaustive precision/recall. This is not official SQuAD answer accuracy. Documents are known in advance, so it tests held-out query supervision on a fixed corpus. The interval does not include training uncertainty or guarantee production results.”

## How did you verify it?

“A separate oracle imports no app modules. It reconstructs exact publisher selection, sparse-matrix scores across the full corpus, training pairs/scales/objective gradients, all held-out rankings and bootstrap intervals. Corruption tests alter source text, splits, candidates, rankings and inventories to ensure fail-closed behavior. Another reviewer independently recomputed metrics and intervals.”

## What comes next in production?

“Representative relevance judgments, candidate-recall improvements, authentication/admission control, a proper serving stack, monitored latency, safe index updates and a controlled online experiment. None of those deployment capabilities is claimed by this local project.”

These statements describe project artifacts and measured work, not employment, employer endorsement or ownership of the publisher's data.
