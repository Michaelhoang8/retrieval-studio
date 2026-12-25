# Provenance and licenses

[SQuAD 1.1](https://rajpurkar.github.io/SQuAD-explorer/) distributes real Wikipedia passages and human-authored questions/answer spans under **CC BY-SA 4.0**. Attribution: Pranav Rajpurkar, Jian Zhang, Konstantin Lopyrev and Percy Liang, *SQuAD: 100,000+ Questions for Machine Comprehension of Text* (2016), [paper](https://aclanthology.org/D16-1264/). Wikipedia text retains its contributing authors and dataset attribution. Current article links are navigational; today's revision may differ.

| Official source | Original bytes | SHA-256 |
| --- | ---: | --- |
| [train-v1.1.json](https://rajpurkar.github.io/SQuAD-explorer/dataset/train-v1.1.json) | 30,288,272 | 3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955 |
| [dev-v1.1.json](https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json) | 4,854,279 | 95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9 |

Lossless gzip wrappers with mtime=0 retain exact original bytes under corpus/source. No scraping or generated documents were used. [Download/compressed-hash records](../corpus/source/sources.json). prepare_corpus.py preserves paragraph wording, adds stable IDs/offsets/hashes, validates spans and deterministically samples supervision.

Corpus, data-derived model/evaluation artifacts, source-text exports and captures containing publisher text are shared under **CC BY-SA 4.0**, with these attribution/modification notices. This is a conservative grant for project adaptations, not ownership of original data. Original program code is MIT under [LICENSE](../LICENSE). The complete [CC license](../corpus/CC-BY-SA-4.0.txt) and [publisher-blob record](../corpus/source/license.json) are retained.

The fonts are Alfa Slab One, Bricolage Grotesque, Bungee, Courier Prime, Limelight and Shrikhand. Their SIL Open Font Licences sit beside them in `web/fonts/` and `scissors/page/`. Nothing is fetched from a font service.

`scissors/results.json` and `scissors/examples.json` are worked out from the same passages and questions by `python -m scissors.measure`. The passages they contain stay under CC BY-SA 4.0.

The old small-document workflow/tests survive at /legacy; its earlier README is [LEGACY.md](LEGACY.md).
