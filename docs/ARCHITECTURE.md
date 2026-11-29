# Architecture and trust boundary

```text
Pinned official JSON -> validated exact text/spans -> fixed title split/query selection
  -> positional corpus index -> train pairs/scales -> tuning -> frozen model
  -> held-out rankings/metrics/intervals -> independent sparse-matrix oracle

Loopback query -> bounded candidates -> optional reranker
  -> exact source text/highlights/contributions/citation -> reading workspace/export
```

## Startup and artifacts

Study checks exact inventory, immutable publisher SHA anchors, derived gzip/logical hashes, paragraph source positions/IDs, question/answer lineage, exact fixed selection, partition disjointness, model feature schema and training-source bindings. It then recomputes every held-out candidate, feature, ranking and metric before listening. Empty inventories, mixed models, nonfinite/duplicate-key JSON, changed source text and fabricated metrics reject.

Hashes protect against artifact mixing relative to a **trusted checkout**. They are not signed distribution authenticity. Anyone able to edit code/anchors controls the program. Replacing a corpus/model requires a coherent offline rebuild and restart; no live update protocol is claimed.

## HTTP and UI

The standard-library server binds loopback, validates a single loopback Host, allowlists assets and requires JSON plus a custom browser header for POST. Body size/deadlines, 1–500 query characters, at most 64 searchable tokens, top-k 1–20 and 40 candidates bound work per request. Pagination rejects duplicate/unknown fields. General source/artifact filesystem downloads are not served; passage endpoints intentionally expose publisher text/provenance.

The index is read-only across queries; the research interface does not persist submitted questions. The inherited empty local database has no application tables. ThreadingHTTPServer has no production overload admission or authentication; a local process can call it. No tenant isolation, internet hardening or throughput capacity is claimed.

Publisher text is untrusted: textContent-based nodes and code-point highlight spans never interpret source HTML. JSON exports contain exact source text. Current Wikipedia links are labeled separately from frozen snapshot citations. Browser fingerprints bind results to loaded metadata.

Search revision/AbortController suppress stale searches. Selection revisions fence pending context/reference loads. Case-list revisions fence obsolete filters. Editing a query disables previous exports. Browser CI uses controlled delayed responses and HTML-looking fixtures; these never alter committed corpus/evidence.

## Legacy

portfolio/ml_apps.py retains the original editable-document TF-IDF/BM25 API and tests. /legacy uses its original logic with dark surfaces and bundled fonts. It is a separate small-input sandbox, not the full research index.
